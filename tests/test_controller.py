"""Controller behavior tests using a fake Home Assistant runtime.

The actual controller source is extracted with ast, keeping its methods exactly
as written while substituting only Home Assistant's state/service/event APIs.
"""
from __future__ import annotations

import ast
import asyncio
from collections import deque
from datetime import datetime, timezone
from dataclasses import dataclass, replace
from datetime import timedelta
import importlib.util
import logging
from math import ceil, floor, isfinite
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_load_manager"
PHASES = ("l1", "l2", "l3")


def controller_class():
    plan_spec = importlib.util.spec_from_file_location("controller_test_planner", ROOT / "planner.py")
    plan = importlib.util.module_from_spec(plan_spec)
    import sys
    sys.modules[plan_spec.name] = plan
    plan_spec.loader.exec_module(plan)

    tree = ast.parse((ROOT / "controller.py").read_text(encoding="utf-8"))
    keep = [node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
            and node.name in ("Pending", "_number", "LoadController")]
    mod = ast.fix_missing_locations(ast.Module(
        body=[ast.ImportFrom(module="__future__", names=[
            ast.alias(name="annotations")], level=0)] + keep,
        type_ignores=[],
    ))
    def amp(hass, entity):
        if not entity:
            return None
        state = hass.states.get(entity)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    from types import ModuleType
    from importlib import import_module
    pkg = ModuleType("controller_limit_test")
    pkg.__path__ = [str(ROOT)]
    sys.modules[pkg.__name__] = pkg
    resolver = import_module(pkg.__name__ + ".limits")
    names = {
        "resolve_limits": resolver.resolve_limits, "CONF_LIMIT_ENTITY": "limit_entity",
        "asyncio": asyncio, "dataclass": dataclass, "replace": replace, "timedelta": timedelta,
        "deque": deque, "datetime": datetime, "timezone": timezone,
        "isfinite": isfinite, "ceil":ceil, "floor":floor, "HomeAssistant": object,
        "callback": lambda fn: fn, "_LOGGER": logging.getLogger(__name__),
        "EPS": 0.05, "PHASES": PHASES,
        "Charger": plan.Charger, "excesses": plan.excesses,
        "plan_reductions": plan.plan_reductions,
        **{name: getattr(plan, name) for name in ("regulation_context", "plan_adjustments", "RecoveryCandidate", "plan_recovery")},
        "current_in_amp": amp,
        "simulator_charger_matches": lambda *args: True,
        "CONF_CURRENT_PREFIX": "current_", "CONF_THRESHOLD_PREFIX": "max_",
        "CONF_MIN": "min_current", "CONF_MAX": "max_current",
        "CONF_SETPOINT": "setpoint", "CONF_CONTROL": "control_entity",
        "CONF_START": "start_value", "CONF_STOP": "stop_value",
        "SUBENTRY_TYPE_CHARGER": "charger",
        "CONF_ACK_TIMEOUT": "ack_timeout", "CONF_ACK_RETRIES": "ack_retries",
        "CONF_CONTROL_INTERVAL": "control_interval", "CONF_SETTLE_DELAY": "settle_delay",
        "DEFAULT_ACK_TIMEOUT": 6, "DEFAULT_ACK_RETRIES": 2,
        "DEFAULT_CONTROL_INTERVAL": 1, "DEFAULT_SETTLE_DELAY": 0,
        "async_track_state_change_event": lambda *args: lambda: None,
        "async_track_time_interval": lambda *args: lambda: None,
    }
    for item in tree.body:
        if isinstance(item, ast.Assign) and all(isinstance(t, ast.Name) and t.id.isupper() for t in item.targets):
            try:
                value = ast.literal_eval(item.value)
            except ValueError:
                continue
            for t in item.targets:
                names[t.id] = value
    exec(compile(mod, str(ROOT / "controller.py"), "exec"), names)
    return names["LoadController"], names["Pending"]


class FakeStates:
    def __init__(self):
        self.values = {}
        self.attributes = {}

    def get(self, name):
        state = self.values.get(name)
        return SimpleNamespace(state=str(state), attributes=self.attributes.get(name, {"unit_of_measurement": "A"})) if state is not None else None

    def set(self, name, value, attributes=None):
        self.values[name] = value
        if attributes is not None:
            self.attributes[name] = attributes


class FakeServices:
    def __init__(self, states):
        self.states = states
        self.calls = []
        self.slow = set()

    async def async_call(self, domain, service, data, *, blocking):
        self.calls.append((domain, service, dict(data)))
        if domain in ("persistent_notification", "logbook"):
            return
        if data["entity_id"] in self.slow:
            await asyncio.sleep(3600)
        if service == "set_value":
            self.states.set(data["entity_id"], data["value"])
        elif service == "select_option":
            self.states.set(data["entity_id"], data["option"])
        elif service in ("turn_on", "turn_off"):
            self.states.set(data["entity_id"], "on" if service == "turn_on" else "off")


