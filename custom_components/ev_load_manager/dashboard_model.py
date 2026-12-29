"""Read-only dashboard projections and bounded, in-memory chart history.

No recorder dependency, hardware service calls, or scheduling in this module.
A configured but unavailable measurement is always represented by None.
"""
from collections import deque
from math import isfinite
from time import monotonic
from uuid import uuid4

from .limits import resolve_limits, valid_limit
from .const import (
    CONF_CONTROL, CONF_CURRENT_PREFIX, CONF_MAX, CONF_MIN,
    CONF_SETPOINT, CONF_START, CONF_STOP, CONF_THRESHOLD_PREFIX, CONF_LIMIT_ENTITY, PHASES,
    SUBENTRY_TYPE_CHARGER,
)

SAMPLE_SECONDS = 5
HISTORY_MINUTES = 360
MAX_POINTS = HISTORY_MINUTES * 60 // SAMPLE_SECONDS + 1


def _finite(value):
    try:
        value = float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def saved_manual_limits(saved, revision):
    """Keep legacy/effective overrides; a native options save supersedes them."""
    if saved.get("manual_limits_revision") != revision:
        return {}
    limits = saved.get("manual_limits", {})
    valid_keys = {CONF_THRESHOLD_PREFIX + p for p in PHASES}
    if not isinstance(limits, dict) or any(
        key not in valid_keys or _finite(value) is None or not 0.1 <= float(value) <= 10000
        for key, value in limits.items()
    ):
        raise ValueError("Invalid saved manual phase limits")
    return {key: float(value) for key, value in limits.items()}


def effective_limits(entry, read_current):
    """Match the controller's option precedence even when values were overridden."""
    controller = entry.runtime_data.controller
    data = {**entry.data, **entry.options, **controller.manual_limits}
    return resolve_limits(data, read_current)


def connection_label(values):
    """Identify only measured phases; do not guess an inactive charger type."""
    if any(values[p] is None for p in PHASES):
        return None
    used = [p.upper() for p in PHASES if values[p] > .3]
    return "Tri" if len(used) == 3 else " / ".join(used) if used else None


def capture(hass, entry, read_current, *, include_audit=True):
    """Capture a single installation; never mix rows or readings across entries."""
    runtime = entry.runtime_data
    controller = runtime.controller
    config = {**entry.data, **entry.options}
    phase_entities = {p: config.get(CONF_CURRENT_PREFIX + p) for p in PHASES}
    # The sidebar's short in-memory history is live, not Recorder history.
    # Only the linked controller may resolve the simulator's internal telemetry.
    read_measurement = getattr(controller, "_read_current", lambda entity_id: read_current(hass, entity_id))
    currents = {p: read_measurement(phase_entities[p]) for p in PHASES}
    limits = effective_limits(entry, lambda entity: read_current(hass, entity))
    efficiency = None
    if all(_finite(currents[p]) is not None and _finite(limits[p]) is not None and limits[p] > 0 for p in PHASES):
        efficiency = 100 * sum(currents.values()) / sum(limits.values())
    rows = []
    for sub in entry.subentries.values():
        if sub.subentry_type != SUBENTRY_TYPE_CHARGER:
            continue
        d = sub.data
        phases = {p: d.get(CONF_CURRENT_PREFIX + p) for p in PHASES}
        values = {p: read_measurement(phases[p]) if phases[p] else 0.0 for p in PHASES}
        control = hass.states.get(d.get(CONF_CONTROL)) if d.get(CONF_CONTROL) else None
        command = control.state if control is not None else None
        if command in ("unknown", "unavailable", ""):
            command = None
        pending = controller.pending.get(sub.subentry_id)
        saved = runtime.snapshots.get(sub.subentry_id, {})
        setpoint = read_current(hass, d.get(CONF_SETPOINT))
        initial = _finite(saved.get("initial_current_a"))
        min_a = _finite(d.get(CONF_MIN))
        max_a = _finite(d.get(CONF_MAX))
        rows.append({
            "id": sub.subentry_id, "name": sub.title,
            "connection": connection_label(values),
            "setpoint": setpoint, "saved_initial_current_a": initial,
            "min_current_a": min_a, "max_current_a": max_a,
            "setpoint_entity": d.get(CONF_SETPOINT), "control_entity": d.get(CONF_CONTROL),
            "start_value": d.get(CONF_START), "stop_value": d.get(CONF_STOP),
            "command": command, "active": command == d.get(CONF_START) if command is not None else None,
            "stopped_by_module": bool(saved.get("stopped_by_module")),
            "pending": {"action": pending.action, "target": pending.target} if pending else None,
            "modified": bool(saved.get("stopped_by_module")) or (
                initial is not None and setpoint is not None and abs(initial - setpoint) > 0.05
            ),
            **{p + "_entity": phases[p] for p in PHASES},
            **{p + "_current_a": values[p] for p in PHASES},
        })
    return {
        "id": entry.entry_id, "name": entry.title,
        "simulated": bool(entry.data.get("simulator_entry_id")),
        "phase_entities": phase_entities,
        "limit_entity": config.get(CONF_LIMIT_ENTITY),
        "fixed_limits_a": {p: valid_limit(controller._options().get(CONF_THRESHOLD_PREFIX+p)) for p in PHASES},
        "rows": rows, "efficiency_percent": efficiency,
        **{p + "_current_a": currents[p] for p in PHASES},
        **{p + "_threshold_a": limits[p] for p in PHASES},
        **{p + "_excess_a": (max(0.0, currents[p] - limits[p])
                            if currents[p] is not None and limits[p] is not None else None)
           for p in PHASES},
        "recent_regulation_events": list(controller.audit)[-300:] if include_audit else [],
        "operational_events": list(controller.dashboard_audit) if include_audit else [],
    }


