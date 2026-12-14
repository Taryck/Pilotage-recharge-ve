from pathlib import Path
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
import voluptuous as vol
from .const import DOMAIN, CONF_SETPOINT, SUBENTRY_TYPE_CHARGER
from .sensor import InstallationStatus, ChargerStatus, current_in_amp

PATH = "ev-load-manager"
KEY = DOMAIN + "_dashboard"

async def register(hass, entry):
    entries = hass.data.setdefault(KEY, {})
    if not entries:
        if not hass.data.get(KEY + "_registered"):
            await hass.http.async_register_static_paths([StaticPathConfig("/"+DOMAIN+"_static", str(Path(__file__).parent / "frontend"), False)])
            websocket_api.async_register_command(hass, snapshot)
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
                rows.append(dict(name=sub.title, setpoint=current_in_amp(hass, sub.data[CONF_SETPOINT]), **a))
        result.append(dict(id=entry.entry_id, name=entry.title, rows=rows, **InstallationStatus(hass, entry).extra_state_attributes))
    connection.send_result(msg["id"], result)
