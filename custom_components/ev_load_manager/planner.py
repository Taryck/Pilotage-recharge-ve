"""Pure, testable load-balancing decisions. All values are amperes.

The planner computes a complete set of targets using virtual 1 A steps,
then the controller sends one command per changed charger in parallel.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor
from typing import Mapping

PHASES = ("l1", "l2", "l3")

EPS = 0.00001


@dataclass(frozen=True)
class Charger:
    """A charger with verified readings and a known setpoint."""

    identifier: str
    currents: Mapping[str, float | None]
    setpoint: float | None
    minimum: float
    maximum: float
    original: float | None = None
    active: bool = True
    step: float = 1.0

    def phases(self) -> tuple[str, ...]:
        """Phases where this charger demonstrably draws current."""
        return tuple(p for p in PHASES if self.currents.get(p) is not None
                     and self.currents[p] > EPS)

    def largest_draw(self, phases: set[str]) -> float:
        return max((self.currents[p] or 0 for p in self.phases() if p in phases),
                   default=0.0)


@dataclass(frozen=True)
class Decision:
    action: str  # reduce, restore, stop, or idle
    charger_id: str | None = None
    target: float | None = None
    reason: str = ""


def excesses(totals: Mapping[str, float | None],
             limits: Mapping[str, float]) -> dict[str, float | None]:
    """Per-phase excess; None means that phase cannot be assessed."""
    return {
        phase: (None if totals.get(phase) is None or limits.get(phase) is None else
                max(0.0, float(totals[phase]) - float(limits[phase])))
        for phase in PHASES
    }


def decide(totals: Mapping[str, float | None],
           limits: Mapping[str, float],
           chargers: list[Charger],
           *, recovery_margin: float = 2.0) -> Decision:
    """Select next one-ampere action.

    A reduction is selected by largest measured draw on an overloaded phase.
    After every acknowledged step the caller must rerun this algorithm.
    Restoration begins only if each supply phase has >=2 A headroom;
    it prefers smallest current draw, then greatest amount reduced.
    """
    over = excesses(totals, limits)
    if any(value is None for value in over.values()):
        return Decision("idle", reason="Installation current unavailable")
    hot = {phase for phase, value in over.items() if value > EPS}
    if hot:
        # An unmeasurable charger is not assumed to draw zero. Shut it down
        # before attempting to balance an overloaded installation.
        unmeasurable = sorted(
            (c for c in chargers if c.active and
             (c.setpoint is None or any(v is None for v in c.currents.values()))),
            key=lambda c: c.identifier,
        )
        if unmeasurable:
            return Decision("stop", unmeasurable[0].identifier,
                            reason="Charger measurement or setpoint unavailable")
        possible = [c for c in chargers if c.active and c.setpoint is not None
                    and c.setpoint - c.minimum >= 1 - EPS
                    and c.largest_draw(hot) > EPS]
        possible.sort(key=lambda c: (-len(c.phases()), -c.largest_draw(hot), c.identifier))
        if possible:
            c = possible[0]
            return Decision("reduce", c.identifier,
                            round(c.setpoint - 1, 3),
                            "Exceeded " + ", ".join(sorted(hot)))
        # Current below minimum cannot be used as a control setting.
        # Stop a still-drawing charger only after all reducible candidates
        # on the overloaded phase have reached their minimum.
        stoppable = [c for c in chargers if c.active and c.largest_draw(hot) > EPS]
        stoppable.sort(key=lambda c: (-len(c.phases()), -c.largest_draw(hot), c.identifier))
        if stoppable:
            return Decision("stop", stoppable[0].identifier,
                            reason="Exceeded threshold at charger minimum")
        return Decision("idle", reason="No charger drawing on exceeded phases")

    # Recovery must not compete with load shedding on another phase.
    # Spare current matters on the phases actually used by each charger.
    # Another phase may have less than 2 A free without blocking recovery.
    eligible = [c for c in chargers if c.active and c.original is not None
                and c.setpoint is not None
                and c.setpoint + EPS < min(c.original, c.maximum)
                and all(v is not None for v in c.currents.values())]
    eligible = [c for c in eligible if c.phases() and all(
        float(limits[p]) - float(totals[p]) >= recovery_margin - EPS
        for p in c.phases())]
    eligible.sort(key=lambda c: (
        len(c.phases()), sum(c.currents[p] or 0 for p in PHASES),
        -(c.original - c.setpoint), c.identifier,
    ))
    if eligible:
        c = eligible[0]
        return Decision("restore", c.identifier,
                        min(c.maximum, c.original, round(c.setpoint + 1, 3)),
                        "Recovery headroom")
    return Decision("idle", reason="No adjustment needed")


@dataclass(frozen=True)
class ReductionPlan:
    """Full target set after simulating all 1 A steps with re-ranking."""

    targets: Mapping[str, float]
    steps: tuple[tuple[str, str, float, float], ...]
    remaining: Mapping[str, float]
    stops: tuple[str, ...] = ()


def plan_reductions(
    totals: Mapping[str, float | None],
    limits: Mapping[str, float],
    chargers: list[Charger],
    *,
    reserved: Mapping[str, float] | None = None,
    unavailable_ids: frozenset[str] = frozenset(),
    allow_stops: bool = False,
    stop_reserve: Mapping[str, float] | None = None,
) -> ReductionPlan:
    """Compute the *whole* shedding plan before sending any HA service call.

    Prefer multiphase chargers (three before one) that can relieve a hot
    phase. Within that group rank by highest PROJECTED current, then prefer
    the charger closest to the ORIGINAL setpoint. Use its current setpoint
    as original when no snapshot exists. Lower one virtual amp, recompute the
    entire ranking and repeat, then return aggregate final setpoints.

    Only current actually capped by the new authorization is counted as a gain.
    The caller may supply conservative forecast currents during a ramp.
    A caller can pass reductions already dispatched but not yet reflected in
    meter readings in reserved to avoid sending unnecessary extra reductions.
    """
    over = excesses(totals, limits)
    if any(v is None for v in over.values()):
        return ReductionPlan({}, (), {p: 0.0 for p in PHASES})
    remaining = {p: float(over[p]) for p in PHASES}
    projected = {}
    draws = {}
    reserved = reserved or {}
    for c in chargers:
        if c.setpoint is None or not c.active or any(v is None for v in c.currents.values()):
            continue
        already = max(0.0, float(reserved.get(c.identifier, 0.0)))
        projected[c.identifier] = float(c.setpoint) - already
        draws[c.identifier] = {p: max(0.0, float(c.currents[p])) for p in PHASES}
        if already:
            for p in c.phases():
                before = draws[c.identifier][p]
                after = min(before, projected[c.identifier])
                remaining[p] = max(0.0, remaining[p] - (before - after))
                draws[c.identifier][p] = after

    targets: dict[str, float] = {}
    steps: list[tuple[str, str, float, float]] = []
    stops = []
    while any(v > EPS for v in remaining.values()):
        hot = {p for p, v in remaining.items() if v > EPS}
        eligible = []
        for c in chargers:
            if c.identifier in unavailable_ids or c.identifier not in projected:
                continue
            here = projected[c.identifier]
            if here <= c.minimum + EPS:
                continue
            # A lower authorization does not free current that is not drawn.
            # Skip chargers whose minimum cannot free any on the hot phases.
            draw = max((draws[c.identifier][p] for p in hot), default=0.0)
            if draw <= c.minimum + EPS:
                continue
            distance = max(0.0, (c.original if c.original is not None else c.setpoint) - here)
            eligible.append((-len(c.phases()), -draw, distance, c.identifier, c))
        if not eligible:
            break
        eligible.sort(key=lambda item: item[:4])
        selected = eligible[0][4]
        sid = selected.identifier
        before = projected[sid]
        # Skip useless steps above the actual (or forecast) draw; the next
        # whole-amp target must actually cap at least one hot phase.
        highest = max(draws[sid][p] for p in hot)
        after = round(max(selected.minimum, min(before - 1, highest - 1)), 3)
        # Keep whole-amp service targets whenever the source uses whole amps.
        if selected.step < 1:
            # Fine-grained simulator/number controls can trim the final
            # fraction instead of discarding a whole amp.
            step = selected.step
            need = max(remaining[p] for p in hot if draws[sid][p] > selected.minimum + EPS)
            wanted = min(before - step, highest - max(step, min(1.0, need)))
            after = round(max(selected.minimum, selected.minimum +
                              floor((wanted - selected.minimum) / step + EPS) * step), 3)
        elif float(before).is_integer() and float(selected.minimum).is_integer():
            # The next integer below a fractional measurement is sufficient.
            # Flooring (highest - 1) unnecessarily discarded almost 1 A.
            after = max(selected.minimum, min(before - 1, float(ceil(highest) - 1)))
        projected[sid] = after
        targets[sid] = after
        for p in PHASES:
            draw = draws[sid][p]
            new_draw = min(draw, after)
            remaining[p] = max(0.0, remaining[p] - (draw - new_draw))
            draws[sid][p] = new_draw
        steps.append((sid, ",".join(sorted(hot)), before, after))

    # Include necessary stops in the SAME plan, rather than reporting a
    # residual and waiting for every reduction to time out. Do not stop a
    # charger already awaiting a command (its effect was projected by caller).
    if allow_stops:
        # Optional reserve is a soft operating target, not a reason to stop
        # an EV when its minimum still fits below the actual hard limit.
        stop_reserve = stop_reserve or {}
        while any(v > stop_reserve.get(p, 0) + EPS for p,v in remaining.items()):
            hot = {p for p, v in remaining.items() if v > stop_reserve.get(p, 0) + EPS}
            candidates = [
                (len(c.phases()), max(draws[c.identifier][p] for p in hot), c.identifier)
                for c in chargers if c.identifier in draws
                and c.identifier not in unavailable_ids and c.identifier not in stops
                and max(draws[c.identifier][p] for p in hot) > EPS
            ]
            if not candidates:
                break
            _, draw, sid = sorted(candidates, key=lambda x: (-x[0], -x[1], x[2]))[0]
            if draw <= EPS:
                break
            stops.append(sid)
            targets.pop(sid, None)
            for p in PHASES:
                remaining[p] = max(0.0, remaining[p] - draws[sid][p])
    return ReductionPlan(targets, tuple(steps), remaining, tuple(stops))