class FakeStore:
    def __init__(self):
        self.saved = []

    async def async_save(self, data):
        import copy
        self.saved.append(copy.deepcopy(data))


def setup(count=2, limit=20):
    Controller, Pending = controller_class()
    states = FakeStates()
    services = FakeServices(states)
    tasks = []
    hass = SimpleNamespace(states=states, services=services, bus=SimpleNamespace(async_fire=lambda *a: None))

    def schedule(coroutine, *args):
        task = asyncio.create_task(coroutine)
        tasks.append(task)
        return task

    hass.async_create_task = schedule
    for p in PHASES:
        states.set(f"sensor.installation_{p}", 28 if p == "l1" else 0)
    subs = {}
    for i in range(count):
        sid = f"charger_{i}"
        d = {
            "name": sid, "min_current": 6, "max_current": 32,
            "setpoint": f"number.{sid}", "control_entity": f"select.{sid}",
            "start_value": "Charging", "stop_value": "Stopped",
            "current_l1": f"sensor.{sid}_l1",
            "current_l2": f"sensor.{sid}_l2",
            "current_l3": f"sensor.{sid}_l3",
        }
        subs[sid] = SimpleNamespace(subentry_id=sid, subentry_type="charger",
                                    title=sid, data=d)
        states.set(d["setpoint"], 16)
        states.set(d["control_entity"], "Charging")
        states.set(d["current_l1"], 14)
        states.set(d["current_l2"], 0)
        states.set(d["current_l3"], 0)
    config = {f"current_{p}": f"sensor.installation_{p}" for p in PHASES}
    config.update({f"max_{p}": limit for p in PHASES})
    config.update({"ack_timeout": 0.05, "ack_retries": 1, "settle_delay": 0})
    store = FakeStore()
    runtime = SimpleNamespace(store=store, snapshots={})
    entry = SimpleNamespace(entry_id="test_entry", data=config, options={},
                            subentries=subs, runtime_data=runtime)
    controller = Controller(hass, entry)
    return controller, hass, subs, store, tasks, Pending


async def settle_tasks(tasks):
    await asyncio.sleep(0.01)
    await asyncio.gather(*(task for task in tasks if task.done()), return_exceptions=True)


def test_reduction_wave_does_not_wait_for_slow_charger():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(3, limit=34)
        hass.states.set("sensor.installation_l1", 42)
        controller._request_evaluation = lambda: None
        hass.services.slow.add("number.charger_0")
        await controller._run_once()
        await asyncio.sleep(0.005)
        calls = [call for call in hass.services.calls if call[1] == "set_value"]
        assert len(calls) >= 3
        assert {data["entity_id"] for _, _, data in calls[:3]} == {
            "number.charger_0", "number.charger_1", "number.charger_2"
        }
        assert all(6 <= data["value"] < 16 for _, _, data in calls[:3])
        assert sum(14 - data["value"] for _, _, data in calls[:3]) == 8
        assert len(store.saved) == 1 and len(store.saved[0]["snapshots"]) == 3  # one durable batch before commands
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


def test_active_zero_current_clears_snapshot():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1)
        controller.runtime.snapshots["charger_0"] = {"initial_current_a": 16}
        hass.states.set("sensor.charger_0_l1", 0)
        _, _, chargers = controller._state()
        await controller._prune_snapshots(chargers)
        assert controller.runtime.snapshots == {}
        assert store.saved[-1]["snapshots"] == {}
    asyncio.run(run())


def test_snapshot_cleared_when_maximum_is_lowered():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1)
        controller.runtime.snapshots["charger_0"] = {"initial_current_a": 32}
        subs["charger_0"].data["max_current"] = 20
        hass.states.set("number.charger_0", 20)
        _, _, chargers = controller._state()
        await controller._prune_snapshots(chargers)
        assert not controller.runtime.snapshots
    asyncio.run(run())


def test_timeout_orders_stop_without_second_attempt():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        controller._request_evaluation = lambda: None
        controller.pending["charger_0"] = Pending("reduce", 15, -100, attempts=1)
        await controller._expire_pending(subs, 1)
        assert controller.pending["charger_0"].action == "stop"
        assert not any(
            action.action == "reduce" for action in controller.pending.values()
        )
        await asyncio.sleep(0)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