class DashboardHistory:
    """One bounded history stream per loaded config entry.

    Clients fetch a full window once and then use the sequence cursor.
    Restart/reload creates a new stream. No synthetic or interpolated readings.
    """
    def __init__(self):
        self.stream = uuid4().hex
        self.points = deque(maxlen=MAX_POINTS)
        self.sequence = 0

    def append(self, snapshot, timestamp_ms):
        if self.points and timestamp_ms < self.points[-1]["time"]:
            # The wall clock moved backwards: do not draw a false timeline.
            self.points.clear()
            self.stream = uuid4().hex
            self.sequence = 0
        self.sequence += 1
        self.points.append({
            "seq": self.sequence, "time": timestamp_ms,
            "total": [snapshot[p + "_current_a"] for p in PHASES],
            "limit": [snapshot[p + "_threshold_a"] for p in PHASES],
            "chargers": {row["id"]: [row[p + "_current_a"] for p in PHASES]
                         for row in snapshot["rows"]},
        })
        cutoff = timestamp_ms - HISTORY_MINUTES * 60_000
        while self.points and self.points[0]["time"] < cutoff:
            self.points.popleft()

    def read(self, stream=None, after=None):
        reset = (stream != self.stream or after is None
                 or after < (self.points[0]["seq"] - 1 if self.points else self.sequence)
                 or after > self.sequence)
        return {
            "stream": self.stream, "seq": self.sequence, "reset": reset,
            "window_minutes": HISTORY_MINUTES, "sample_seconds": SAMPLE_SECONDS,
            "points": list(self.points) if reset else [p for p in self.points if p["seq"] > after],
        }


class CommandError(ValueError):
    """API error with a stable code the frontend can localize."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


async def apply_manual(hass, entry, kind, target, value, read_current):
    """Use the existing controller's lock, persistence, ack and evaluation path."""
    if not isfinite(value):
        raise CommandError("invalid_value", "Value must be finite")
    controller = entry.runtime_data.controller
    async with controller.lock:
        if controller._stopping:
            raise CommandError("unavailable", "Installation is reloading")
        if kind == "limit":
            if target not in (*PHASES, "all") or not (1 <= value <= 10000 and float(value).is_integer()):
                raise CommandError("invalid_limit", "Invalid phase limit")
            config = controller._options()
            if config.get(CONF_LIMIT_ENTITY):
                raise CommandError("entity_limit", "The limit is defined by a Home Assistant entity")
            keys = [CONF_THRESHOLD_PREFIX + p for p in (PHASES if target == "all" else (target,))]
            old_values = {key: config[key] for key in keys}
            if all(float(old) == value for old in old_values.values()):
                return
            previous = dict(controller.manual_limits)
            controller.manual_limits.update(dict.fromkeys(keys, int(value)))
            try:
                await controller._persist()
            except Exception:
                controller.manual_limits.clear()
                controller.manual_limits.update(previous)
                raise
            controller._record("manual_limit", phase=target, previous=old_values if target == "all" else next(iter(old_values.values())), target=value)
        elif kind == "setpoint":
            sub = entry.subentries.get(target)
            if sub is None or sub.subentry_type != SUBENTRY_TYPE_CHARGER:
                raise CommandError("not_found", "Unknown charger")
            if not float(value).is_integer() or not float(sub.data[CONF_MIN]) <= value <= float(sub.data[CONF_MAX]):
                raise CommandError("invalid_setpoint", "Setpoint outside configured bounds")
            if not controller._valid_simulated_mapping(sub):
                raise CommandError("unavailable", "Simulated charger mapping is invalid; synchronize the simulator again")
            if sub.subentry_id in controller.pending:
                raise CommandError("pending", "Command already pending")
            old = read_current(hass, sub.data[CONF_SETPOINT])
            if old is None:
                raise CommandError("unavailable", "Setpoint unavailable")
            if old == value:
                return
            saved = controller.runtime.snapshots.get(sub.subentry_id)
            if saved is not None:
                previous = saved["initial_current_a"]
                saved["initial_current_a"] = value
                try:
                    await controller._persist()
                except Exception:
                    saved["initial_current_a"] = previous
                    raise
            await controller._issue(sub, "reduce" if value < old else "restore", value, monotonic())
            controller._record("manual_setpoint", charger=sub.title, previous=old, target=value)
        else:
            raise CommandError("invalid_value", "Unknown command")
    controller._request_evaluation()
