"""Non-blocking, per-phase EV charge regulation for Home Assistant.

Reductions are planned together; upward recovery is globally paced.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timezone
from dataclasses import dataclass, replace
import logging
from math import ceil, floor, isfinite
from datetime import timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import (
    CONF_CONTROL, CONF_CURRENT_PREFIX, CONF_MAX, CONF_MIN, CONF_SETPOINT,
    CONF_START, CONF_STOP, CONF_THRESHOLD_PREFIX, CONF_LIMIT_ENTITY, PHASES, SUBENTRY_TYPE_CHARGER,
    CONF_ACK_TIMEOUT, CONF_CONTROL_INTERVAL, CONF_SETTLE_DELAY,
    DEFAULT_ACK_TIMEOUT, DEFAULT_CONTROL_INTERVAL, DEFAULT_SETTLE_DELAY,
)
from .limits import resolve_limits
from .planner import Charger, excesses, regulation_context, RecoveryCandidate, plan_adjustments
from .sensor import current_in_amp
from .phase_config import simulator_charger_matches

_LOGGER = logging.getLogger(__name__)
EPS = 0.05
PHYSICAL_TOLERANCE = 0.4
RECOVERY_STABLE_SECONDS = 15.0
RECOVERY_INTERVAL_SECONDS = 10.0
RECOVERY_HEADROOM_A = 0.0
RECOVERY_MAX_STEP_A = 4
RECOVERY_FAST_FRACTION = 0.8
OVERLOAD_REMINDER_SECONDS = 30.0
PHYSICAL_MAX_WAIT_SECONDS = 90.0


@dataclass
class Pending:
    """Action sent to a charger; the entity state is its acknowledgement."""
    action: str
    target: float | str
    sent_at: float
    attempts: int = 0
    sending: bool = False
    source_setpoint: float | None = None
    measured_at_send: dict[str, float | None] | None = None
    best_measured: dict[str, float | None] | None = None
    last_progress_at: float | None = None
    entity_confirmed: bool = False
    service_error: str | None = None
    command_id: int | None = None
    steady_since: float | None = None
    steady_readings: dict[str, float | None] | None = None


def _number(hass: HomeAssistant, entity_id: str | None) -> float | None:
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable", ""):
        return None
    try:
        result = float(state.state)
        return result if isfinite(result) else None
    except (ValueError, TypeError):
        return None


class LoadController:
    """Independent acknowledgements, fast multi-charger shedding and recovery."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.hass, self.entry = hass, entry
        self.runtime = entry.runtime_data
        self.lock = asyncio.Lock()
        self.remove_callbacks = []
        self.pending: dict[str, Pending] = {}
        self.ready_at: dict[str, float] = {}
        self.failed_stop_until: dict[str, float] = {}
        self.startup_grace_until: dict[str, float] = {}
        self._dirty = False
        self._task: asyncio.Task | None = None
        self._command_tasks: set[asyncio.Task] = set()
        self._stopping = False
        self._last_error: str | None = None
        self._last_notification: str | None = None
        self.audit = deque(maxlen=4000)
        self.dashboard_audit = deque(maxlen=500)
        self.manual_limits = dict(getattr(self.runtime, 'manual_limits', {}))
        self._previous_overload = None
        self._last_overload_report = 0.0
        self._normal_since: float | None = None
        self._phase_normal_since = {}
        self._next_recovery_at = 0.0
        self._failed_recovery = None
        self._residual = None
        self._last_residual_report = 0.0
        self._sequence = 0
        self._command_sequence = 0
        self._limit_unavailable = False
        self._invalid_simulator_mappings = set()
        self.reduction_policy = None
        self._policy_error = False

    def _options(self) -> dict:
        return {**self.entry.data, **self.entry.options, **self.manual_limits}

    def _setting(self, key, default):
        return self._options().get(key, default)

    def _recovery_delay(self):
        value = self._setting("recovery_stable_seconds", RECOVERY_STABLE_SECONDS)
        return float(value) if isinstance(value, (int, float)) and isfinite(value) and 0 <= value <= 300 else RECOVERY_STABLE_SECONDS

    def _subs(self):
        return [s for s in self.entry.subentries.values()
                if s.subentry_type == SUBENTRY_TYPE_CHARGER]

    async def async_start(self) -> None:
        data = self._options()
        entities = [data.get(f"{CONF_CURRENT_PREFIX}{p}") for p in PHASES]
        entities.append(data.get(CONF_LIMIT_ENTITY))
        for sub in self._subs():
            entities.extend((sub.data.get(CONF_SETPOINT), sub.data.get(CONF_CONTROL)))
            entities.extend(sub.data.get(f"{CONF_CURRENT_PREFIX}{p}") for p in PHASES)
        ids = list(set(filter(None, entities)))
        if ids:
            self.remove_callbacks.append(
                async_track_state_change_event(self.hass, ids, self._changed)
            )
        # In-process signal, not a HA bus/state event: no Recorder traffic.
        simulator_id = self.entry.data.get("simulator_entry_id")
        if simulator_id:
            self.remove_callbacks.append(async_dispatcher_connect(
                self.hass, f"charging_station_simulator_{simulator_id}_updated_live",
                self._live_changed))
        self.remove_callbacks.append(
            async_track_time_interval(
                self.hass, self._periodic,
                timedelta(seconds=float(self._setting(
                    CONF_CONTROL_INTERVAL, DEFAULT_CONTROL_INTERVAL
                ))),
            )
        )
        self._request_evaluation()

    async def async_stop(self) -> None:
        self._stopping = True
        for remove in self.remove_callbacks:
            remove()
        self.remove_callbacks.clear()
        if self._task is not None:
            await self._task
        for task in tuple(self._command_tasks):
            task.cancel()
        if self._command_tasks:
            await asyncio.gather(*self._command_tasks, return_exceptions=True)
        self.pending.clear()
        async with self.lock:
            pass

    @callback
    def _changed(self, event) -> None:
        self._request_evaluation()

    @callback
    def _live_changed(self):
        self._request_evaluation()

    @callback
    def _periodic(self, now) -> None:
        self._request_evaluation()

    @callback
    def _request_evaluation(self) -> None:
        if self._stopping:
            return
        self._dirty = True
        if self._task is None or self._task.done():
            self._task = self.hass.async_create_task(self.async_evaluate())

    def _record(self, event: str, **data) -> None:
        """Trace decisions, virtual steps, commands and acknowledgements.

        Logs are available via HA logbook, integration logger, custom event,
        and the last 20 items on the installation status sensor.
        """
        self._sequence += 1
        entry = {
            "seq": self._sequence,
            "time": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "entry_id": self.entry.entry_id,
            **data,
        }
        self.audit.append(entry)
        # Preserve operational events even when a large virtual plan has many steps.
        if event not in ("calculation_step", "physical_progress", "calculation_start"):
            self.dashboard_audit.append(entry)
        if event in ("calculation_step", "physical_progress", "calculation_start"):
            _LOGGER.debug("EV Load Manager | %s | %s", event, data)
            return
        _LOGGER.info("EV Load Manager | %s | %s", event, data)
        self.hass.bus.async_fire("ev_load_manager_audit", entry)
        # HA Logbook persists operational traces; virtual steps stay in memory.
        message = f"{event}: " + ", ".join(f"{k}={v}" for k, v in data.items())
        self.hass.async_create_task(self._logbook(message))

    async def _logbook(self, message: str) -> None:
        """Journal is best effort; a disabled Logbook must not stop regulation."""
        try:
            await self.hass.services.async_call(
                "logbook", "log",
                {"name": "EV Load Manager", "message": message,
                 "domain": "ev_load_manager"}, blocking=False,
            )
        except Exception:
            _LOGGER.debug("Could not forward regulation event to Logbook", exc_info=True)

    async def _notify_error(self, message: str):
        _LOGGER.error("EV load management: %s", message)
        self._record("error", message=message)
        if self._last_notification == message:
            return
        self._last_notification = message
        await self.hass.services.async_call(
            "persistent_notification", "create",
            {"title": "EV Load Manager: regulation error",
             "message": message,
             "notification_id": f"ev_load_manager_error_{self.entry.entry_id}"},
            blocking=False,
        )

    async def _persist(self):
        await self.runtime.store.async_save({
            "snapshots": self.runtime.snapshots,
            "manual_limits": self.manual_limits,
            "manual_limits_revision": getattr(self.runtime, "manual_limits_revision", None),
        })
        self.hass.bus.async_fire(
            "ev_load_manager_snapshot_updated", {"entry_id": self.entry.entry_id}
        )

    async def _remember(self, sub, setpoint: float, *, persist=True):
        if sub.subentry_id in self.runtime.snapshots:
            return False
        state = self.hass.states.get(sub.data[CONF_CONTROL])
        self.runtime.snapshots[sub.subentry_id] = {
            "initial_current_a": setpoint,
            "initial_command": state.state if state else None,
            "initial_phase_currents_a": {
                p: self._read_current(sub.data.get(f"{CONF_CURRENT_PREFIX}{p}"))
                if sub.data.get(f"{CONF_CURRENT_PREFIX}{p}") else 0.0
                for p in PHASES
            },
            "stopped_by_module": False,
        }
        if persist:
            await self._persist()
        return True

    def _state(self):
        data = self._options()
        totals = {
            p: self._read_current(data[f"{CONF_CURRENT_PREFIX}{p}"])
            for p in PHASES
        }
        limits = resolve_limits(data, lambda entity: current_in_amp(self.hass, entity))
        chargers = []
        for sub in self._subs():
            d = sub.data
            currents = {}
            for p in PHASES:
                entity_id = d.get(f"{CONF_CURRENT_PREFIX}{p}")
                currents[p] = self._read_current(entity_id) if entity_id else 0.0
            control = self.hass.states.get(d[CONF_CONTROL])
            active = control is not None and control.state == d[CONF_START]
            low, high = float(d[CONF_MIN]), float(d[CONF_MAX])
            if not all(isfinite(x) for x in (low, high)) or not 0 <= ceil(low) <= floor(high) <= 1000:
                raise ValueError(f"Invalid current limits for charger {sub.title}")
            snapshot = self.runtime.snapshots.get(sub.subentry_id, {})
            chargers.append(Charger(
                identifier=sub.subentry_id,
                currents=currents, setpoint=_number(self.hass, d[CONF_SETPOINT]),
                minimum=ceil(low), maximum=floor(high), original=(floor(snapshot["initial_current_a"]) if snapshot.get("initial_current_a") is not None else None),
                active=active,
            ))
        return totals, limits, chargers

    def _entity_acknowledged(self, sub, pending: Pending) -> bool:
        d = sub.data
        if pending.action in ("reduce", "restore", "prepare_restart"):
            value = _number(self.hass, d[CONF_SETPOINT])
            return value is not None and abs(value - float(pending.target)) <= 0.1
        state = self.hass.states.get(d[CONF_CONTROL])
        if state is None:
            return False
        domain = d[CONF_CONTROL].split(".", 1)[0]
        if domain in ("number", "input_number"):
            try:
                return abs(float(state.state) - float(pending.target)) <= 0.1
            except (ValueError, TypeError):
                return False
        return state.state == pending.target

    def _measured(self, sub):
        return {p: self._read_current(sub.data.get(f"{CONF_CURRENT_PREFIX}{p}"))
                if sub.data.get(f"{CONF_CURRENT_PREFIX}{p}") else 0.0 for p in PHASES}

    def _upward_expected(self, sub, pending):
        """Expected upper draw on connected phases; not an installation limit."""
        attrs = self._sim_attributes(sub)
        target = float(pending.target) if pending.action == "restore" else _number(self.hass, sub.data[CONF_SETPOINT])
        if target is None:
            return {}
        demand = attrs.get("simulator_vehicle_demand_a")
        if isinstance(demand, (int, float)) and isfinite(demand):
            target = min(target, demand)
            expected = attrs.get("simulator_expected_draw_a")
            if isinstance(expected, (int, float)) and isfinite(expected) and expected > 0:
                target = min(target, expected)
        used = attrs.get("simulator_active_phases")
        if not used:
            previous = pending.measured_at_send or {}
            if pending.action == "start":
                previous = self.runtime.snapshots.get(sub.subentry_id, {}).get("initial_phase_currents_a") or previous
            used = [p for p in PHASES if (previous.get(p) or 0) > EPS]
            if not used:
                used = [p for p in PHASES if (self._measured(sub).get(p) or 0) > EPS]
        return {p: target for p in used if p in PHASES}

    def _acknowledged(self, sub, pending: Pending, now=None) -> bool:
        if not self._entity_acknowledged(sub, pending):
            return False
        if pending.action == "prepare_restart":
            return True  # setting an inactive charger cannot produce a current
        measured = self._measured(sub)
        if any(v is None for v in measured.values()):
            return False
        if pending.action in ("reduce", "stop"):
            target = 0.0 if pending.action == "stop" else float(pending.target)
            return all(abs(v) <= target + PHYSICAL_TOLERANCE for v in measured.values())
        if pending.action in ("restore", "start"):
            # A manual setpoint change while stopped, or a vehicle that has
            # disconnected during a rise, cannot be expected to consume.
            control = self.hass.states.get(sub.data[CONF_CONTROL])
            if (pending.action == "restore" and control is not None
                    and control.state != sub.data[CONF_START]
                    and all(abs(v) <= PHYSICAL_TOLERANCE for v in measured.values())):
                return True
            expected = self._upward_expected(sub, pending)
            if expected and all(abs(measured[p] - target) <= PHYSICAL_TOLERANCE
                                for p, target in expected.items()):
                return True
            # A physical vehicle need not draw its full authorization. Only
            # reconcile a lower observed draw after a bounded stable period.
            if (now is not None and pending.steady_since is not None
                    and now - pending.steady_since >= max(5., self._recovery_delay())
                    and any(v > EPS for v in measured.values())
                    and all(measured[p] <= target + PHYSICAL_TOLERANCE for p, target in expected.items())):
                return True
            return False
        return True

    def _command_details(self, pending):
        before = pending.source_setpoint
        delta = (float(pending.target) - before
                 if before is not None and isinstance(pending.target, (int, float))
                 and pending.action in ("reduce", "restore", "prepare_restart") else None)
        return {"action": pending.action, "target": pending.target, "before_a": before,
                "delta_a": delta, "command_id": pending.command_id}

    def _valid_simulated_mapping(self, sub):
        simulator_id = self.entry.data.get("simulator_entry_id")
        return not simulator_id or simulator_charger_matches(
            self.hass, simulator_id, getattr(sub, "unique_id", None), sub.data)

    async def _send(self, sub, pending: Pending) -> None:
        """Send one service call; do not wait for acknowledgement here."""
        d = sub.data
        if not self._valid_simulated_mapping(sub):
            raise ValueError("Refusing command outside linked simulated charger")
        if pending.action in ("reduce", "restore", "prepare_restart"):
            entity_id = d[CONF_SETPOINT]
            if entity_id.split(".", 1)[0] not in ("number", "input_number"):
                raise ValueError(f"Unsupported setpoint entity: {entity_id}")
            low, high = float(d[CONF_MIN]), float(d[CONF_MAX])
            if not float(pending.target).is_integer() or not low <= float(pending.target) <= high:
                raise ValueError(f"Setpoint outside bounds for {sub.title}")
            service = "set_value"
            params = {"entity_id": entity_id, "value": pending.target}
        else:
            entity_id = d[CONF_CONTROL]
            domain = entity_id.split(".", 1)[0]
            if domain in ("select", "input_select"):
                service = "select_option"
                params = {"entity_id": entity_id, "option": pending.target}
            elif domain in ("switch", "input_boolean"):
                if pending.target not in ("on", "off"):
                    raise ValueError("Binary control must be on or off")
                service = "turn_on" if pending.target == "on" else "turn_off"
                params = {"entity_id": entity_id}
            elif domain in ("number", "input_number"):
                service = "set_value"
                value = float(pending.target)
                if not isfinite(value):
                    raise ValueError("Non-finite control value")
                params = {"entity_id": entity_id, "value": value}
            else:
                raise ValueError(f"Unsupported command entity: {entity_id}")
        domain = entity_id.split(".", 1)[0]
        await self.hass.services.async_call(domain, service, params, blocking=True)

    async def _send_background(self, sub, pending: Pending):
        pending.sending = True
        try:
            await asyncio.wait_for(
                self._send(sub, pending),
                timeout=float(self._setting(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT)),
            )
        except Exception as exc:
            pending.service_error = f"{type(exc).__name__}: {exc}"
            self._record("command_error", charger=sub.title, **self._command_details(pending),
                         message=pending.service_error)
            _LOGGER.exception("Service call failed for %s (%s)", sub.title, pending.action)
        finally:
            pending.sending = False
            self._request_evaluation()

    def _schedule_command(self, sub, pending):
        task = self.hass.async_create_task(self._send_background(sub, pending))
        self._command_tasks.add(task)
        task.add_done_callback(self._command_tasks.discard)

    async def _issue(self, sub, action: str, target: float | str, now: float):
        if sub.subentry_id in self.pending:
            return False
        if not self._valid_simulated_mapping(sub):
            if sub.subentry_id not in self._invalid_simulator_mappings:
                self._invalid_simulator_mappings.add(sub.subentry_id)
                await self._notify_error("Simulated charger mapping is invalid; synchronize the simulator again.")
            return False
        self._invalid_simulator_mappings.discard(sub.subentry_id)
        source = _number(self.hass, sub.data[CONF_SETPOINT])
        before = self._measured(sub) if action in ("reduce", "stop", "restore", "start") else None
        self._command_sequence += 1
        pending = Pending(action=action, target=target, sent_at=now, attempts=1,
                          sending=True, source_setpoint=source,
                          measured_at_send=before,
                          best_measured=dict(before) if before else None,
                          last_progress_at=now, command_id=self._command_sequence)
        self.pending[sub.subentry_id] = pending
        self._record("command", charger=sub.title, **self._command_details(pending),
                     measured_before=before)
        if action in ("restore", "prepare_restart", "start"):
            self._next_recovery_at = now + RECOVERY_INTERVAL_SECONDS
        if action == "start":
            # Guard the first physical ramp BEFORE the control entity may
            # flip to "active". _prune_snapshots runs ahead of ack processing.
            settle = float(self._setting(CONF_SETTLE_DELAY, DEFAULT_SETTLE_DELAY))
            self.startup_grace_until[sub.subentry_id] = now + max(3.0, settle + 2.0)
        self._schedule_command(sub, pending)
        return True

    def _physical_progress(self, sub, pending: Pending, now: float) -> None:
        """A large current adjustment needs time; retain it while progressing.

        A change of at least 0.5 A beats the 0.4 A peak-to-peak random noise on
        each phase in the test simulator. This refreshes the inactivity timer,
        not the absolute deadline; measured current must reach the requested
        ceiling before the action is acknowledged.
        """
        if pending.action not in ("reduce", "stop", "restore", "start") or not pending.best_measured:
            return
        advanced = False
        for phase, previous in pending.best_measured.items():
            if previous is None:
                continue
            entity = sub.data.get(f"{CONF_CURRENT_PREFIX}{phase}")
            current = self._read_current(entity)
            direction = -1 if pending.action in ("reduce", "stop") else 1
            if current is not None and direction * (current - previous) >= 0.5:
                pending.best_measured[phase] = current
                advanced = True
        if advanced:
            pending.last_progress_at = now
            self._record("physical_progress", charger=sub.title,
                         currents=pending.best_measured)

    async def _expire_pending(self, subs: dict, now: float):
        delay = float(self._setting(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT))
        settle = float(self._setting(CONF_SETTLE_DELAY, DEFAULT_SETTLE_DELAY))
        for sid, pending in list(self.pending.items()):
            sub = subs.get(sid)
            if sub is None:
                self.pending.pop(sid, None)
                continue
            if pending.sending:
                continue
            if self._entity_acknowledged(sub, pending) and not pending.entity_confirmed:
                pending.entity_confirmed = True
                pending.last_progress_at = now
                if not self._acknowledged(sub, pending):
                    self._record("entity_confirmed", charger=sub.title,
                                 **self._command_details(pending), measured=self._measured(sub))
            if pending.entity_confirmed and pending.action in ("restore", "start"):
                measured = self._measured(sub)
                if (pending.steady_readings is None
                        or any(measured[p] is None or pending.steady_readings[p] is None
                               or abs(measured[p] - pending.steady_readings[p]) > PHYSICAL_TOLERANCE for p in PHASES)):
                    pending.steady_readings = measured
                    pending.steady_since = now
            if self._acknowledged(sub, pending, now):
                self._record("acknowledged", charger=sub.title,
                             **self._command_details(pending), measured=self._measured(sub))
                self.pending.pop(sid, None)
                self.ready_at[sid] = now + settle
                if pending.action == "stop":
                    snap = self.runtime.snapshots.get(sid)
                    if snap is not None:
                        snap["stopped_by_module"] = True
                        await self._persist()
                elif pending.action == "start":
                    # A freshly restarted charger may still draw zero while
                    # it ramps up physically; do not erase its snapshot yet.
                    self.startup_grace_until[sid] = now + max(3.0, settle + 2.0)
                    snap = self.runtime.snapshots.get(sid)
                    if snap is not None:
                        snap["stopped_by_module"] = False
                        await self._persist()
                elif pending.action == "restore":
                    snap = self.runtime.snapshots.get(sid)
                    if snap is not None:
                        ceiling = min(float(snap["initial_current_a"]), float(sub.data[CONF_MAX]))
                        if float(pending.target) >= ceiling - EPS:
                            self.runtime.snapshots.pop(sid, None)
                            await self._persist()
                continue
            self._physical_progress(sub, pending, now)
            if (not pending.service_error and now - pending.sent_at < PHYSICAL_MAX_WAIT_SECONDS
                    and now - (pending.last_progress_at if pending.last_progress_at is not None
                               else pending.sent_at) < (max(delay, self._recovery_delay()+1, 6.)
                                   if pending.entity_confirmed and pending.action in ("restore", "start") else delay)):
                continue
            self.pending.pop(sid, None)
            self._record("ack_timeout", charger=sub.title, **self._command_details(pending),
                         delay_seconds=round(max(0, now - pending.sent_at), 2),
                         reason=("service_error" if pending.service_error else
                                 "physical_response" if pending.entity_confirmed else "entity_state"),
                         service_error=pending.service_error, measured=self._measured(sub),
                         observed_setpoint=_number(self.hass, sub.data[CONF_SETPOINT]))
            if pending.action in ("reduce", "restore", "start", "prepare_restart"):
                # No retry: the next action is immediate stop. Other charger
                # acknowledgements do not hold up this decision.
                await self._issue(sub, "stop", sub.data[CONF_STOP], now)
            elif pending.action == "stop":
                self.ready_at[sid] = now + delay
                self.failed_stop_until[sid] = now + delay
                await self._notify_error(
                    f"Charger {sub.title} did not acknowledge stop. Check the physical installation."
                )
            else:
                await self._notify_error(
                    f"Charger {sub.title} did not acknowledge {pending.action}."
                )

    async def _prune_snapshots(self, chargers):
        subs = {s.subentry_id: s for s in self._subs()}
        changed = False
        for charger in chargers:
            sid = charger.identifier
            snap = self.runtime.snapshots.get(sid)
            if snap is None:
                continue
            # Zero draw can indicate completion, but not during a pending
            # command or a known ramp.
            no_draw = all(value is not None and abs(value) <= EPS
                          for value in charger.currents.values())
            if (charger.active and no_draw and sid not in self.pending
                    and not any(self._forecast(charger, subs[sid]).values())
                    and asyncio.get_running_loop().time() >=
                    self.startup_grace_until.get(sid, 0)):
                self.pending.pop(sid, None)
                self.runtime.snapshots.pop(sid, None)
                changed = True
                continue
            if sid in self.pending:
                continue
            sub = subs[sid]
            # A fully charged EV is not a suspended session, even if an old
            # load-shedding snapshot still says "stopped_by_module".
            if self._sim_attributes(sub).get("simulator_session_state") == "complete":
                self.runtime.snapshots.pop(sid, None)
                changed = True
                continue
            if not charger.active and not snap.get("stopped_by_module"):
                self.runtime.snapshots.pop(sid, None)
                changed = True
            elif (charger.active and charger.setpoint is not None
                  and not snap.get("stopped_by_module")
                  and abs(charger.setpoint - min(
                      floor(snap["initial_current_a"]), charger.maximum
                  )) <= EPS):
                self.runtime.snapshots.pop(sid, None)
                changed = True
        if changed:
            await self._persist()

    def _live_reading(self, entity_id):
        """Use only the explicitly imported parking, never a physical installation."""
        simulator_id = self.entry.data.get("simulator_entry_id")
        if not simulator_id:
            return None
        readers = getattr(self.hass, "data", {}).get("charging_station_simulator_live_readers", {})
        runtime = readers.get(simulator_id)
        return runtime.read_live(entity_id) if runtime is not None else None

    def _read_current(self, entity_id):
        reading = self._live_reading(entity_id)
        # A matched source with no reading remains unavailable; don't replace
        # it with a stale published HA value. Older simulators fall back to HA.
        if reading is not None and "current_a" in reading:
            return reading["current_a"]
        return current_in_amp(self.hass, entity_id)

    def _sim_attributes(self, sub):
        """Use simulator metadata only for an explicitly linked installation."""
        if not self.entry.data.get("simulator_entry_id"):
            return {}
        reading = self._live_reading(sub.data[CONF_SETPOINT])
        if reading is not None and "attributes" in reading:
            return reading["attributes"]
        entity = self.hass.states.get(sub.data[CONF_SETPOINT])
        return getattr(entity, "attributes", {}) or {}

    def _forecast(self, charger, sub):
        """Projected physical draw, excluding idle authorizations.

        Never discount a real reading above the expected ceiling. Anticipate
        an unfinished simulator ramp; only committed reductions may lower
        the projection below the current measurement.
        """
        measured = dict(charger.currents)
        if not charger.active:
            return measured  # includes the actual ramp-down, never its setpoint
        attrs = self._sim_attributes(sub)
        phases = attrs.get("simulator_active_phases")
        demand = attrs.get("simulator_vehicle_demand_a")
        if (not isinstance(phases, (list, tuple)) or not phases
                or any(p not in PHASES for p in phases)
                or not isinstance(demand, (float, int)) or not isfinite(demand)
                or charger.setpoint is None):
            return measured
        ceiling = min(demand, charger.setpoint)
        expected = attrs.get("simulator_expected_draw_a")
        if isinstance(expected, (float, int)) and isfinite(expected) and expected >= 0:
            ceiling = min(ceiling, expected)
        return {p: (None if measured[p] is None else
                    max(measured[p], ceiling)
                    if p in phases else measured[p])
                for p in PHASES}

    def _recovery_phases(self, charger, sub, snapshot=None):
        """Configured phases for a linked simulator; measured phases otherwise."""
        phases = self._sim_attributes(sub).get("simulator_active_phases")
        if isinstance(phases, (list, tuple)) and phases and all(p in PHASES for p in phases):
            return tuple(p for p in PHASES if p in phases)
        if snapshot is not None:
            measured = snapshot.get("initial_phase_currents_a") or {}
            return tuple(p for p in PHASES if (measured.get(p) or 0) > EPS) or PHASES
        return charger.phases()

    def _project(self, totals, chargers, subs):
        """Account for remaining physical effects, not original deltas twice."""
        projected_totals = dict(totals)
        projected_chargers = []
        for c in chargers:
            forecast = self._forecast(c, subs[c.identifier])
            pending = self.pending.get(c.identifier)
            if pending and pending.action in ("reduce", "stop"):
                target = float(pending.target) if pending.action == "reduce" else 0.0
                forecast = {p: min(v, target) if v is not None else None
                            for p, v in forecast.items()}
            elif pending and pending.action in ("restore", "start") and (c.active or pending.action == "start"):
                # Reserve an already commanded increase even before the
                # entity or the real vehicle has responded. Never double-add
                # current already measured or counted in the forecast.
                target = float(pending.target) if pending.action == "restore" else c.setpoint
                if target is not None:
                    used = self._recovery_phases(c, subs[c.identifier],
                        self.runtime.snapshots.get(c.identifier)) or PHASES
                    demand = self._sim_attributes(subs[c.identifier]).get("simulator_vehicle_demand_a")
                    if isinstance(demand, (int, float)) and isfinite(demand):
                        target = min(target, demand)
                    forecast = {p: max(v, target) if v is not None and p in used else v
                                for p, v in forecast.items()}
            for p in PHASES:
                if forecast[p] is not None and c.currents[p] is not None:
                    projected_totals[p] += forecast[p] - c.currents[p]
            projected_chargers.append(replace(c, currents=forecast))
        return {p: max(0.0, v) for p,v in projected_totals.items()}, projected_chargers

    def _strategy_context(self, projected_totals, limits, projected, subs,
                          blocked=(), candidates=()):
        return regulation_context(
            projected_totals=projected_totals, limits=limits,
            projected=projected, unavailable_ids=blocked,
            names={sid: sub.title for sid, sub in subs.items()}, candidates=candidates,
            topology={c.identifier: self._recovery_phases(c, subs[c.identifier],
                      self.runtime.snapshots.get(c.identifier) if not c.active else None) for c in projected})

    def _recovery_signature(self, totals, limits, chargers):
        """Reference kept at the last unsuccessful attempt, not every event."""
        structure = (tuple(limits[p] for p in PHASES), tuple(
            (c.identifier, c.active, c.setpoint, c.original, c.minimum, c.maximum, c.phases(),
             bool(self.runtime.snapshots.get(c.identifier, {}).get("stopped_by_module")))
            for c in chargers))
        currents = tuple(totals[p] for p in PHASES) + tuple(
            c.currents[p] for c in chargers for p in PHASES)
        return structure, currents

    def _recovery_changed(self, signature):
        if self._failed_recovery is None:
            return True
        old_structure, old_currents = self._failed_recovery
        structure, currents = signature
        return structure != old_structure or any(
            old != new if old is None or new is None else abs(old-new) >= 1.0
            for old, new in zip(old_currents, currents))

    async def _strategy_proposal(self, context):
        if self.reduction_policy is None:
            return None
        try:
            result = await asyncio.wait_for(
                self.hass.async_add_executor_job(self.reduction_policy, context), timeout=0.25)
            if not isinstance(result, dict):
                raise ValueError("Strategy must return an object")
            self._policy_error = False
            return result
        except Exception:
            if not self._policy_error:
                self._record("reduction_policy_error", message="Custom policy failed; using balanced strategy")
                _LOGGER.warning("Custom strategy failed; using balanced strategy", exc_info=True)
            self._policy_error = True
            self.reduction_policy = None
            return None

    def _rejected_proposals(self, rejected):
        if rejected:
            self._record("reduction_policy_error", message="Invalid strategy targets ignored; built-in strategy completes plan",
                         rejected=rejected)

    async def _run_once(self, now=None):
        now = asyncio.get_running_loop().time() if now is None else now
        subs = {s.subentry_id: s for s in self._subs()}
        totals, limits, chargers = self._state()
        limit_missing = any(value is None for value in limits.values())
        if limit_missing != self._limit_unavailable:
            self._limit_unavailable = limit_missing
            self._record("limit_unavailable" if limit_missing else "limit_available",
                         entity=self._options().get(CONF_LIMIT_ENTITY))
        over = excesses(totals, limits)
        missing = any(v is None for v in over.values())
        hot = {p for p in PHASES if over[p] is not None and over[p] > 0} if not missing else set()
        if hot:
            excess = {p: round(float(over[p]), 3) for p in PHASES}
            if self._previous_overload is None:
                self._record("overload", total=totals, limits=limits, excess=excess)
                self._last_overload_report = now
            elif now - self._last_overload_report >= OVERLOAD_REMINDER_SECONDS:
                self._record("overload_persists", total=totals, limits=limits, excess=excess)
                self._last_overload_report = now
            self._previous_overload = excess
        elif not missing and self._previous_overload is not None:
            self._record("overload_cleared", totals=totals)
            self._previous_overload = None

        await self._prune_snapshots(chargers)
        await self._expire_pending(subs, now)
        if missing:
            self._normal_since = None
            self._phase_normal_since = dict.fromkeys(PHASES)
            return
        # A fresh evaluation is requested for changes during the await.
        projected_totals, projected = self._project(totals, chargers, subs)
        projected_over = excesses(projected_totals, limits)
        projected_hot = {p for p in PHASES if projected_over[p] > 0}
        urgent = bool(projected_hot)
        # A non-blocking global recovery barrier: no new upward command while
        # any preceding command or known physical ramp is still outstanding.
        actual_by_id = {c.identifier: c for c in chargers}
        unsettled = bool(self.pending) or any(
            c.currents[p] is None or actual_by_id[c.identifier].currents[p] is None
            or abs(c.currents[p] - actual_by_id[c.identifier].currents[p]) > PHYSICAL_TOLERANCE
            for c in projected if c.active for p in PHASES)
        phase_busy = set(PHASES) if unsettled else set(hot | projected_hot)
        stable = set()
        for p in PHASES:
            if p in phase_busy:
                self._phase_normal_since[p] = None
            else:
                if p not in self._phase_normal_since:
                    self._phase_normal_since[p] = self._normal_since if self._normal_since is not None else now
                elif self._phase_normal_since[p] is None:
                    self._phase_normal_since[p] = now
                if now - self._phase_normal_since[p] >= self._recovery_delay() and now >= self._next_recovery_at:
                    stable.add(p)
        if urgent or unsettled:
            self._normal_since = None
        elif self._normal_since is None:
            self._normal_since = now
        margin, candidates = self._recovery_candidates(projected, subs, limits, projected_totals, stable, now)
        tighten = {sid for sid, pending in self.pending.items()
                   if pending.action in ("reduce", "restore", "start") and pending.entity_confirmed
                   and not pending.sending and not pending.service_error}
        blocked = (frozenset(self.pending) - tighten) | frozenset(
            sid for sid, until in self.failed_stop_until.items() if now < until)
        signature = self._recovery_signature(projected_totals, limits, projected)
        try_recovery = (not unsettled and bool(self.runtime.snapshots) and
                        any(limits[p] - projected_totals[p] >= 1 for p in stable))
        if not urgent and (not try_recovery or not self._recovery_changed(signature)):
            return
        if urgent:
            self._failed_recovery = None
        context = self._strategy_context(projected_totals, limits, projected, subs, blocked, candidates)
        proposal = await self._strategy_proposal(context)
        if self._stopping:
            return
        if self._dirty:
            # Never apply obsolete upward decisions. An urgent correction
            # is not starved by continuous sensor updates: use fresh replan.
            if not urgent:
                return
            # Re-evaluate immediately with trusted fallback if telemetry changed.
            totals, limits, chargers = self._state()
            if any(v is None for v in totals.values()) or any(v is None for v in limits.values()):
                return
            projected_totals, projected = self._project(totals, chargers, subs)
            projected_over = excesses(projected_totals, limits)
            projected_hot = {p for p in PHASES if projected_over[p] > 0}
            if not projected_hot:
                return
            context = self._strategy_context(projected_totals, limits, projected, subs, blocked)
            proposal, candidates = None, []
        try:
            plan, increases, rejected = plan_adjustments(context, projected, candidates, margin,
                reserve=RECOVERY_HEADROOM_A, proposal=proposal, unavailable_ids=blocked)
        except ValueError:
            plan, increases, rejected = plan_adjustments(context, projected, candidates, margin,
                reserve=RECOVERY_HEADROOM_A, unavailable_ids=blocked)
        self._rejected_proposals(rejected)
        if urgent:
            targets = dict(plan.targets)
            actions = []
            by_id = {c.identifier: c for c in chargers}
            for sid, target in targets.items():
                actions.append((sid, "reduce", target))
            for sid in plan.stops:
                actions.append((sid, "stop", subs[sid].data[CONF_STOP]))
            # Residual is measured against the configured hard limit.
            remaining = {p: round(max(0, plan.remaining[p]), 6)
                         for p in PHASES}
            if actions:
                if not hot and projected_hot:
                    self._record("anticipated_overload", total=projected_totals,
                                 limits=limits, excess=projected_over)
                self._record("calculation_start", excess=projected_over, chargers=len(chargers),
                             strategy="custom" if proposal is not None else "balanced")
                for position, (sid, phase_names, before, after) in enumerate(plan.steps, 1):
                    self._record("calculation_step", step=position,
                                 charger=subs[sid].title, phases=phase_names.split(","),
                                 before_a=before, after_a=after)
                self._record("calculation_result",
                             targets={subs[sid].title: target for sid, target in targets.items()},
                             actions=[{"charger": subs[sid].title, "action": action,
                                       "before_a": by_id[sid].setpoint, "target": target,
                                       "delta_a": (target - by_id[sid].setpoint if action == "reduce" else None)}
                                      for sid, action, target in actions],
                             remaining=remaining)
                changed = False
                for sid, action, target in actions:
                    if by_id[sid].setpoint is not None:
                        changed |= await self._remember(subs[sid], float(by_id[sid].setpoint), persist=False)
                if changed:
                    await self._persist()
                for sid, action, target in actions:
                    if sid in tighten:
                        old = self.pending.pop(sid)
                        self._record("command_superseded", charger=subs[sid].title,
                                     **self._command_details(old),
                                     replacement_action=action, replacement_target=target)
                    await self._issue(subs[sid], action, target, now)
            if any(v > EPS for v in remaining.values()):
                # Residual is only possible if all currently available capacity
                # is exhausted, a command is pending, or non-EV load alone is too high.
                reason = "pending_commands" if self.pending else "insufficient_capacity"
                if self._residual != reason or now - self._last_residual_report >= OVERLOAD_REMINDER_SECONDS:
                    self._record("residual_overload", remaining=remaining, reason=reason)
                    self._last_residual_report = now
                self._residual = reason
            else:
                self._residual = None
        else:
            self._residual = None
            self._failed_recovery = None if increases else signature

        # No automatic increase can overlap a phase affected by this plan; candidates
        # were chosen using pre-command headroom. New overload preempts them.
        if self._dirty or self._stopping:
            return
        by_id = {c.identifier: c for c in candidates}
        for sid, target in increases.items():
            candidate = by_id[sid]
            sub = subs[sid]
            if candidate.restart:
                action, target = ("prepare_restart", target) if abs(candidate.setpoint - target) > EPS else ("start", sub.data[CONF_START])
            else:
                action = "restore"
            await self._issue(sub, action, target, now)

    def _recovery_candidates(self, projected, subs, limits, projected_totals, stable, now):
        ready = [c for c in projected if c.identifier not in self.pending
                 and now >= self.ready_at.get(c.identifier, 0)
                 and now >= self.failed_stop_until.get(c.identifier, 0)]
        # Never reserve consignes for inactive/finished stations. The known
        # simulator physical forecast already accounts for active ramp/taper;
        # for physical installations reserve active unmeasured authorizations.
        margin = {p: limits[p] - projected_totals[p] if p in stable else 0.0 for p in PHASES}
        for c in projected:
            if not c.active or c.setpoint is None:
                continue
            if self._sim_attributes(subs[c.identifier]).get("simulator_active_phases"):
                continue
            for p in c.phases():
                margin[p] -= max(0, c.setpoint - (c.currents[p] or 0))

        # Build a recovery round: restart before restoration, then lowest
        # authorized currents first (mono-phase when tied). Independent phases may progress in
        # parallel, but no phase receives more than one upward command per
        # 10-second round. Large holes left by completed cars are filled to
        # 80% of the phase limit; fine adjustment is at most +4 A per round.
        candidates = []
        for c in ready:
            sid = c.identifier
            sub = subs[sid]
            snap = self.runtime.snapshots.get(sid)
            if not snap or c.setpoint is None or any(v is None for v in c.currents.values()):
                continue
            attrs = self._sim_attributes(sub)
            if attrs.get("simulator_session_state") == "complete":
                continue
            if not c.active:
                if (not snap.get("stopped_by_module")
                        or snap.get("initial_command") != sub.data[CONF_START]
                        or any(v > EPS for v in c.currents.values())):
                    continue
                used = self._recovery_phases(c, sub, snap)
                if not used or not set(used) <= stable or not all(margin[p] + 1e-6 >= c.minimum + RECOVERY_HEADROOM_A for p in used):
                    continue
                candidates.append(RecoveryCandidate(sid, tuple(used), c.setpoint, int(c.minimum),
                                                    c.minimum, int(c.minimum), True))
                continue

            if c.original is None or c.setpoint + EPS >= min(c.original, c.maximum):
                continue
            used = self._recovery_phases(c, sub)
            if not used or not set(used) <= stable or not any(c.currents[p] > EPS for p in used):
                continue
            # Do not reserve a nonexistent extra draw above a known VE demand.
            # Below demand, the setpoint delta is a conservative upper bound
            # even during taper. Every commanded increment is an integer ampere.
            demand = attrs.get("simulator_vehicle_demand_a")
            if not isinstance(demand, (int, float)) or not isfinite(demand):
                demand = c.maximum
            # Fill large holes immediately up to 80% of each phase limit,
            # then use at most +4 A per 10 s recovery round. The margins
            # already include committed ramp-up on other stations.
            fast = min(margin[p] - (1 - RECOVERY_FAST_FRACTION) * limits[p] for p in used)
            increment = max(RECOVERY_MAX_STEP_A, floor(fast + 1e-6))
            ceiling = min(floor(c.original), floor(c.maximum), floor(c.setpoint) + increment)
            headroom = min(margin[p] - RECOVERY_HEADROOM_A for p in used)
            if headroom < 1:
                continue
            physical_limit = min(c.setpoint, demand) + max(0.0, headroom)
            target = ceiling if physical_limit + 1e-6 >= demand else min(ceiling, floor(physical_limit + 1e-6))
            if target - c.setpoint <= EPS:
                continue
            gain = max(0.0, min(target, demand) - min(c.setpoint, demand))
            if not all(margin[p] >= max(1, gain) + RECOVERY_HEADROOM_A for p in used):
                continue
            candidates.append(RecoveryCandidate(sid, tuple(used), c.setpoint, int(target),
                                                demand, int(c.minimum)))

        return margin, candidates

    async def async_evaluate(self):
        """Catch errors, notify the user, and re-run for coalesced events."""
        if self.lock.locked():
            self._dirty = True
            return
        async with self.lock:
            while self._dirty and not self._stopping:
                # A HA sensor update wave publishes L1/L2/L3 and individual
                # charger currents separately; coalesce the short burst.
                await asyncio.sleep(0.05)
                self._dirty = False
                try:
                    await self._run_once()
                    self._last_error = None
                except Exception as exc:
                    problem = f"{type(exc).__name__}: {exc}"
                    _LOGGER.exception("EV Load Manager regulation failed")
                    if self._last_error != problem:
                        self._last_error = problem
                        try:
                            await self._notify_error(problem)
                        except Exception:
                            _LOGGER.exception("Could not create persistent notification")
                    break