def test_restart_priority_prevents_starvation_by_restore():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(2, limit=50)
        hass.states.set("sensor.installation_l1", 20)
        hass.states.set("select.charger_0", "Stopped")
        hass.states.set("sensor.charger_0_l1", 0)
        controller.runtime.snapshots["charger_0"] = {
            "initial_current_a": 16, "initial_command": "Charging",
            "initial_phase_currents_a": {"l1": 14, "l2": 0, "l3": 0},
            "stopped_by_module": True,
        }
        controller.runtime.snapshots["charger_1"] = {
            "initial_current_a": 20, "initial_command": "Charging",
            "stopped_by_module": False,
        }
        hass.states.set("number.charger_0", 6)
        controller._normal_since = asyncio.get_running_loop().time() - 20
        await controller._run_once()
        assert controller.pending["charger_0"].action == "start"
        assert "charger_1" not in controller.pending
        await settle_tasks(tasks)
    asyncio.run(run())


def test_corrupted_configuration_creates_persistent_error_notification():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1)
        del subs["charger_0"].data["control_entity"]
        controller._dirty = True
        await controller.async_evaluate()
        assert any(domain == "persistent_notification" and service == "create"
                   for domain, service, data in hass.services.calls)
    asyncio.run(run())


def test_rejects_setpoint_domain_other_than_number():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        subs["charger_0"].data["setpoint"] = "switch.fake"
        with pytest.raises(ValueError, match="Unsupported setpoint"):
            await controller._send(subs["charger_0"], Pending("reduce", 12, 0))
    asyncio.run(run())


def test_zero_current_during_pending_command_keeps_snapshot_until_ack():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        controller.runtime.snapshots["charger_0"] = {
            "initial_current_a": 20, "initial_command": "Charging",
            "stopped_by_module": False,
        }
        controller.pending["charger_0"] = Pending("reduce", 15, -100, attempts=2)
        hass.states.set("sensor.charger_0_l1", 0)
        _, _, chargers = controller._state()
        await controller._prune_snapshots(chargers)
        assert "charger_0" in controller.runtime.snapshots
        assert "charger_0" in controller.pending
        assert not store.saved
    asyncio.run(run())


def test_recently_restarted_charger_keeps_snapshot_during_ramp():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1)
        controller.runtime.snapshots["charger_0"] = {
            "initial_current_a": 20, "initial_command": "Charging",
            "stopped_by_module": False,
        }
        controller.startup_grace_until["charger_0"] = asyncio.get_running_loop().time() + 10
        hass.states.set("sensor.charger_0_l1", 0)
        _, _, chargers = controller._state()
        await controller._prune_snapshots(chargers)
        assert "charger_0" in controller.runtime.snapshots
    asyncio.run(run())


def test_restart_waits_until_physical_stop_reaches_zero():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1, limit=50)
        hass.states.set("sensor.installation_l1", 10)
        hass.states.set("select.charger_0", "Stopped")
        hass.states.set("sensor.charger_0_l1", 2)
        controller.runtime.snapshots["charger_0"] = {
            "initial_current_a": 16, "initial_command": "Charging",
            "initial_phase_currents_a": {"l1": 16, "l2": 0, "l3": 0},
            "stopped_by_module": True,
        }
        await controller._run_once()
        assert "charger_0" not in controller.pending
    asyncio.run(run())


def test_restart_grace_is_installed_before_command_acknowledgement():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(1)
        controller.runtime.snapshots["charger_0"] = {
            "initial_current_a": 16, "initial_command": "Charging",
            "stopped_by_module": True,
        }
        hass.states.set("sensor.charger_0_l1", 0)
        hass.states.set("select.charger_0", "Charging")
        now = asyncio.get_running_loop().time()
        await controller._issue(subs["charger_0"], "start", "Charging", now)
        assert controller.startup_grace_until["charger_0"] >= now + 3
        _, _, chargers = controller._state()
        await controller._prune_snapshots(chargers)
        assert "charger_0" in controller.runtime.snapshots
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


def test_batch_calculation_is_auditable_and_commands_only_modified_chargers():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(3, limit=30)
        hass.states.set("sensor.installation_l1", 38)
        controller._request_evaluation = lambda: None
        # One site phase is 28A; three stations 16/12/10A.
        hass.states.set("sensor.charger_0_l1", 16)
        hass.states.set("sensor.charger_1_l1", 12)
        hass.states.set("sensor.charger_2_l1", 10)
        hass.states.set("number.charger_0", 16)
        hass.states.set("number.charger_1", 12)
        hass.states.set("number.charger_2", 10)
        await controller._run_once()
        await asyncio.sleep(0)
        assert [entry["event"] for entry in controller.audit].count("calculation_step") == 8
        targets = {entry["charger"]: entry["target"] for entry in controller.audit
                   if entry["event"] == "command" and entry["action"] == "reduce"}
        assert targets == {"charger_0": 10, "charger_1": 10}
        assert not any(event["event"] == "command" and event["charger"] == "charger_2"
                       for event in controller.audit if "charger" in event)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


