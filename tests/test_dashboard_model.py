"""Regression tests for real dashboard projections, history and manual commands."""
import asyncio
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

from test_controller import setup, settle_tasks

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_load_manager"
pkg = ModuleType("pilot_dashboard_test")
pkg.__path__ = [str(ROOT)]
sys.modules[pkg.__name__] = pkg
model = importlib.import_module(pkg.__name__ + ".dashboard_model")


def read_current(hass, entity):
    state = hass.states.get(entity)
    if state is None:
        return None
    try:
        value = float(state.state)
        return value if -1e10 < value < 1e10 else None
    except (ValueError, TypeError):
        return None


def runtime(count=2, limit=30):
    controller, hass, subs, store, tasks, pending = setup(count, limit)
    entry = controller.entry
    entry.title = "Parking simulé"
    entry.data["simulator_entry_id"] = "virtual-parking"
    entry.runtime_data.controller = controller
    return controller, hass, entry, subs, store, tasks, pending


def test_snapshot_separates_phase_currents_and_manual_limit_and_unknown():
    c, hass, entry, subs, _, _, Pending = runtime()
    c.runtime.snapshots["charger_0"] = {"initial_current_a": 20}
    c.manual_limits["max_l1"] = 25
    c.pending["charger_0"] = Pending("reduce", 12, 123)
    hass.states.set("number.charger_0", 12)
    hass.states.set("sensor.charger_0_l1", "unavailable")
    subs["charger_1"].data.pop("current_l3")
    snapshot = model.capture(hass, entry, read_current)
    assert snapshot["simulated"] and snapshot["phase_entities"]["l1"] == "sensor.installation_l1"
    assert (snapshot["l1_current_a"], snapshot["l1_threshold_a"], snapshot["l1_excess_a"]) == (28, 25, 3)
    assert snapshot["rows"][0]["l1_current_a"] is None
    assert snapshot["rows"][1]["l3_current_a"] == 0
    assert snapshot["rows"][0]["modified"] and snapshot["rows"][0]["saved_initial_current_a"] == 20
    assert snapshot["rows"][0]["pending"] == {"action": "reduce", "target": 12}
    assert snapshot["rows"][0]["setpoint_entity"] == "number.charger_0"
    assert snapshot["rows"][1]["l3_entity"] is None
    hass.states.set("sensor.installation_l3", "unknown")
    assert model.capture(hass, entry, read_current)["l3_excess_a"] is None


def test_history_samples_actual_currents_and_threshold_at_the_time_of_measurement():
    c, hass, entry, _, _, _, _ = runtime()
    h = model.DashboardHistory()
    h.append(model.capture(hass, entry, read_current), 1_000)
    c.manual_limits["max_l1"] = 25
    hass.states.set("sensor.charger_0_l1", "unavailable")
    h.append(model.capture(hass, entry, read_current), 6_000)
    page = h.read()
    assert page["reset"] and page["seq"] == 2
    assert page["points"][0]["total"] == [28, 0, 0]
    assert page["points"][0]["limit"] == [30, 30, 30]
    assert page["points"][1]["limit"] == [25, 30, 30]
    assert page["points"][1]["chargers"]["charger_0"] == [None, 0, 0]
    delta = h.read(page["stream"], 1)
    assert not delta["reset"] and delta["points"] == page["points"][1:]
    assert h.read(page["stream"], 2)["points"] == []
    assert h.read("old-stream", 2)["reset"]
    assert h.read(page["stream"], 999)["reset"]
    # A clock reversal creates a new stream instead of drawing time backwards.
    h.append(model.capture(hass, entry, read_current), 900)
    assert h.read(page["stream"], 2)["reset"] and h.stream != page["stream"]
    assert len(h.points) == 1


