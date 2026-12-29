"""Admin-only sidebar, live snapshots, incremental history and manual controls."""
import asyncio
from datetime import datetime, timedelta, timezone
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4
import logging

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
import voluptuous as vol

from .const import DOMAIN, PHASES, VERSION, CONF_LIMIT_ENTITY, CONF_LIMIT_REVISION, CONF_THRESHOLD_PREFIX
from .phase_config import current_candidates, simulator_outputs, source_options, limit_candidates, validate_limit_entity
from .dashboard_model import (
    CommandError, DashboardHistory, SAMPLE_SECONDS, apply_manual, capture,
)
from .sensor import current_in_amp

PATH = "ev-load-manager"
KEY = DOMAIN + "_dashboard"
HISTORY_KEY = KEY + "_histories"
_LOGGER = logging.getLogger(__name__)


async def register(hass, entry):
    lock = hass.data.setdefault(KEY + "_lock", asyncio.Lock())
    async with lock:
        entries = hass.data.setdefault(KEY, {})
        if not entries:
            if not hass.data.get(KEY + "_registered"):
                await hass.http.async_register_static_paths([
                    StaticPathConfig("/" + DOMAIN + "_static", str(Path(__file__).parent / "frontend"), False)
                ])
                websocket_api.async_register_command(hass, snapshot)
                websocket_api.async_register_command(hass, history)
                websocket_api.async_register_command(hass, manual)
                websocket_api.async_register_command(hass, configure_sources)
                websocket_api.async_register_command(hass, configure_limit_source)
                websocket_api.async_register_command(hass, diagnostics)
                websocket_api.async_register_command(hass, strategies)
                hass.data[KEY + "_registered"] = True
            await panel_custom.async_register_panel(
                hass, frontend_url_path=PATH, webcomponent_name=PATH + "-panel",
                module_url="/" + DOMAIN + "_static/panel.js?v=" + VERSION,
                sidebar_title="Pilotage VE", sidebar_icon="mdi:ev-station",
                require_admin=True, embed_iframe=False,
            )
        entries[entry.entry_id] = entry
        histories = hass.data.setdefault(HISTORY_KEY, {})
        if entry.entry_id in histories:
            histories.pop(entry.entry_id)[1]()
        buffer = DashboardHistory()

        @callback
        def sample(now):
            try:
                buffer.append(
                    capture(hass, entry, current_in_amp, include_audit=False),
                    int(now.timestamp() * 1000),
                )
            except Exception:
                # Dashboard telemetry is diagnostic only: never interrupt the controller.
                _LOGGER.exception("Could not sample dashboard for %s", entry.title)

        cancel = async_track_time_interval(hass, sample, timedelta(seconds=SAMPLE_SECONDS))
        histories[entry.entry_id] = (buffer, cancel)
        sample(datetime.now(timezone.utc))