def test_physical_response_requires_current_reduction_not_only_setpoint():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        sub = subs["charger_0"]
        p = Pending(
            "reduce", 10, 1, source_setpoint=16,
            measured_at_send={"l1": 14, "l2": 0, "l3": 0},
            best_measured={"l1": 14, "l2": 0, "l3": 0},
            last_progress_at=1,
        )
        hass.states.set("number.charger_0", 10)
        # Consigne HA changed, but the physical current is still 14 A.
        assert not controller._acknowledged(sub, p)
        hass.states.set("sensor.charger_0_l1", 10)
        assert controller._acknowledged(sub, p)
        hass.states.set("sensor.charger_0_l1", 8)
        assert controller._acknowledged(sub, p)
    asyncio.run(run())


def test_physical_progress_extends_wave_timeout_without_retry():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        p = Pending(
            "reduce", 10, 1,
            source_setpoint=16,
            measured_at_send={"l1": 14, "l2": 0, "l3": 0},
            best_measured={"l1": 14, "l2": 0, "l3": 0},
            last_progress_at=1,
        )
        controller.pending["charger_0"] = p
        hass.states.set("number.charger_0", 10)
        hass.states.set("sensor.charger_0_l1", 12)
        # A physical ramp has begun despite the earlier original deadline.
        controller._physical_progress(subs["charger_0"], p, 10)
        assert p.last_progress_at == 10
        await controller._expire_pending(subs, 10.01)
        assert controller.pending["charger_0"].action == "reduce"
        assert not any(
            event["event"] == "ack_timeout" for event in controller.audit
        )
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(run())


def test_low_draw_confirms_reduction_and_plan_keeps_true_gain():
    async def run():
        controller, hass, subs, store, tasks, Pending = setup(1)
        hass.states.set("number.charger_0", 37)
        hass.states.set("sensor.charger_0_l1", 8)
        p = Pending("reduce", 37, 1, source_setpoint=48,
                    measured_at_send={"l1": 8, "l2": 0, "l3": 0})
        assert controller._acknowledged(subs["charger_0"], p)
        hass.states.set("sensor.charger_0_l1", 38)
        assert not controller._acknowledged(subs["charger_0"], p)
    asyncio.run(run())


def test_stop_plan_includes_every_necessary_action_and_reports_uncontrollable_load():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(3, limit=15)
        controller._request_evaluation = lambda: None
        for sid in subs:
            hass.states.set("number."+sid, 6)
            hass.states.set("sensor."+sid+"_l1", 6)
        hass.states.set("sensor.installation_l1", 28)
        await controller._run_once()
        plan = next(e for e in controller.audit if e["event"] == "calculation_result")
        assert len(plan["actions"]) == 3 and all(a["action"] == "stop" for a in plan["actions"])
        assert plan["remaining"]["l1"] == 0
        assert all(p.action == "stop" for p in controller.pending.values())
        await asyncio.gather(*tasks, return_exceptions=True)
        for sid in subs:
            hass.states.set("sensor."+sid+"_l1", 0)
        hass.states.set("sensor.installation_l1", 25)
        await controller._run_once()
        assert any(e["event"] == "residual_overload" and e["reason"] == "insufficient_capacity"
                   for e in controller.audit)
    asyncio.run(run())