def test_history_bounded_by_time_and_capacity_and_installation():
    c, hass, entry, _, _, _, _ = runtime()
    one, two = model.DashboardHistory(), model.DashboardHistory()
    snapshot = model.capture(hass, entry, read_current)
    for i in range(model.MAX_POINTS + 20):
        one.append(snapshot, i * model.SAMPLE_SECONDS * 1000)
    assert len(one.points) == model.MAX_POINTS
    assert one.read(one.stream, 1)["reset"]
    assert not two.points and one.stream != two.stream
    one.append(snapshot, one.points[-1]["time"] + model.HISTORY_MINUTES * 60_000 + 1)
    assert len(one.points) == 1


def test_manual_limit_and_setpoint_use_regulation_and_persistence_without_reloading():
    async def run():
        c, hass, entry, _, store, tasks, _ = runtime()
        requested = []
        c._request_evaluation = lambda: requested.append(True)
        await model.apply_manual(hass, entry, "limit", "l1", 21, read_current)
        assert requested == [True] and c.manual_limits["max_l1"] == 21
        assert store.saved[-1]["manual_limits"] == {"max_l1": 21}
        assert c.dashboard_audit[-1]["event"] == "manual_limit"
        c.runtime.snapshots["charger_0"] = {"initial_current_a": 20}
        await model.apply_manual(hass, entry, "setpoint", "charger_0", 12, read_current)
        assert c.pending["charger_0"].action == "reduce"
        assert c.runtime.snapshots["charger_0"]["initial_current_a"] == 12
        assert c.dashboard_audit[-1]["event"] == "manual_setpoint"
        await settle_tasks(tasks)
        assert ("number", "set_value", {"entity_id": "number.charger_0", "value": 12}) in hass.services.calls
        assert not any(call[2].get("entity_id") == "number.charger_1" for call in hass.services.calls)
        assert len(requested) >= 2
        with pytest.raises(model.CommandError, match="pending"):
            await model.apply_manual(hass, entry, "setpoint", "charger_0", 15, read_current)
        await c.async_stop()
    asyncio.run(run())


@pytest.mark.parametrize("kind,target,value,code", [
    ("limit", "l4", 10, "invalid_limit"),
    ("limit", "l1", 0, "invalid_limit"),
    ("limit", "l1", float("nan"), "invalid_value"),
    ("setpoint", "missing", 10, "not_found"),
    ("setpoint", "charger_0", 33, "invalid_setpoint"),
])
def test_bad_manual_commands_leave_state_unchanged(kind, target, value, code):
    async def run():
        c, hass, entry, _, store, _, _ = runtime()
        with pytest.raises(model.CommandError) as err:
            await model.apply_manual(hass, entry, kind, target, value, read_current)
        assert err.value.code == code
        assert not c.pending and not c.manual_limits and not store.saved
    asyncio.run(run())


def test_failed_persistence_rolls_back_limits_and_saved_setpoint():
    async def run():
        c, hass, entry, _, _, _, _ = runtime()
        async def fail():
            raise OSError("store unavailable")
        c._persist = fail
        with pytest.raises(OSError):
            await model.apply_manual(hass, entry, "limit", "l1", 25, read_current)
        assert c.manual_limits == {}
        c.runtime.snapshots["charger_0"] = {"initial_current_a": 20}
        with pytest.raises(OSError):
            await model.apply_manual(hass, entry, "setpoint", "charger_0", 12, read_current)
        assert c.runtime.snapshots["charger_0"]["initial_current_a"] == 20
        assert not c.pending
    asyncio.run(run())


def test_native_options_revision_supersedes_manual_limits_without_discarding_legacy():
    legacy = {"manual_limits": {"max_l1": 21}}
    assert model.saved_manual_limits(legacy, None) == {"max_l1": 21}
    assert model.saved_manual_limits(legacy, "new") == {}
    saved = {"manual_limits": {"max_l2": 18}, "manual_limits_revision": "new"}
    assert model.saved_manual_limits(saved, "new") == {"max_l2": 18}
    assert model.saved_manual_limits(saved, "newer") == {}
    with pytest.raises(ValueError):
        model.saved_manual_limits({"manual_limits": {"max_l1": float("nan")}}, None)


