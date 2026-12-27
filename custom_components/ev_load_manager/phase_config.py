"""Installation-level supply mappings, including the simulator's actual IDs."""
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, PHASES, CONF_CURRENT_PREFIX

SIMULATOR_DOMAIN = "charging_station_simulator"


def simulator_outputs(hass, simulator_id):
    """Resolve only output totals of the linked simulator entry."""
    if not simulator_id:
        return None
    registry = er.async_get(hass)
    return {
        p: registry.async_get_entity_id("sensor", SIMULATOR_DOMAIN, f"{simulator_id}_total_{p}")
        for p in PHASES
    }


def current_candidates(hass):
    registry = er.async_get(hass)
    return sorted(
        state.entity_id for state in hass.states.async_all("sensor")
        if (state.attributes.get("device_class") == "current"
            or str(state.attributes.get("unit_of_measurement", "")).lower() in ("a", "ma", "ka"))
        and (not (entity := registry.async_get(state.entity_id)) or entity.platform != DOMAIN)
    )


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
    """Offer external current-valued entities and numeric helpers in amperes."""
    registry = er.async_get(hass)
    return sorted(
        state.entity_id for state in hass.states.async_all()
        if state.domain in ("sensor", "number", "input_number")
        and (state.attributes.get("unit_of_measurement") in ("A", "mA", "kA")
             or (state.domain in ("number", "input_number")
                 and not state.attributes.get("unit_of_measurement")))
        and (not (entity := registry.async_get(state.entity_id))
             or entity.platform not in (DOMAIN, SIMULATOR_DOMAIN))
    )


def validate_limit_entity(hass, entity, previous=None):
    if not entity:
        return True
    if not isinstance(entity, str) or not entity.startswith(("sensor.", "number.", "input_number.")):
        return False
    registered = er.async_get(hass).async_get(entity)
    if registered and registered.platform in (DOMAIN, SIMULATOR_DOMAIN):
        return False
    return entity in limit_candidates(hass) or entity == previous