def test_repeated_phase_updates_emit_one_overload_and_one_return():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(0, limit=60)
        controller._request_evaluation = lambda: None
        now = asyncio.get_running_loop().time()
        for index in range(24):
            hass.states.set("sensor.installation_"+PHASES[index % 3], 65 + index)
            await controller._run_once(now+index*.1)
        assert sum(e["event"] == "overload" for e in controller.audit) == 1
        for phase in PHASES:
            hass.states.set("sensor.installation_"+phase, 40)
        await controller._run_once(now+3)
        assert sum(e["event"] == "overload_cleared" for e in controller.audit) == 1
        assert [e["seq"] for e in controller.audit] == sorted(e["seq"] for e in controller.audit)
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_recovery_is_paced_globally_and_interrupted_by_overload():
    async def run():
        controller, hass, subs, store, tasks, _ = setup(2, limit=60)
        controller._request_evaluation = lambda: None
        for sid in subs:
            hass.states.set("number."+sid, 8)
            hass.states.set("sensor."+sid+"_l1", 8)
            controller.runtime.snapshots[sid] = {"initial_current_a": 16, "initial_command": "Charging"}
        hass.states.set("sensor.installation_l1", 16)
        # This fractional timestamp crosses a floating-point boundary at +15 s.
        now = 123.123
        await controller._run_once(now)
        await controller._run_once(now+14)
        assert not controller.pending
        await controller._run_once(now+15)
        assert len(controller.pending) == 1
        await asyncio.gather(*tasks)
        for index in range(1,10):
            await controller._run_once(now+15+index)
        assert sum(e["event"] == "command" and e["action"] == "restore" for e in controller.audit) == 1
        await controller._run_once(now+25)
        assert len(controller.pending) == 1
        await asyncio.gather(*tasks)
        hass.states.set("sensor.installation_l1", 65)
        await controller._run_once(now+26)
        assert any(p.action in ("reduce","stop") for p in controller.pending.values())
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_20_chargers_ramp_and_recovery_with_realistic_delayed_physics():
    """Deterministic 5-minute regression, with 20 ramping EVs and phase sensors.

    The native HA services acknowledge immediately, actual current moves at
    1–2 A/s with sensor noise, similar to the independent parking simulator.
    A large change on the background followed by a drop tests actual overload
    and real recovery, instead of asserting only that a service was called.
    """
    import random
    async def run():
        controller, hass, subs, _, tasks, _ = setup(20, limit=60)
        controller.entry.data.update(simulator_entry_id="test-simulator", ack_timeout=6)
        controller._request_evaluation = lambda: None
        rng = random.Random(42)
        modes = [("l1","l2","l3")]*10 + [("l1",)]*4 + [("l2",)]*3 + [("l3",)]*3
        demands = [48,40,32,24,16,8,48,40,32,24,16,8,48,40,32,24,16,8,48,40]
        actual = dict.fromkeys(subs,0.)
        phases = dict(zip(subs,modes))
        for (sid, sub), demand in zip(subs.items(), demands):
            sub.data["max_current"] = 48
            hass.states.set("number."+sid, demand, {"simulator_active_phases": list(phases[sid]),
                            "simulator_vehicle_demand_a": demand, "unit_of_measurement": "A"})
            for phase in PHASES:
                hass.states.set("sensor."+sid+"_"+phase,0.)
        now = asyncio.get_running_loop().time()
        maxima = []
        overload_samples = 0
        recovery = []
        for tick in range(600):
            age=tick*.5
            background = dict(zip(PHASES, (8,10,12) if age < 60 or age >= 120 else (28,15,20)))
            totals = dict(background)
            for sid in subs:
                active = hass.states.get("select."+sid).state == "Charging"
                target = float(hass.states.get("number."+sid).state) if active else 0
                actual[sid] += min(abs(target-actual[sid]),rng.uniform(1,2)*.5)*(1 if target>actual[sid] else -1)
                for phase in PHASES:
                    value = max(0,actual[sid]+rng.uniform(-.2,.2)) if phase in phases[sid] and actual[sid]>0 else 0.
                    hass.states.set("sensor."+sid+"_"+phase,value)
                    totals[phase] += value
            for phase in PHASES:
                hass.states.set("sensor.installation_"+phase,totals[phase])
            maxima.append(max(totals.values()))
            if age > 15 and not 60<=age<75:
                assert max(totals.values()) <= 60, (age, totals)
            if 60<=age<75 and max(totals.values())>60.5:
                overload_samples += 1
            prev = controller._sequence
            await controller._run_once(now+age)
            await asyncio.gather(*tasks, return_exceptions=True)
            tasks.clear()
            for e in controller.dashboard_audit:
                if e["seq"]>prev and e["event"]=="command" and e["action"] in ("restore","start","prepare_restart"):
                    recovery.append(age)
        journal=list(controller.dashboard_audit)
        assert overload_samples > 0
        assert any(e["event"]=="overload_cleared" for e in journal), journal
        assert any(e["event"]=="command" and e["action"]=="stop" for e in journal)
        # Mono priority can keep the three-phase restart blocked on one full
        # phase. Restart with sufficient room is covered independently.
        assert any(e["event"]=="command" and e["action"]=="restore" for e in journal)
        assert not any(e["event"]=="ack_timeout" for e in journal)
        rounds = sorted(set(recovery))
        assert len(rounds)>1 and all(b-a>=10 for a,b in zip(rounds,rounds[1:]))
        assert max(maxima[-100:]) <= 60
        assert max(maxima[-100:]) >= 48, "Stable operation must use available current"
    asyncio.run(run())


