"""Opt-in integration smoke test against an actual Home Assistant Core.

Run in an isolated Python 3.13 environment:
  pip install homeassistant==2025.12.5 home-assistant-frontend==20251203.3
  python tests/ha_smoke.py

The test starts a temporary local HA instance, creates only virtual entities
and config entries through HA's real flows, and exercises the real WebSocket
API. No external Home Assistant instance or physical device is contacted.
"""
import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
from unittest.mock import patch

import ifaddr

import aiohttp
from homeassistant import bootstrap
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.config_entries import ConfigEntryState
from homeassistant.runner import RuntimeConfig

ROOT = Path(__file__).resolve().parents[1]
PHASES = ("l1", "l2", "l3")


def prepare_config(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    custom = directory / "custom_components"
    shutil.copytree(ROOT / "custom_components" / "ev_load_manager", custom / "ev_load_manager",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (directory / "configuration.yaml").write_text(f"""
homeassistant:
  name: Dashboard smoke test
  unit_system: metric
  country: FR
  time_zone: Europe/Paris
  latitude: 0
  longitude: 0
  elevation: 0
http:
  server_host: 127.0.0.1
  server_port: {port}
frontend:
lovelace:
recorder:
input_number:
  virtual_setpoint:
    min: 6
    max: 32
    step: 1
    initial: 16
    unit_of_measurement: A
input_select:
  virtual_control:
    options: ['Charging', 'Stopped']
    initial: 'Stopped'
""", encoding="utf-8")
    if os.environ.get("TEST_NATIVE_HA_BROWSER"):
        # Use the real frontend without running its first-launch wizard.
        storage = directory / ".storage"
        storage.mkdir(exist_ok=True)
        (storage / "onboarding").write_text(json.dumps({
            "version":4,"minor_version":1,"key":"onboarding",
            "data":{"done":["user","core_config","integration","analytics"]},
        }), encoding="utf-8")
    return port


async def wait_for(predicate, seconds=20):
    for _ in range(seconds * 10):
        if predicate():
            return
        await asyncio.sleep(.1)
    raise AssertionError("Home Assistant state did not converge")


async def connect(session, url, hass, name, group):
    user = await hass.auth.async_create_user(name, group_ids=[group])
    token = await hass.auth.async_create_refresh_token(user, client_id=url + "/")
    access = hass.auth.async_create_access_token(token)
    ws = await session.ws_connect(url.replace("http:", "ws:") + "/api/websocket")
    assert (await ws.receive_json())["type"] == "auth_required"
    await ws.send_json({"type": "auth", "access_token": access})
    response = await ws.receive_json()
    assert response["type"] == "auth_ok", response
    return ws


async def request(ws, message, number):
    await ws.send_json({"id": number, **message})
    response = await asyncio.wait_for(ws.receive_json(), 15)
    assert response["id"] == number, response
    return response


async def run(directory, port):
    hass = await bootstrap.async_setup_hass(RuntimeConfig(config_dir=str(directory), log_no_color=True))
    assert hass is not None
    try:
        await hass.async_start()
        assert "frontend" in hass.config.components, hass.config.components
        for phase in PHASES:
            hass.states.async_set(f"sensor.virtual_total_{phase}", 28 if phase == "l1" else 0,
                                  {"unit_of_measurement": "A", "device_class": "current"})
        hass.states.async_set("sensor.virtual_charger_l1", 0, {"unit_of_measurement": "A", "device_class": "current"})
        config = {f"current_{p}": f"sensor.virtual_total_{p}" for p in PHASES}
        config.update({f"max_{p}": 60 for p in PHASES})
        config.update(ack_timeout=6, control_interval=1, settle_delay=1)
        flow = await hass.config_entries.flow.async_init("ev_load_manager", context={"source": "user"})
        assert flow["type"] == "form", flow
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], config)
        assert result["type"] == "create_entry", result
        entry = result["result"]
        assert entry.state == ConfigEntryState.LOADED, entry.state
        if os.environ.get("TEST_NATIVE_HA_BROWSER"):
            for i in range(500):
                hass.states.async_set(f"sensor.native_current_{i}", i, {"unit_of_measurement":"A", "device_class":"current", "friendly_name":f"Native garage {i}"})
            hass.states.async_set("sensor.native_wrong_unit", 3, {"unit_of_measurement":"W","friendly_name":"Native wrong unit"})
            url_native = f"http://127.0.0.1:{port}"
            browser_user = await hass.auth.async_create_user("Native browser test", group_ids=[GROUP_ID_ADMIN])
            token = await hass.auth.async_create_refresh_token(browser_user, client_id=url_native+"/")
            tokens = {"hassUrl":url_native,"clientId":url_native+"/","access_token":hass.auth.async_create_access_token(token),"refresh_token":token.token,"expires_in":1800}
            process = await asyncio.create_subprocess_exec("node", str(ROOT / "tests" / "test_native_controls.cjs"), env={**os.environ,"HA_NATIVE_MODE":"manager","HA_NATIVE_URL":url_native,"HA_NATIVE_TOKENS":json.dumps(tokens)})
            try:
                assert await asyncio.wait_for(process.wait(), 120) == 0, "Native HA browser test failed"
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            for i in range(500):
                hass.states.async_remove(f"sensor.native_current_{i}")
            hass.states.async_remove("sensor.native_wrong_unit")
        # The real native add-charger subentry form.
        charger = {"name": "Borne virtuelle", "current_l1": "sensor.virtual_charger_l1",
                   "setpoint": "input_number.virtual_setpoint", "control_entity": "input_select.virtual_control",
                   "start_value": "Charging", "stop_value": "Stopped", "min_current": 6, "max_current": 32}
        flow = await hass.config_entries.subentries.async_init((entry.entry_id, "charger"), context={"source": "user"})
        assert flow["type"] == "form", flow
        result = await hass.config_entries.subentries.async_configure(flow["flow_id"], charger)
        assert result["type"] == "create_entry", result
        # The add-subentry listener reloads the integration and its dashboard.
        await hass.async_block_till_done()
        await wait_for(lambda: entry.state == ConfigEntryState.LOADED and len(entry.subentries) == 1)
        sub = next(iter(entry.subentries.values()))
        url = f"http://127.0.0.1:{port}"
        async with aiohttp.ClientSession(trust_env=False) as session:
            admin = await connect(session, url, hass, "Dashboard admin", GROUP_ID_ADMIN)
            ordinary = await connect(session, url, hass, "Dashboard user", GROUP_ID_USER)
            try:
                panels = await request(admin, {"type": "get_panels"}, 1)
                assert panels["success"] and "ev-load-manager" in panels["result"], panels
                panel = panels["result"]["ev-load-manager"]
                assert panel["require_admin"]
                version = json.loads((ROOT / "custom_components" / "ev_load_manager" / "manifest.json").read_text())["version"]
                module_url = panel["config"]["_panel_custom"]["module_url"]
                assert module_url == f"/ev_load_manager_static/panel.js?v={version}", panel
                denied = await request(ordinary, {"type": "ev_load_manager/dashboard"}, 1)
                assert not denied["success"], denied
                denied = await request(ordinary, {"type": "ev_load_manager/history", "entry": entry.entry_id}, 2)
                assert not denied["success"], denied
                denied = await request(ordinary, {"type":"ev_load_manager/manual","entry":entry.entry_id,"kind":"limit","target":"l1","value":35},3)
                assert not denied["success"], denied
                async with session.get(url + module_url) as resp:
                    source = await resp.text()
                    assert resp.status == 200 and "ev-load-manager-panel" in source
                    assert f'const VERSION = "{version}";' in source
                snap = await request(admin, {"type": "ev_load_manager/dashboard"}, 2)
                row = snap["result"][0]
                assert snap["success"] and row["l1_current_a"] == 28 and row["l1_threshold_a"] == 60
                assert row["rows"][0]["id"] == sub.subentry_id and row["rows"][0]["l2_current_a"] == 0
                history = await request(admin, {"type":"ev_load_manager/history","entry":entry.entry_id},3)
                assert history["success"] and history["result"]["points"]
                initial = history["result"]
                assert initial["window_minutes"] == 360
                assert abs(row["efficiency_percent"] - 100 * sum(row[p+"_current_a"] for p in ("l1","l2","l3")) / 180) < .001
                # Dashboard limit + existing real controller service path.
                applied = await request(admin, {"type":"ev_load_manager/manual","entry":entry.entry_id,"kind":"limit","target":"l1","value":45},4)
                assert applied["success"], applied
                applied = await request(admin, {"type":"ev_load_manager/manual","entry":entry.entry_id,"kind":"setpoint","target":sub.subentry_id,"value":12},5)
                assert applied["success"], applied
                await wait_for(lambda: float(hass.states.get("input_number.virtual_setpoint").state) == 12)
                await wait_for(lambda: not entry.runtime_data.controller.pending)
                # The actual HA controller must react to a measured overload,
                # not just accept the manual WebSocket commands.
                await hass.services.async_call("input_select", "select_option", {
                    "entity_id": "input_select.virtual_control", "option": "Charging"}, blocking=True)
                hass.states.async_set("sensor.virtual_charger_l1", 12, {"unit_of_measurement": "A", "device_class": "current"})
                hass.states.async_set("sensor.virtual_total_l1", 51, {"unit_of_measurement": "A", "device_class": "current"})
                await wait_for(lambda: float(hass.states.get("input_number.virtual_setpoint").state) == 6)
                hass.states.async_set("sensor.virtual_charger_l1", 6, {"unit_of_measurement": "A", "device_class": "current"})
                hass.states.async_set("sensor.virtual_total_l1", 45, {"unit_of_measurement": "A", "device_class": "current"})
                await wait_for(lambda: not entry.runtime_data.controller.pending)
                journal = await request(admin, {"type": "ev_load_manager/dashboard"}, 6)
                events = journal["result"][0]["operational_events"]
                assert any(e["event"] == "overload" for e in events), events
                assert any(e["event"] == "command" and e["target"] == 6 for e in events), events
                assert any(e["event"] == "acknowledged" and e["target"] == 6 for e in events), events
                diag_msg = {"type":"ev_load_manager/diagnostics","entry":entry.entry_id}
                assert not (await request(ordinary,diag_msg,4))["success"]
                diag = (await request(admin,diag_msg,7))["result"]
                assert diag["detailed_events"] and diag["history"]["points"]
                reduction = next(e for e in diag["operational_events"] if e["event"]=="command" and e["target"]==6)
                assert reduction["before_a"] == 12 and reduction["delta_a"] == -6
                await asyncio.sleep(5.2)
                delta = await request(admin, {"type":"ev_load_manager/history","entry":entry.entry_id,"stream":initial["stream"],"after":initial["seq"]},8)
                assert delta["success"] and not delta["result"]["reset"] and delta["result"]["points"], delta
                assert delta["result"]["points"][-1]["limit"][0] == 45
                # Native options show effective value and supersede a prior override.
                options_flow = await hass.config_entries.options.async_init(entry.entry_id, context={"source":"user"})
                assert options_flow["type"] == "form", options_flow
                assert options_flow["data_schema"]({**config, "max_l1":45})["max_l1"] == 45
                options_result = await hass.config_entries.options.async_configure(options_flow["flow_id"], {**config,"max_l1":55})
                assert options_result["type"] == "create_entry", options_result
                await hass.async_block_till_done()
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data.controller._options()["max_l1"] == 55)
                snap = await request(admin, {"type":"ev_load_manager/dashboard"},9)
                assert snap["result"][0]["l1_threshold_a"] == 55, snap
                reset = await request(admin, {"type":"ev_load_manager/history","entry":entry.entry_id,"stream":initial["stream"],"after":initial["seq"]},10)
                assert reset["result"]["reset"], reset
                assert row["backend_version"] == version
                assert row["simulator_outputs"] is None
                assert "sensor.virtual_total_l1" in row["source_candidates"]
                hass.states.async_set("sensor.virtual_total_l1_alt", 44,
                                      {"unit_of_measurement": "A", "device_class": "current"})
                hass.states.async_set("sensor.not_a_current", 10, {"unit_of_measurement": "W"})
                hass.states.async_set("sensor.bad_current", 10, {"device_class":"current", "unit_of_measurement":"W"})
                hass.states.async_set("input_number.unitless", 10)
                hass.states.async_set("input_number.current_limit_test", 60, {"unit_of_measurement":"A"})
                choices = (await request(admin, {"type":"ev_load_manager/dashboard"}, 11))["result"][0]
                unrelated = {"sensor.not_a_current", "sensor.bad_current", "input_number.unitless"}
                assert unrelated.isdisjoint(choices["source_candidates"])
                assert unrelated.isdisjoint(choices["limit_candidates"])
                assert "input_number.current_limit_test" in choices["limit_candidates"]
                assert "sensor.virtual_total_l1_alt" in choices["source_candidates"]
                sources = {p: f"sensor.virtual_total_{p}" for p in PHASES}
                sources["l1"] = "sensor.virtual_total_l1_alt"
                msg = {"type": "ev_load_manager/configure_sources", "entry": entry.entry_id, "sources": sources}
                denied = await request(ordinary, msg, 5)
                assert not denied["success"], denied
                invalid = await request(admin, {**msg, "sources": {**sources, "l1": "sensor.not_a_current"}}, 12)
                assert not invalid["success"], invalid
                previous_runtime = entry.runtime_data
                applied = await request(admin, msg, 13)
                assert applied["success"], applied
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not previous_runtime
                               and entry.runtime_data.controller._options()["current_l1"] == sources["l1"])
                snap = await request(admin, {"type": "ev_load_manager/dashboard"}, 14)
                assert snap["result"][0]["phase_entities"] == sources
                assert snap["result"][0]["l1_current_a"] == 44 and snap["result"][0]["l1_threshold_a"] == 55
                assert set(entry.subentries) == {sub.subentry_id}
                # Common fixed value writes all phases; selecting an entity
                # overrides all three without losing the saved fixed settings.
                common = {"type":"ev_load_manager/manual","entry":entry.entry_id,"kind":"limit","target":"all","value":61}
                assert (await request(admin, common, 15))["success"]
                hass.states.async_set("sensor.shared_limit", 50000, {"unit_of_measurement":"mA"})
                select_limit = {"type":"ev_load_manager/configure_limit_source","entry":entry.entry_id,"entity":"sensor.shared_limit"}
                assert not (await request(ordinary, select_limit, 6))["success"]
                assert not (await request(admin, {**select_limit, "entity":"sensor.not_a_current"}, 16))["success"]
                previous_runtime = entry.runtime_data
                assert (await request(admin, select_limit, 17))["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not previous_runtime)
                snap = await request(admin, {"type":"ev_load_manager/dashboard"}, 18)
                assert [snap["result"][0][p+"_threshold_a"] for p in PHASES] == [50]*3
                assert not (await request(admin, common, 19))["success"]
                hass.states.async_set("sensor.shared_limit", "unavailable", {"unit_of_measurement":"mA"})
                snap = await request(admin, {"type":"ev_load_manager/dashboard"}, 20)
                assert [snap["result"][0][p+"_threshold_a"] for p in PHASES] == [None]*3
                previous_runtime = entry.runtime_data
                assert (await request(admin, {**select_limit,"entity":None}, 21))["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not previous_runtime)
                snap = await request(admin, {"type":"ev_load_manager/dashboard"}, 22)
                assert [snap["result"][0][p+"_threshold_a"] for p in PHASES] == [61]*3
                # Switching to Number and applying a new value is a single saved action.
                assert snap["result"][0]["fixed_limits_a"] == {p:61 for p in PHASES}
                hass.states.async_set("sensor.shared_limit", 50000, {"unit_of_measurement":"mA"})
                previous_runtime = entry.runtime_data
                assert (await request(admin, select_limit,23))["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not previous_runtime)
                previous_runtime = entry.runtime_data
                assert (await request(admin, {**select_limit,"entity":None,"fixed_value_a":58},24))["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not previous_runtime)
                snap = await request(admin, {"type":"ev_load_manager/dashboard"},25)
                assert [snap["result"][0][p+"_threshold_a"] for p in PHASES] == [58]*3
                assert snap["result"][0]["fixed_limits_a"] == {p:58 for p in PHASES}
                fractional = await request(admin, {"type":"ev_load_manager/manual","entry":entry.entry_id,"kind":"setpoint","target":sub.subentry_id,"value":12.3},51)
                assert not fractional["success"]
                # Editable administrator policy through the backed-up catalogue.
                source='{# title: Smoke test\ndescription: Deliberately lower current for verification. #}\n{% set c=chargers[0] %}{{ dict([(c.id,7)]) | tojson if c.editable and c.setpoint_a > 7 and c.projected_a.l1 > 7 else "{}" }}'
                old_runtime=entry.runtime_data
                upload=await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,
                                               "action":"upload","name":"smoke","source":source},59)
                assert upload["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and entry.runtime_data is not old_runtime)
                activate=await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,
                                                 "action":"select","name":"smoke"},60)
                assert activate["success"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and
                               entry.runtime_data.controller.reduction_policy is not None)
                await hass.services.async_call("input_number","set_value",
                    {"entity_id":"input_number.virtual_setpoint","value":16},blocking=True)
                hass.states.async_set("sensor.virtual_charger_l1",12,{"unit_of_measurement":"A"})
                old_runtime=entry.runtime_data
                assert await hass.config_entries.async_reload(entry.entry_id)
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED and
                               entry.runtime_data is not old_runtime)
                assert entry.runtime_data.controller.reduction_policy is not None
                hass.states.async_set("sensor.virtual_total_l1_alt",61,{"unit_of_measurement":"A"})
                await wait_for(lambda: float(hass.states.get("input_number.virtual_setpoint").state)==7)
                assert any(e["event"]=="calculation_start" and e.get("strategy")=="custom"
                           for e in entry.runtime_data.controller.audit)
                hass.states.async_set("sensor.virtual_charger_l1",7,{"unit_of_measurement":"A"})
                hass.states.async_set("sensor.virtual_total_l1_alt",56,{"unit_of_measurement":"A"})
                await wait_for(lambda: not entry.runtime_data.controller.pending)
                assert entry.runtime_data.controller.reduction_policy is not None
                # Real WS rights + catalogue and offline test (no hardware writes).
                strategy_list = await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,"action":"list"},61)
                assert strategy_list["success"] and strategy_list["result"]["strategies"]["optimisation_maximale"]["builtin"]
                denied = await request(ordinary, {"type":"ev_load_manager/strategies","entry":entry.entry_id,"action":"list"},62)
                assert not denied["success"]
                sample = await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,"action":"example","name":"gros_consommateurs"},63)
                assert sample["success"] and "budget_ok" in sample["result"]
                upload = await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,"action":"upload","name":"test local","source":sample["result"]},64)
                assert upload["success"] and "test local" in upload["result"]["strategies"]
                await wait_for(lambda: entry.state == ConfigEntryState.LOADED)
                report = await request(admin, {"type":"ev_load_manager/strategies","entry":entry.entry_id,"action":"test","name":"test local","seed":42},65)
                assert report["success"] and report["result"]["offline"] and len(report["result"]["cases"])==12
                print("Custom Jinja policy: loaded from configuration entry and applied real HA command.",flush=True)
                print("Home Assistant smoke test passed: real config flow, charger creation, admin rights, static panel, WebSocket history, manual commands, automatic overload correction, audit and options reload.")
            finally:
                await admin.close()
                await ordinary.close()
        # Verify the panel and sampling disappear on final unload.
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert not hass.data.get("ev_load_manager_dashboard_histories")
        assert "ev-load-manager" not in hass.data.get("frontend_panels", {})
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ev-manager-ha-smoke-") as directory:
        path = Path(directory)
        port = prepare_config(path)
        # No discovery or privileged network adapter enumeration is needed for
        # a localhost-only test. Keep the actual HTTP and WebSocket servers.
        try:
            ifaddr.get_adapters()
        except OSError:
            loopback = ifaddr.Adapter("lo", "lo", [ifaddr.IP("127.0.0.1", 8, "lo")], index=1)
            with (patch("ifaddr.get_adapters", return_value=[loopback]),
                  patch("homeassistant.components.network.util.async_get_source_ip", return_value="127.0.0.1")):
                asyncio.run(run(path, port))
        else:
            asyncio.run(run(path, port))
