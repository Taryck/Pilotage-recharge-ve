from pathlib import Path
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
import voluptuous as vol
from .const import DOMAIN, CONF_SETPOINT, SUBENTRY_TYPE_CHARGER, CONF_MIN, CONF_MAX, CONF_THRESHOLD_PREFIX, PHASES
from math import isfinite
from time import monotonic
from .sensor import InstallationStatus, ChargerStatus, current_in_amp

PATH = "ev-load-manager"
KEY = DOMAIN + "_dashboard"

async def register(hass, entry):
    entries = hass.data.setdefault(KEY, {})
    if not entries:
        if not hass.data.get(KEY + "_registered"):
            await hass.http.async_register_static_paths([StaticPathConfig("/"+DOMAIN+"_static", str(Path(__file__).parent / "frontend"), False)])
            websocket_api.async_register_command(hass, snapshot)
            websocket_api.async_register_command(hass, manual)
            hass.data[KEY + "_registered"] = True
        await panel_custom.async_register_panel(hass, frontend_url_path=PATH, webcomponent_name=PATH+"-panel", module_url="/"+DOMAIN+"_static/panel.js?v=0.5.0", sidebar_title="Pilotage VE", sidebar_icon="mdi:ev-station", require_admin=True, embed_iframe=False)
    entries[entry.entry_id] = entry

def unregister(hass, entry):
    entries = hass.data.get(KEY, {})
    entries.pop(entry.entry_id, None)
    if not entries:
        from homeassistant.components.frontend import async_remove_panel
        async_remove_panel(hass, PATH)

@websocket_api.websocket_command({vol.Required("type"): DOMAIN+"/dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def snapshot(hass, connection, msg):
    result = []
    for entry in hass.data.get(KEY, {}).values():
        rows = []
        for sub in entry.subentries.values():
            if sub.subentry_type == SUBENTRY_TYPE_CHARGER:
                a = ChargerStatus(hass, entry, sub).extra_state_attributes
                rows.append(dict(id=sub.subentry_id, name=sub.title, setpoint=current_in_amp(hass, sub.data[CONF_SETPOINT]), **a))
        result.append(dict(id=entry.entry_id, name=entry.title, rows=rows, **InstallationStatus(hass, entry).extra_state_attributes))
    connection.send_result(msg["id"], result)

@websocket_api.websocket_command({vol.Required("type"): DOMAIN+"/manual", vol.Required("entry"): str, vol.Required("kind"): vol.In(["limit","setpoint"]), vol.Required("target"): str, vol.Required("value"): vol.Coerce(float)})
@websocket_api.require_admin
@websocket_api.async_response
async def manual(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    value = msg["value"]
    if entry is None or not isfinite(value):
        connection.send_error(msg["id"], "invalid", "Invalid installation or value")
        return
    controller = entry.runtime_data.controller
    try:
        async with controller.lock:
            if msg["kind"] == "limit":
                phase = msg["target"]
                if phase not in PHASES or not 0 < value <= 10000:
                    raise ValueError("Invalid phase limit")
                key = CONF_THRESHOLD_PREFIX + phase
                old = controller._options()[key]
                # Apply immediately without reloading or cancelling pending commands.
                controller.manual_limits[key] = value
                controller._record("manual_limit", phase=phase, previous=old, target=value)
                await controller._persist()
            else:
                sub = entry.subentries.get(msg["target"])
                if sub is None or sub.subentry_type != SUBENTRY_TYPE_CHARGER:
                    raise ValueError("Unknown charger")
                if not float(sub.data[CONF_MIN]) <= value <= float(sub.data[CONF_MAX]):
                    raise ValueError("Setpoint outside configured bounds")
                if sub.subentry_id in controller.pending:
                    raise ValueError("Command already pending")
                old = current_in_amp(hass, sub.data[CONF_SETPOINT])
                if old is None:
                    raise ValueError("Setpoint unavailable")
                saved = controller.runtime.snapshots.get(sub.subentry_id)
                if saved is not None:
                    saved["initial_current_a"] = value
                    await controller._persist()
                await controller._issue(sub, "reduce" if value < old else "restore", value, monotonic())
                controller._record("manual_setpoint", charger=sub.title, previous=old, target=value)
        controller._request_evaluation()
    except Exception as exc:
        connection.send_error(msg["id"], "invalid", str(exc))
        return
    connection.send_result(msg["id"])