def test_new_overload_can_tighten_an_accepted_reduction_without_false_timeout():
    async def run():
        controller, hass, subs, _, tasks, Pending = setup(1, limit=30)
        controller.entry.data["ack_timeout"] = 6
        controller._request_evaluation = lambda: None
        hass.states.set("number.charger_0", 12)
        hass.states.set("sensor.charger_0_l1", 16)
        hass.states.set("sensor.installation_l1", 39)
        controller.pending["charger_0"] = Pending("reduce", 12, 0,
            sending=False, source_setpoint=16, entity_confirmed=True,
            last_progress_at=1, measured_at_send={"l1":16,"l2":0,"l3":0})
        await controller._run_once(2)
        assert controller.pending["charger_0"].action == "reduce"
        assert controller.pending["charger_0"].target == 7
        assert any(e["event"] == "command_superseded" for e in controller.audit)
        assert not any(e["event"] == "ack_timeout" for e in controller.audit)
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_whole_amp_command_requires_new_setpoint_not_old_one():
    controller,hass,subs,_,_,Pending=setup(1)
    controller.entry.data["simulator_entry_id"]="sim"
    sub=subs["charger_0"]
    hass.states.set("number.charger_0",16.0,{"step":.1})
    pending=Pending("reduce",15,1)
    assert not controller._entity_acknowledged(sub,pending)
    hass.states.set("number.charger_0",15)
    assert controller._entity_acknowledged(sub,pending)


def test_fast_recovery_uses_phase_headroom_and_then_four_amp_steps():
    async def run():
        controller, hass, subs, _, tasks, _ = setup(1, limit=60)
        controller.entry.data.update(simulator_entry_id="test-simulator", ack_timeout=6)
        controller._request_evaluation = lambda: None
        sid = "charger_0"
        subs[sid].data["max_current"] = 48
        hass.states.set("number."+sid, 14, {"simulator_active_phases": ["l1", "l2", "l3"], "simulator_vehicle_demand_a":48})
        for p, total in zip(PHASES, (18, 22, 30)):
            hass.states.set("sensor."+sid+"_"+p, 14)
            hass.states.set("sensor.installation_"+p, total)
        controller.runtime.snapshots[sid] = {"initial_current_a":48, "stopped_by_module":False}
        now=asyncio.get_running_loop().time()
        controller._normal_since=now-20
        await controller._run_once(now)
        assert controller.pending[sid].target == 32  # L3 reaches 48 A; not 48 A on the charger!
        await asyncio.gather(*tasks)
        tasks.clear()
        for p, total in zip(PHASES, (36, 40, 48)):
            hass.states.set("sensor."+sid+"_"+p, 32)
            hass.states.set("sensor.installation_"+p, total)
        await controller._run_once(now+11)
        assert controller.pending[sid].target == 36
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_linked_simulator_invalid_mapping_never_calls_physical_service():
    async def run():
        controller, hass, subs, _, tasks, Pending = setup(1)
        controller.entry.data["simulator_entry_id"] = "sim"
        sub=subs["charger_0"]
        # The real registry matcher is tested independently and in HA.
        g=controller._send.__func__.__globals__
        original=g["simulator_charger_matches"]
        g["simulator_charger_matches"]=lambda *args: False
        try:
            assert not await controller._issue(sub, "reduce", 12, 0)
            with pytest.raises(ValueError, match="outside linked"):
                await controller._send(sub, Pending("reduce", 12, 0))
            await asyncio.gather(*tasks)
            assert not controller.pending
            assert all(domain in ("logbook", "persistent_notification") for domain, _, _ in hass.services.calls)
        finally:
            g["simulator_charger_matches"]=original
    asyncio.run(run())


def test_legacy_fractional_snapshot_is_released_at_whole_amp_target():
    async def run():
        controller, hass, subs, _, _, _ = setup(1)
        controller.runtime.snapshots["charger_0"] = {"initial_current_a":12.3, "stopped_by_module":False}
        hass.states.set("number.charger_0",12)
        _, _, chargers = controller._state()
        assert chargers[0].original == 12
        await controller._prune_snapshots(chargers)
        assert not controller.runtime.snapshots
    asyncio.run(run())


def test_custom_strategy_called_with_all_inputs_and_applied():
    async def run():
        controller,hass,subs,_,tasks,_=setup(2,limit=20)
        controller._request_evaluation=lambda: None
        async def executor(fn, *args):
            return fn(*args)
        hass.async_add_executor_job=executor
        hass.states.set("sensor.installation_l1",28)
        called=[]
        def policy(context):
            called.append(context)
            return {"charger_1":6}
        controller.reduction_policy=policy
        await controller._run_once(5)
        await asyncio.gather(*tasks)
        assert len(called)==1 and len(called[0]["chargers"])==2
        assert called[0]["phases"]["l1"]["reduce_a"]==8
        assert controller.pending["charger_1"].target==6
        assert next(e for e in controller.audit if e["event"]=="calculation_start")["strategy"]=="custom"
    asyncio.run(run())