def unregister(hass, entry):
    entries = hass.data.get(KEY, {})
    entries.pop(entry.entry_id, None)
    item = hass.data.get(HISTORY_KEY, {}).pop(entry.entry_id, None)
    if item:
        item[1]()
    if not entries:
        from homeassistant.components.frontend import async_remove_panel
        async_remove_panel(hass, PATH)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def snapshot(hass, connection, msg):
    result = []
    for entry in hass.data.get(KEY, {}).values():
        data = capture(hass, entry, current_in_amp)
        data.update(backend_version=VERSION, source_candidates=current_candidates(hass),
                    limit_candidates=limit_candidates(hass),
                    simulator_outputs=simulator_outputs(hass, entry.data.get("simulator_entry_id")))
        item = hass.data.get(HISTORY_KEY, {}).get(entry.entry_id)
        if item:
            data.update(history_stream=item[0].stream, history_seq=item[0].sequence)
        result.append(data)
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/history",
    vol.Required("entry"): str,
    vol.Optional("stream"): str,
    vol.Optional("after"): vol.All(int, vol.Range(min=0)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def history(hass, connection, msg):
    item = hass.data.get(HISTORY_KEY, {}).get(msg["entry"])
    if item is None:
        connection.send_error(msg["id"], "not_found", "Installation unavailable")
        return
    connection.send_result(msg["id"], item[0].read(msg.get("stream"), msg.get("after")))


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/manual",
    vol.Required("entry"): str,
    vol.Required("kind"): vol.In(["limit", "setpoint"]),
    vol.Required("target"): str,
    vol.Required("value"): vol.Coerce(float),
})
@websocket_api.require_admin
@websocket_api.async_response
async def manual(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Installation unavailable")
        return
    try:
        await apply_manual(hass, entry, msg["kind"], msg["target"], msg["value"], current_in_amp)
    except CommandError as exc:
        connection.send_error(msg["id"], exc.code, str(exc))
        return
    except Exception as exc:
        _LOGGER.exception("Dashboard manual command failed for %s", entry.title)
        connection.send_error(msg["id"], "invalid", str(exc))
        return
    connection.send_result(msg["id"])

@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/configure_sources",
    vol.Required("entry"): str,
    vol.Required("sources"): vol.Schema({vol.Required(p): str for p in PHASES}),
})
@websocket_api.require_admin
@websocket_api.async_response
async def configure_sources(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Installation unavailable")
        return
    try:
        options = source_options(hass, entry, msg["sources"])
    except ValueError as exc:
        connection.send_error(msg["id"], str(exc), str(exc))
        return
    # Keep manual limits, timeouts, charger subentries and simulation ownership.
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/configure_limit_source",
    vol.Required("entry"): str,
    vol.Required("entity"): vol.Any(None, str),
    vol.Optional("fixed_value_a"): vol.All(vol.Coerce(float), vol.Range(min=.1, max=10000)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def configure_limit_source(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Installation unavailable")
        return
    previous = {**entry.data, **entry.options}.get(CONF_LIMIT_ENTITY)
    entity = msg["entity"] or None
    if not validate_limit_entity(hass, entity, previous):
        connection.send_error(msg["id"], "invalid_limit_entity", "Select an external current-limit entity")
        return
    options = {**entry.options, CONF_LIMIT_ENTITY: entity}
    if "fixed_value_a" in msg:
        from .limits import valid_limit
        value = valid_limit(msg["fixed_value_a"])
        if entity or value is None or value < 1 or value != msg["fixed_value_a"]:
            connection.send_error(msg["id"], "invalid_limit", "Invalid fixed limit")
            return
        options.update({CONF_THRESHOLD_PREFIX+p: value for p in PHASES})
        options[CONF_LIMIT_REVISION] = uuid4().hex
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])

@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/diagnostics",
    vol.Required("entry"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def diagnostics(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Installation unavailable")
        return
    controller = entry.runtime_data.controller
    history_item = hass.data.get(HISTORY_KEY, {}).get(entry.entry_id)
    data = capture(hass, entry, current_in_amp, include_audit=False)
    connection.send_result(msg["id"], {
        "version": VERSION, "exported_at": datetime.now(timezone.utc).isoformat(),
        "installation": data, "history": history_item[0].read() if history_item else None,
        "operational_events": list(controller.dashboard_audit),
        "detailed_events": list(controller.audit),
        "pending": {sid: asdict(pending) for sid, pending in controller.pending.items()},
        "settings": {key: controller._options().get(key)
                     for key in ("ack_timeout", "control_interval", "settle_delay")},
        "snapshots": entry.runtime_data.snapshots,
    })


@websocket_api.websocket_command({
    vol.Required('type'): DOMAIN + '/strategies',
    vol.Required('entry'): str,
    vol.Required('action'): vol.In(['list','upload','edit','select','delete','download','example','test','delay']),
    vol.Optional('name'): str,
    vol.Optional('source'): str,
    vol.Optional('seconds'): vol.All(int, vol.Range(min=0,max=300)),
    vol.Optional('seed', default=42): vol.All(int, vol.Range(min=0,max=2147483647)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def strategies(hass, connection, msg):
    """Catalogue is per installation; testing never calls hardware services."""
    from .strategy_catalog import (SELECTED, list_catalogue, source_for, example_source,
                                   next_options, compile_source, scenarios, evaluate_case)
    entry = hass.data.get(KEY, {}).get(msg['entry'])
    if entry is None:
        connection.send_error(msg['id'], 'not_found', 'Installation unavailable')
        return
    action, name = msg['action'], msg.get('name')
    try:
        def listing(options):
            return {'strategies': list_catalogue(options), 'selected': options.get(SELECTED,''),
                    'delay': options.get('recovery_stable_seconds',15)}
        if action == 'list':
            result = await hass.async_add_executor_job(listing, entry.options)
        elif action == 'delay':
            options = {**entry.options, 'recovery_stable_seconds':msg['seconds']}
            hass.config_entries.async_update_entry(entry, options=options)
            result = {'seconds':msg['seconds']}
        elif action == 'example':
            result = await hass.async_add_executor_job(example_source, name)
        elif action == 'download':
            result = await hass.async_add_executor_job(source_for, entry.options, name)
        elif action in ('upload','edit','select','delete'):
            options = await hass.async_add_executor_job(next_options, entry.options, action, name, msg.get('source'))
            hass.config_entries.async_update_entry(entry, options=options)
            result = await hass.async_add_executor_job(listing, options)
        else:
            controller = entry.runtime_data.controller
            _, limits, chargers = controller._state()
            subs = {s.subentry_id:s for s in controller._subs()}
            from .const import CONF_CURRENT_PREFIX
            rows = [{'id':c.identifier, 'name':subs[c.identifier].title, 'min_a':c.minimum, 'max_a':c.maximum,
                     'phases':[p for p in PHASES if subs[c.identifier].data.get(CONF_CURRENT_PREFIX+p)]} for c in chargers]
            # Use observed/virtual connection where known; otherwise configured mappings.
            for row, c in zip(rows, chargers):
                used = controller._recovery_phases(c, subs[c.identifier])
                if used:
                    row['phases'] = list(used)
            policy = await hass.async_add_executor_job(compile_source, await hass.async_add_executor_job(source_for, entry.options, name)) if name else None
            result = {'seed':msg['seed'], 'cases': [], 'offline':True}
            for case in scenarios(rows, limits, msg['seed']):
                proposed = await asyncio.wait_for(hass.async_add_executor_job(policy, case[0]), timeout=.25) if policy else {}
                result['cases'].append(await hass.async_add_executor_job(evaluate_case, case, proposed))
    except (ValueError, KeyError, TypeError, asyncio.TimeoutError) as exc:
        connection.send_error(msg['id'], 'invalid_strategy', str(exc) or 'Strategy timed out')
        return
    except Exception:
        _LOGGER.exception('Strategy operation failed')
        connection.send_error(msg['id'], 'invalid_strategy', 'Strategy could not be evaluated')
        return
    connection.send_result(msg['id'], result)
