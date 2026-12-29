"""Pure, testable load-balancing decisions. All values are amperes.

The planner computes a complete set of targets using virtual 1 A steps,
then the controller sends one command per changed charger in parallel.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor, isfinite
from typing import Mapping

PHASES = ("l1", "l2", "l3")

EPS = 0.000000001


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
    target: int | None = None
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
             (c.setpoint is None or any(c.currents.get(p) is None for p in PHASES))),
            key=lambda c: c.identifier,
        )
        if unmeasurable:
            return Decision("stop", unmeasurable[0].identifier,
                            reason="Charger measurement or setpoint unavailable")
        possible = [c for c in chargers if c.active and c.setpoint is not None
                    and c.setpoint - c.minimum >= 1 - EPS
                    and c.largest_draw(hot) > EPS]
        possible.sort(key=lambda c: (-c.largest_draw(hot), -len(hot.intersection(c.phases())), len(c.phases()), c.identifier))
        if possible:
            c = possible[0]
            return Decision("reduce", c.identifier,
                            max(ceil(c.minimum), ceil(c.setpoint) - 1),
                            "Exceeded " + ", ".join(sorted(hot)))
        # Current below minimum cannot be used as a control setting.
        # Stop a still-drawing charger only after all reducible candidates
        # on the overloaded phase have reached their minimum.
        stoppable = [c for c in chargers if c.active and c.largest_draw(hot) > EPS]
        stoppable.sort(key=lambda c: (-len(hot.intersection(c.phases())), -c.largest_draw(hot), c.identifier))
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
                and all(c.currents.get(p) is not None for p in PHASES)]
    eligible = [c for c in eligible if c.phases() and all(
        float(limits[p]) - float(totals[p]) >= recovery_margin - EPS
        for p in c.phases())]
    eligible.sort(key=lambda c: (
        c.setpoint, -len(c.phases()),
        -(c.original - c.setpoint), c.identifier,
    ))
    if eligible:
        c = eligible[0]
        return Decision("restore", c.identifier,
                        min(floor(c.maximum), floor(c.original), floor(c.setpoint) + 1),
                        "Recovery headroom")
    return Decision("idle", reason="No adjustment needed")


@dataclass(frozen=True)
class ReductionPlan:
    """Full target set after simulating all 1 A steps with re-ranking."""

    targets: Mapping[str, int]
    steps: tuple[tuple[str, str, float, int], ...]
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
    proposal: Mapping[str, int] | None = None,
) -> ReductionPlan:
    """Compute the *whole* shedding plan before sending any HA service call.

    Equalize by reducing the largest projected draw first, one whole amp at
    a time. At equality prefer the charger that relieves most overloaded
    phases; if equally effective prefer the mono charger, to preserve spare
    capacity on the other phases. Original authorization breaks further ties.
    An optional validated proposal is applied first; the standard planner
    completes any residual overload before commands are sent.

    Only current actually capped by the new authorization is counted as a gain.
    The caller may supply conservative forecast currents during a ramp.
    A caller can pass reductions already dispatched but not yet reflected in
    meter readings in reserved to avoid sending unnecessary extra reductions.
    """
    if proposal is not None and reserved:
        raise ValueError("Supply projected currents or reserved reductions, not both a proposal and reserved")
    over = excesses(totals, limits)
    if any(v is None for v in over.values()):
        return ReductionPlan({}, (), {p: 0.0 for p in PHASES})
    remaining = {p: float(over[p]) for p in PHASES}
    projected = {}
    draws = {}
    reserved = reserved or {}
    for c in chargers:
        if c.setpoint is None or not c.active or any(c.currents.get(p) is None for p in PHASES):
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

    targets: dict[str, int] = {}
    steps: list[tuple[str, str, float, int]] = []
    stops = sorted(c.identifier for c in chargers if allow_stops and c.active
                   and c.identifier not in unavailable_ids
                   and (c.setpoint is None or any(c.currents.get(p) is None for p in PHASES))) if any(v > EPS for v in remaining.values()) else []
    def apply(sid, target, hot):
        before = projected[sid]
        projected[sid] = target
        targets[sid] = target
        for p in PHASES:
            draw = draws[sid][p]
            new_draw = min(draw, target)
            remaining[p] = max(0.0, remaining[p] - (draw - new_draw))
            draws[sid][p] = new_draw
        steps.append((sid, ",".join(sorted(hot)), before, target))

    # A user policy can propose lower authorizations but never bypass minimum,
    # availability, overload correction, or the controller's command layer.
    # Validate the WHOLE returned mapping before applying any proposal.
    if proposal is not None:
        if not isinstance(proposal, Mapping) or len(proposal) > len(chargers):
            raise ValueError("Policy must return a mapping of charger IDs to integer amperes")
        by_id = {c.identifier: c for c in chargers}
        hot = {p for p, v in remaining.items() if v > EPS}
        for sid, target in proposal.items():
            c = by_id.get(sid)
            if (c is None or sid in unavailable_ids or sid not in projected
                    or type(target) is not int
                    or not ceil(c.minimum) <= target <= floor(c.maximum)
                    or target >= projected[sid]
                    or not any(draws[sid][p] > target + EPS for p in hot)):
                raise ValueError("Policy contains an ineligible charger or invalid reduction")
        for sid, target in proposal.items():
            apply(sid, target, hot)

    while any(v > EPS for v in remaining.values()):
        hot = {p for p, v in remaining.items() if v > EPS}
        eligible = []
        for c in chargers:
            if c.identifier in unavailable_ids or c.identifier not in projected:
                continue
            here = projected[c.identifier]
            if here <= ceil(c.minimum) + EPS:
                continue
            # A lower authorization does not free current that is not drawn.
            # Skip chargers whose minimum cannot free any on the hot phases.
            draw = max((draws[c.identifier][p] for p in hot), default=0.0)
            if draw <= ceil(c.minimum) + EPS:
                continue
            distance = max(0.0, (c.original if c.original is not None else c.setpoint) - here)
            coverage = sum(draws[c.identifier][p] > ceil(c.minimum) + EPS for p in hot)
            eligible.append((-draw, -coverage, len(c.phases()), distance, c.identifier, c))
        if not eligible:
            break
        eligible.sort(key=lambda item: item[:5])
        selected = eligible[0][5]
        sid = selected.identifier
        before = projected[sid]
        # Skip useless steps above the actual (or forecast) draw; the next
        # whole-amp target must actually cap at least one hot phase.
        highest = max(draws[sid][p] for p in hot)
        # Every authorization is an integer; use the highest integer
        # strictly below the measured draw and the previous authorization.
        after = max(ceil(selected.minimum), min(ceil(before) - 1, ceil(highest) - 1))
        apply(sid, after, hot)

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
                (sum(draws[c.identifier][p] > EPS for p in hot), max(draws[c.identifier][p] for p in hot), c.identifier)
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


@dataclass(frozen=True)
class RecoveryCandidate:
    identifier: str
    phases: tuple[str, ...]
    setpoint: float
    ceiling: int
    demand: float
    minimum: int
    restart: bool = False

    def gain(self, target: int) -> float:
        return self.minimum if self.restart else max(0.0, min(target, self.demand) - min(self.setpoint, self.demand))


def regulation_context(*, projected_totals, limits, projected, unavailable_ids, names,
                       candidates=(), topology=None):
    """The strategy sees ONE set of effective currents, never raw telemetry.
    
    Currents are real numbers; limits and available/reduction steps are whole A.
    Connected phases are preserved for zero-current/restart cases.
    """
    recovery = {c.identifier: c for c in candidates}
    topology = topology or {}
    hot = {p for p in PHASES if projected_totals[p] > floor(limits[p])}
    return {"api_version": 1, "phases": {
        p: {"currents_a": float(projected_totals[p]), "limit_a": floor(limits[p]),
            "reduce_a": ceil(max(0., projected_totals[p]-floor(limits[p]))),
            "available_a": floor(max(0., floor(limits[p])-projected_totals[p]))}
        for p in PHASES},
        "chargers": [
            {"id": c.identifier, "name": names[c.identifier],
             "currents_a": {p: float(c.currents[p]) if c.currents.get(p) is not None else None for p in PHASES},
             "phases": list(recovery[c.identifier].phases if c.identifier in recovery else
                            topology.get(c.identifier) or c.phases()),
             "setpoint_a": floor(c.setpoint) if c.setpoint is not None else None,
             "memorized_a": floor(c.original) if c.original is not None else None,
             "min_a": ceil(c.minimum), "max_a": floor(c.maximum), "active": c.active,
             "editable": (c.identifier in recovery or
                          (c.active and c.setpoint is not None
                           and c.identifier not in unavailable_ids
                           and all(c.currents.get(p) is not None for p in PHASES)
                           and c.setpoint > ceil(c.minimum)
                           and any(c.currents[p] > ceil(c.minimum) for p in hot)))}
            for c in projected]}


def normalize_target(target):
    """Integer amperes, rounded DOWN; never parse strings, bool or NaN."""
    if type(target) is int:
        return target
    if type(target) is float and isfinite(target):
        return floor(target)
    return None


def split_proposal(context, proposal, candidates=()):
    """Filter bad values individually; classify by current/nominal, not mode."""
    if proposal is None:
        return {}, {}, {}
    if not isinstance(proposal, Mapping):
        raise ValueError("Strategy must return a JSON object")
    by_id = {c["id"]: c for c in context["chargers"]}
    lower, upper, rejected = {}, {}, {}
    recovery = {c.identifier: c for c in candidates}
    hot = [p for p, d in context["phases"].items() if d["reduce_a"] > EPS]
    for sid, value in proposal.items():
        c = by_id.get(sid)
        target = normalize_target(value)
        if (c is None or not c["editable"] or target is None
                or not c["min_a"] <= target <= c["max_a"]
                or c["setpoint_a"] is None):
            rejected[sid] = "invalid_target"
        elif not c["active"]:
            if (sid in recovery and recovery[sid].restart and c["memorized_a"] is not None
                    and target <= c["memorized_a"]):
                upper[sid] = target
            else:
                rejected[sid] = "invalid_restart"
        elif target < c["setpoint_a"]:
            if any(c["currents_a"][p] is not None and c["currents_a"][p] > target + EPS for p in hot):
                lower[sid] = target
            else:
                rejected[sid] = "no_reduction_on_overloaded_phase"
        elif target > c["setpoint_a"]:
            if sid in recovery and c["memorized_a"] is not None and target <= c["memorized_a"]:
                upper[sid] = target
            else:
                rejected[sid] = "above_nominal"
        # Equal targets are harmless no-ops.
    return lower, upper, rejected


def plan_recovery(candidates, margin, *, reserve, proposal=None):
    """Prioritize valid user targets, then complete safe independent phases.

    This is side-effect-free. One upward action per phase and round. The
    candidate ceilings already enforce the 80% / +4 A pacing and nominal.
    A prepared restart reserves its physical minimum, not a stale setpoint.
    """
    available = dict(margin)
    claimed = set()
    by_id = {c.identifier: c for c in candidates}
    targets, rejected = {}, {}

    def apply(c, target):
        if (type(target) is not int or not c.minimum <= target <= c.ceiling
                or (target != c.minimum if c.restart else target <= c.setpoint)):
            return "invalid_target"
        gain = c.gain(target)
        if claimed.intersection(c.phases) or not all(available[p] + EPS >= gain + reserve for p in c.phases):
            return "phase_budget_or_pacing"
        targets[c.identifier] = target
        claimed.update(c.phases)
        for p in c.phases:
            available[p] -= gain
        return None

    if proposal is not None:
        if not isinstance(proposal, Mapping):
            raise ValueError("Strategy must return a JSON object")
        for sid, target in proposal.items():
            c = by_id.get(sid)
            error = "ineligible_charger" if c is None else apply(c, c.minimum if c.restart else min(c.ceiling, target))
            if error:
                rejected[sid] = error
    for c in sorted(candidates, key=lambda c: (not c.restart, c.minimum if c.restart else c.setpoint,
                                               -len(c.phases) if c.restart else len(c.phases), c.identifier)):
        if c.identifier not in targets:
            apply(c, c.ceiling)
    return targets, rejected


def plan_adjustments(context, projected_chargers, candidates, margin, *, reserve,
                     proposal=None, unavailable_ids=frozenset(), stop_reserve=None):
    """One final plan for both directions. Never spend an unconfirmed decrease.
    Upward actions on independent stable phases may coexist with reductions.
    """
    lower, upper, rejected = split_proposal(context, proposal, candidates)
    totals = {p: context["phases"][p]["currents_a"] for p in PHASES}
    targets = {p: context["phases"][p]["limit_a"] for p in PHASES}
    if stop_reserve is None:
        stop_reserve = dict.fromkeys(PHASES, 0.)
    reduction = plan_reductions(totals, targets, projected_chargers,
                                proposal=lower, unavailable_ids=unavailable_ids,
                                allow_stops=True, stop_reserve=stop_reserve)
    # A phase on which a reduction/stop is planned is not eligible for an
    # increase in the same round. An unknown stop occupies all phases.
    by_id = {c.identifier: c for c in projected_chargers}
    affected = {p for p in PHASES if totals[p] > context["phases"][p]["limit_a"] + EPS}
    for sid in set(reduction.targets) | set(reduction.stops):
        c = by_id[sid]
        affected.update(PHASES if any(c.currents.get(p) is None for p in PHASES) else c.phases())
    eligible = [c for c in candidates if not affected.intersection(c.phases)
                and c.identifier not in reduction.targets and c.identifier not in reduction.stops]
    increases, extra = plan_recovery(eligible, margin, reserve=reserve, proposal=upper)
    rejected.update(extra)
    return reduction, increases, rejected
