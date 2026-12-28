"""Installation-level supply mappings, including the simulator's actual IDs."""
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, PHASES, CONF_CURRENT_PREFIX

SIMULATOR_DOMAIN = "charging_station_simulator"


def simulator_entity(hass, simulator_id, domain, suffix):
    """Resolve and verify the actual registry owner (including renamed IDs)."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, SIMULATOR_DOMAIN, f"{simulator_id}_{suffix}")
    item = registry.async_get(entity_id) if entity_id else None
    return entity_id if item and item.config_entry_id == simulator_id and item.platform == SIMULATOR_DOMAIN and item.disabled_by is None else None


def simulator_outputs(hass, simulator_id):
    """Resolve only output totals of the linked simulator entry."""
    if not simulator_id:
        return None
    return {p: simulator_entity(hass, simulator_id, "sensor", f"total_{p}") for p in PHASES}


def simulator_charger_matches(hass, simulator_id, key, data):
    """An imported subentry can issue commands only to its own virtual EV."""
    if not simulator_id or not isinstance(key, str):
        return False
    prefix = f"{SIMULATOR_DOMAIN}:{simulator_id}:"
    index = key.removeprefix(prefix)
    if not key.startswith(prefix) or not index.isascii() or not index.isdigit() or len(index) > 3 or not 1 <= int(index) <= 100:
        return False
    if index != f"{int(index):02d}":
        return False
    suffix = f"borne_{index}"
    expected = {
        "setpoint": simulator_entity(hass, simulator_id, "number", suffix + "_setpoint"),
        "control_entity": simulator_entity(hass, simulator_id, "select", suffix + "_command"),
        **{CONF_CURRENT_PREFIX + p: simulator_entity(hass, simulator_id, "sensor", suffix + "_" + p) for p in PHASES},
    }
    return (all(expected.values()) and all(data.get(k) == v for k, v in expected.items())
            and data.get("start_value") == "Charging" and data.get("stop_value") == "Stopped")


def _current_ids(hass, domains, excluded_platforms):
    registry = er.async_get(hass)
    result = []
    for state in hass.states.async_all():
        if state.domain not in domains:
            continue
        entity = registry.async_get(state.entity_id)
        if entity is not None and entity.platform in excluded_platforms:
            continue
        unit = state.attributes.get("unit_of_measurement")
        if unit is None and entity is not None:
            unit = entity.unit_of_measurement
        if unit in ("A", "mA", "kA"):
            result.append(state.entity_id)
    return sorted(result)


def current_candidates(hass):
    return _current_ids(hass, ("sensor",), (DOMAIN,))


def validate_sources(hass, entry, sources):
    """A linked simulation must use its own totals, never physical feedback."""
    expected = simulator_outputs(hass, entry.data.get("simulator_entry_id"))
    if expected is not None:
        if not all(expected.values()):
            return "simulator_missing"
        if sources != expected:
            return "simulator_sources"
        return None
    config = {**entry.data, **entry.options}
    candidates = set(current_candidates(hass))
    for p in PHASES:
        entity_id = sources.get(p)
        if not entity_id or not entity_id.startswith("sensor."):
            return "invalid_sources"
        if entity_id not in candidates and entity_id != config.get(CONF_CURRENT_PREFIX + p):
            return "invalid_sources"
    return None


def source_options(hass, entry, sources):
    error = validate_sources(hass, entry, sources)
    if error:
        raise ValueError(error)
    return {**entry.options, **{CONF_CURRENT_PREFIX + p: sources[p] for p in PHASES}}


def limit_candidates(hass):
    """Only numeric entities explicitly measured in A, mA or kA."""
    return _current_ids(hass, ("sensor", "number", "input_number"), (DOMAIN, SIMULATOR_DOMAIN))


def validate_limit_entity(hass, entity, previous=None):
    if not entity:
        return True
    if not isinstance(entity, str) or not entity.startswith(("sensor.", "number.", "input_number.")):
        return False
    registered = er.async_get(hass).async_get(entity)
    if registered and registered.platform in (DOMAIN, SIMULATOR_DOMAIN):
        return False
    return entity in limit_candidates(hass) or entity == previous