def test_custom_strategy_invalid_or_timeout_falls_back_to_safe_plan():
    async def run(proposal):
        controller,hass,subs,_,tasks,_=setup(2,limit=20)
        controller._request_evaluation=lambda: None
        async def executor(fn,*args):
            if proposal=="timeout":
                await asyncio.sleep(10)
            return fn(*args)
        hass.async_add_executor_job=executor
        controller.reduction_policy=lambda context: proposal
        await controller._run_once(5)
        await asyncio.gather(*tasks)
        assert (controller.reduction_policy is None) == (proposal == "timeout")
        assert controller.pending
        assert all(p.target<=16 for p in controller.pending.values())
        assert any(e["event"]=="reduction_policy_error" for e in controller.audit)
    for proposal in ({"charger_0":99},{"charger_0":True},"timeout"):
        asyncio.run(run(proposal))


def test_mixed_strategy_reduces_overloaded_l1_and_restores_independent_stable_l2():
    async def run():
        controller, hass, subs, _, tasks, _ = setup(2,limit=60)
        controller._request_evaluation=lambda: None
        async def executor(fn, *args):
            return fn(*args)
        hass.async_add_executor_job=executor
        hass.states.set("number.charger_0",20)
        hass.states.set("sensor.charger_0_l1",20)
        hass.states.set("number.charger_1",8)
        hass.states.set("sensor.charger_1_l1",0)
        hass.states.set("sensor.charger_1_l2",8)
        hass.states.set("sensor.installation_l1",40)
        hass.states.set("sensor.installation_l2",20)
        controller.runtime.snapshots["charger_1"]={"initial_current_a":24,"initial_command":"Charging"}
        await controller._run_once(0)
        assert not controller.pending
        # While the other phase is becoming stable, a fresh overload must
        # immediately trigger correction; no waiting on the 15 s timer.
        hass.states.set("sensor.installation_l1",65)
        calls=[]
        def policy(context):
            calls.append(context)
            return {"charger_0":18.9,"charger_1":24}
        controller.reduction_policy=policy
        await controller._run_once(15)
        assert len(calls)==1 and "mode" not in calls[0]
        assert controller.pending["charger_0"].target == 15
        assert controller.pending["charger_1"].action == "restore"
        assert controller.pending["charger_1"].target == 24
        assert len(controller.pending) == 2
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_sudden_overload_interrupts_stability_wait_immediately():
    async def run():
        controller, hass, _, _, tasks, _ = setup(2,limit=60)
        controller._request_evaluation=lambda: None
        hass.states.set("number.charger_1",8)
        hass.states.set("sensor.charger_1_l1",0)
        hass.states.set("sensor.charger_1_l2",8)
        hass.states.set("sensor.installation_l1",30)
        hass.states.set("sensor.installation_l2",20)
        controller.runtime.snapshots["charger_1"]={"initial_current_a":24,"initial_command":"Charging"}
        await controller._run_once(0)
        await controller._run_once(3)
        assert not controller.pending
        hass.states.set("sensor.installation_l1",65)
        await controller._run_once(4)
        assert controller.pending["charger_0"].action=="reduce"
        assert "charger_1" not in controller.pending
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_pending_sufficient_reduction_does_not_call_strategy_until_sudden_projected_overload():
    async def run():
        controller,hass,subs,_,tasks,Pending=setup(1,limit=60)
        controller.entry.data["ack_timeout"]=6
        controller._request_evaluation=lambda: None
        async def executor(fn,*args):
            return fn(*args)
        hass.async_add_executor_job=executor
        called=[]
        controller.reduction_policy=lambda context: called.append(context) or {}
        hass.states.set("number.charger_0",10)
        hass.states.set("sensor.charger_0_l1",16)
        hass.states.set("sensor.installation_l1",65)
        controller.pending["charger_0"]=Pending("reduce",10,0,source_setpoint=16,
            entity_confirmed=True,last_progress_at=0, measured_at_send={"l1":16,"l2":0,"l3":0})
        # Actual 65, forecast 59: correction already sufficient.
        await controller._run_once(1)
        assert not called and controller.pending["charger_0"].target == 10
        # A new +1.1 A load makes forecast 60.1. No overshoot tolerance.
        hass.states.set("sensor.installation_l1",66.1)
        await controller._run_once(2)
        assert len(called)==1
        assert called[0]["phases"]["l1"]["currents_a"] == pytest.approx(60.1)
        assert called[0]["phases"]["l1"]["reduce_a"] == 1
        assert controller.pending["charger_0"].target == 9
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_no_upward_command_until_previous_physical_rise_confirmed_and_stable():
    async def run():
        controller,hass,subs,_,tasks,_=setup(2,limit=60)
        controller.entry.data["ack_timeout"]=6
        controller._request_evaluation=lambda: None
        async def executor(fn,*args):
            return fn(*args)
        hass.async_add_executor_job=executor
        called=[]
        controller.reduction_policy=lambda context: called.append(context) or {}
        # Independent mono L1 and L2, both bridged.
        for sid,p in zip(subs,("l1","l2")):
            hass.states.set("number."+sid,8)
            for phase in PHASES:
                hass.states.set("sensor."+sid+"_"+phase,8 if p==phase else 0)
            controller.runtime.snapshots[sid]={"initial_current_a":24,"initial_command":"Charging"}
            hass.states.set("sensor.installation_"+p,10)
        # One accepted increase has not yet reached the vehicle.
        await controller._issue(subs["charger_0"],"restore",16,0)
        await asyncio.gather(*tasks)
        tasks.clear()
        await controller._run_once(1)
        assert controller.pending["charger_0"].entity_confirmed
        assert not called and "charger_1" not in controller.pending
        hass.states.set("sensor.charger_0_l1",12)
        hass.states.set("sensor.installation_l1",14)
        await controller._run_once(4)
        assert not called and controller.pending
        hass.states.set("sensor.charger_0_l1",16)
        hass.states.set("sensor.installation_l1",18)
        await controller._run_once(8)
        assert not controller.pending and not called
        await controller._run_once(22)
        assert not called
        await controller._run_once(23)
        assert len(called)==1 and controller.pending
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_failed_recovery_is_not_retried_until_cumulative_one_amp_change():
    async def run():
        controller,hass,subs,_,tasks,_=setup(1,limit=60)
        controller._request_evaluation=lambda: None
        async def executor(fn,*args):
            return fn(*args)
        hass.async_add_executor_job=executor
        called=[]
        controller.reduction_policy=lambda context: called.append(context) or {}
        # L1 at the limit: a tri cannot increase although L2/L3 have margin.
        hass.states.set("number.charger_0",8)
        for p in PHASES:
            hass.states.set("sensor.charger_0_"+p,8)
            hass.states.set("sensor.installation_"+p,60 if p=="l1" else 20)
        controller.runtime.snapshots["charger_0"]={"initial_current_a":24,"initial_command":"Charging"}
        await controller._run_once(0)
        await controller._run_once(15)
        assert len(called)==1 and not controller.pending
        for now,total in [(16,20.2),(17,20.9),(18,19.5),(19,20.999)]:
            hass.states.set("sensor.installation_l2",total)
            await controller._run_once(now)
        assert len(called)==1
        hass.states.set("sensor.installation_l2",21)
        await controller._run_once(20)
        assert len(called)==2
        # A genuine overload never waits for the 1 A change threshold.
        hass.states.set("sensor.installation_l1",60.01)
        await controller._run_once(21)
        assert len(called)==3 and controller.pending["charger_0"].target==7
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_simulated_small_real_overload_is_never_hidden_by_forecast():
    async def run():
        controller,hass,subs,_,tasks,_=setup(1,limit=60)
        controller.entry.data.update(simulator_entry_id="test-simulator",ack_timeout=6)
        controller._request_evaluation=lambda: None
        hass.states.set("number.charger_0",16,{"simulator_active_phases":["l1"],
                         "simulator_vehicle_demand_a":16,"unit_of_measurement":"A"})
        hass.states.set("sensor.charger_0_l1",16.1)
        hass.states.set("sensor.installation_l1",60.01)
        await controller._run_once(0)
        assert controller.pending["charger_0"].target==15
        await asyncio.gather(*tasks)
    asyncio.run(run())


def test_manual_increase_on_inactive_borne_acknowledges_no_physical_load():
    async def run():
        controller,hass,subs,_,tasks,_=setup(1,limit=60)
        controller._request_evaluation=lambda: None
        hass.states.set("select.charger_0","Stopped")
        hass.states.set("sensor.charger_0_l1",0)
        hass.states.set("sensor.installation_l1",2)
        await controller._issue(subs["charger_0"],"restore",20,0)
        await asyncio.gather(*tasks)
        await controller._run_once(1)
        assert not controller.pending
        assert not any(e["event"]=="ack_timeout" for e in controller.audit)
    asyncio.run(run())
