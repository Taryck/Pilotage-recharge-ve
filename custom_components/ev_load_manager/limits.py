"""One authoritative current limit configuration for the whole installation."""
from math import floor, isfinite

from .const import PHASES, CONF_THRESHOLD_PREFIX, CONF_LIMIT_ENTITY


def valid_limit(value):
    try:
        value = float(value)
        return floor(value) if isfinite(value) and 0.1 <= value <= 10000 else None
    except (TypeError, ValueError):
        return None


def resolve_limits(config, read_current):
    """A selected entity is authoritative, with no silent fixed fallback.

    The common entity applies to each phase, not to the sum of currents.
    Without it the existing, independently adjustable fixed limits apply.
    """
    entity = config.get(CONF_LIMIT_ENTITY)
    if entity:
        return dict.fromkeys(PHASES, valid_limit(read_current(entity)))
    return {p: valid_limit(config.get(CONF_THRESHOLD_PREFIX + p)) for p in PHASES}