def test_operational_journal_retains_events_after_many_virtual_steps():
    async def run():
        c, hass, entry, _, _, tasks, _ = runtime()
        c._record("overload", total={"l1": 40}, limits={"l1": 30}, excess={"l1": 10})
        for i in range(250):
            c._record("calculation_step", step=i)
        c._record("command", charger="charger_0", action="reduce", target=12)
        snap = model.capture(hass, entry, read_current)
        assert len(snap["recent_regulation_events"]) == 252
        assert [x["event"] for x in snap["operational_events"]] == ["overload", "command"]
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_common_limit_entity_is_authoritative_and_fixed_can_be_restored():
    async def run():
        c, hass, entry, _, store, _, _ = runtime()
        c._request_evaluation = lambda: None
        await model.apply_manual(hass, entry, "limit", "all", 60, read_current)
        assert c.manual_limits == {f"max_{p}": 60 for p in ("l1", "l2", "l3")}
        entry.options["limit_entity"] = "sensor.shared_limit"
        hass.states.set("sensor.shared_limit", 42)
        assert c._state()[1] == dict.fromkeys(("l1", "l2", "l3"), 42)
        snap = model.capture(hass, entry, read_current)
        assert snap["limit_entity"] == "sensor.shared_limit"
        assert [snap[p + "_threshold_a"] for p in ("l1", "l2", "l3")] == [42]*3
        with pytest.raises(model.CommandError) as err:
            await model.apply_manual(hass, entry, "limit", "all", 70, read_current)
        assert err.value.code == "entity_limit"
        for invalid in ("unknown", "unavailable", "nan", "-1", "0"):
            hass.states.set("sensor.shared_limit", invalid)
            assert all(x is None for x in c._state()[1].values())
            assert model.capture(hass, entry, read_current)["l1_excess_a"] is None
            await c._run_once()
            assert not c.pending
        hass.states.set("sensor.shared_limit", 57.5)
        assert c._state()[1]["l3"] == 57
        entry.options["limit_entity"] = None
        assert c._state()[1] == dict.fromkeys(("l1", "l2", "l3"), 60)
        await c.async_stop()
    asyncio.run(run())


def test_efficiency_uses_all_three_limits_and_unknown_reading_is_not_zero():
    c,hass,entry,*_=runtime(limit=60)
    for p,value in zip(("l1","l2","l3"),(59,58,59.5)):
        hass.states.set("sensor.installation_"+p,value)
    assert model.capture(hass,entry,read_current)["efficiency_percent"] == pytest.approx(98.0555556)
    c.manual_limits["max_l2"]=58
    assert model.capture(hass,entry,read_current)["efficiency_percent"] == pytest.approx(100*176.5/178)
    hass.states.set("sensor.installation_l2","unavailable")
    assert model.capture(hass,entry,read_current)["efficiency_percent"] is None


def test_phase_label_uses_measurements_not_configuration():
    assert model.connection_label({"l1":9.8,"l2":9.9,"l3":9.7}) == "Tri"
    assert model.connection_label({"l1":0,"l2":25.1,"l3":0}) == "L2"
    assert model.connection_label({"l1":0,"l2":0,"l3":0}) is None
    assert model.connection_label({"l1":9,"l2":None,"l3":0}) is None
    assert model.connection_label({"l1":9,"l2":0,"l3":9}) == "L1 / L3"


def test_fractional_fixed_limit_is_rejected_not_rounded_up():
    async def run():
        c,hass,entry,*_=runtime(limit=60)
        with pytest.raises(model.CommandError) as err:
            await model.apply_manual(hass,entry,"limit","all",59.9,read_current)
        assert err.value.code == "invalid_limit"
        assert not c.manual_limits
    asyncio.run(run())
