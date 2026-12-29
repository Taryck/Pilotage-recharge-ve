"""Per-installation strategy catalogue and offline empirical tests."""
from pathlib import Path
from random import Random
from math import floor, ceil
import re

from .reduction_policy import ReductionPolicy, MAX_TEMPLATE_BYTES
from .planner import (PHASES, Charger, RecoveryCandidate, regulation_context,
                      split_proposal, plan_adjustments, plan_reductions)

CATALOG = 'strategies_v2'
SELECTED = 'active_strategy_v2'
EXAMPLES = {'optimisation_maximale': 'Optimisation maximale',
            'gros_consommateurs': 'Gros consommateurs'}
EXAMPLE_DIR = Path(__file__).parent / 'examples'


def example_source(key):
    if key not in EXAMPLES:
        raise ValueError("Unknown example")
    return (EXAMPLE_DIR / (key + ".jinja")).read_text(encoding="utf-8")


def metadata(source):
    """Portable title and documentation, included in the exported Jinja."""
    match = re.match(r"\s*\{#\s*title:\s*([^\n]+)\n\s*description:\s*(.*?)#\}", source, re.S)
    if not match or not match[1].strip() or not match[2].strip():
        raise ValueError("A title and description are required in the Jinja header")
    title, description = match[1].strip(), match[2].strip()
    if len(title) > 120 or len(description) > 12000:
        raise ValueError("Strategy title or description too long")
    return {"title": title, "description": description}


def catalogue(options):
    return dict(options.get(CATALOG, {}))


def source_for(options, name):
    return example_source(name) if name in EXAMPLES else catalogue(options)[name]


def list_catalogue(options):
    items = {**{key: example_source(key) for key in EXAMPLES}, **catalogue(options)}
    return {key: {**metadata(source), "builtin": key in EXAMPLES} for key, source in items.items()}


def compile_source(source):
    if not isinstance(source, str) or not source.strip() or len(source.encode("utf-8")) > MAX_TEMPLATE_BYTES:
        raise ValueError("Strategy must be UTF-8 and at most 16 KiB")
    metadata(source)
    return ReductionPolicy(source)


def next_options(options, action, name=None, source=None):
    """Configuration-entry options are backed up by Home Assistant."""
    out = dict(options)
    items = catalogue(out)
    if action == "select" and name == "":
        out[SELECTED] = ""
        return out
    if not isinstance(name, str) or not re.fullmatch(r"[\w .-]{1,80}", name) or not name.strip():
        raise ValueError("Invalid strategy name")
    if action in ("upload", "edit"):
        if name in EXAMPLES:
            raise ValueError("Built-in examples cannot be overwritten")
        if action == "upload" and name in items:
            raise ValueError("Strategy name already exists; choose edit or another name")
        if action == "edit" and name not in items:
            raise ValueError("Unknown strategy")
        compile_source(source)  # includes static security checks, even dead branches
        items[name] = source
    elif action == "delete":
        if name in EXAMPLES:
            raise ValueError("Built-in examples cannot be deleted")
        if name not in items:
            raise ValueError("Unknown strategy")
        del items[name]
        if out.get(SELECTED) == name:
            out[SELECTED] = ""
    elif action == "select":
        compile_source(source_for(out, name))
        out[SELECTED] = name
    else:
        raise ValueError("Invalid action")
    out[CATALOG] = items
    return out


def selected_policy(options):
    name = options.get(SELECTED)
    return compile_source(source_for(options, name)) if name else None


def scenarios(rows, limits, seed, count=12, reserve=.7):
    """Virtual cases based on configured phases and hardware min/max.

    No runtime, services, callbacks or persistence. At least six decreases
    and six increases; choose a reproducible seed. Impossible cases reported.
    """
    rng = Random(seed)
    if count < 10 or count > 40 or not rows or any(limits.get(p) is None for p in PHASES):
        raise ValueError('Need configured chargers, known limits and 10–40 cases')
    usable = [r for r in rows if r['phases'] and r['max_a'] > r['min_a'] >= 0]
    if not usable:
        raise ValueError('No adjustable charger with configured phases')
    for index in range(count):
        mode = ('reduce', 'restore', 'mixed')[index % 3]
        anchor = rng.choice(usable)
        chargers, topology, nominal = [], {}, {}
        for row in rows:
            sid, used = row['id'], tuple(row['phases'])
            topology[sid] = used
            lo, hi = ceil(row['min_a']), floor(row['max_a'])
            active = bool(used) and hi >= lo and (row is anchor or rng.random() > .2)
            maximum = rng.randint(lo, hi) if hi >= lo else lo
            if row is anchor:
                maximum = hi
            current = maximum if mode == 'reduce' else rng.randint(lo, maximum)
            if mode in ('restore','mixed') and row is anchor:
                current = lo
            nominal[sid] = maximum
            chargers.append(Charger(sid, {p: float(current if active and p in used else 0) for p in PHASES},
                                    current, lo, hi, maximum if mode in ('restore','mixed') and active else None, active))
        sums = {p: sum(c.currents[p] for c in chargers) for p in PHASES}
        if mode == 'restore':
            # Keep some capacity where the configured topology permits it.
            # Deactivate other synthetic vehicles if they would make recovery impossible.
            first = anchor['id']
            retained = []
            ordered = sorted(chargers, key=lambda c: c.identifier != first)
            for c in ordered:
                if c.identifier == first or (c.active and all(sum(k.currents[p] for k in retained) + c.currents[p] <= limits[p] - reserve - 2 for p in PHASES)):
                    retained.append(c)
                else:
                    retained.append(Charger(c.identifier, dict.fromkeys(PHASES, 0.), c.setpoint, c.minimum, c.maximum, None, False))
            chargers = retained
            sums = {p: sum(c.currents[p] for c in chargers) for p in PHASES}
        background = {p: rng.uniform(0, max(0, limits[p] * (.85 if mode == 'reduce' else .2))) for p in PHASES}
        if mode in ('reduce','mixed'):
            p = rng.choice(anchor['phases'])
            # Guarantee a genuine overload, with controllable load where possible.
            background[p] = max(background[p], limits[p] - sums[p] + rng.uniform(.2, max(.3, min(5., sums[p]))))
        totals = {p: sums[p] + background[p] for p in PHASES}
        if mode == 'restore':
            background = {p: min(background[p], max(0., limits[p] - sums[p] - reserve - 1)) for p in PHASES}
            totals = {p: sums[p] + background[p] for p in PHASES}
        targets = {p: max(0, limits[p] - reserve) if totals[p] > limits[p] else limits[p] for p in PHASES}
        margin = {p: limits[p] - totals[p] for p in PHASES}
        candidates = []
        if mode in ('restore','mixed'):
            for c in chargers:
                used = topology[c.identifier]
                if not c.active or not used or c.original is None or c.original <= c.setpoint or any(margin[p] < reserve+1 for p in used):
                    continue
                fast = min(margin[p] - .2 * limits[p] for p in used)
                ceiling = min(c.original, c.maximum, c.setpoint + max(4, floor(fast)),
                              floor(c.setpoint + min(margin[p] - reserve for p in used)))
                if ceiling > c.setpoint:
                    candidates.append(RecoveryCandidate(c.identifier, used, c.setpoint, int(ceiling), nominal[c.identifier], int(c.minimum)))
        ctx = regulation_context(totals=totals, projected_totals=totals, limits=limits,
                    planning_limits=targets, chargers=chargers, projected=chargers, unavailable_ids=set(),
                    names={r['id']: r['name'] for r in rows}, candidates=candidates)
        yield ctx, chargers, candidates, margin, mode


def evaluate_case(case, proposed, reserve=.7):
    ctx, chargers, candidates, margin, scenario = case
    limits = {p: ctx['phases'][p]['limit_a'] for p in PHASES}
    totals = {p: ctx['phases'][p]['projected_a'] for p in PHASES}
    lower, upper, _ = split_proposal(ctx, proposed)
    plan, increases, rejected = plan_adjustments(ctx, chargers, candidates, margin, reserve=reserve, proposal=proposed)
    reference, reference_up, _ = plan_adjustments(ctx, chargers, candidates, margin, reserve=reserve)
    by_id = {c.identifier:c for c in candidates}
    after = {p: totals[p] - sum(c.currents[p] - min(c.currents[p], plan.targets.get(c.identifier, c.currents[p])) if c.identifier not in plan.stops else c.currents[p] for c in chargers) for p in PHASES}
    for sid, target in increases.items():
        for p in by_id[sid].phases:
            after[p] += by_id[sid].gain(target)
    residual = {p: max(0, after[p]-limits[p]) for p in PHASES}
    feasible = (not any(reference.remaining[p] > limits[p]-ctx['phases'][p]['target_a']+1e-5 for p in PHASES)
                and (scenario != 'restore' or bool(reference_up)))
    standalone = {p: max(0., totals[p] - sum(max(0, c.currents[p]-lower[c.identifier]) for c in chargers if c.identifier in lower) - limits[p]) for p in PHASES}
    return {'mode': scenario, 'input': ctx, 'proposed': proposed,
            'accepted': {sid: value for sid,value in {**lower,**upper}.items() if sid not in rejected},
            'rejected': rejected, 'final': {**plan.targets, **increases}, 'stops': list(plan.stops),
            'after_a': after, 'residual_a': residual, 'standalone_residual_a':standalone,
            'feasible': feasible, 'pass': bool(feasible and not rejected and not any(v > 1e-5 for v in residual.values())),
            'efficiency_before': 100*sum(totals.values())/sum(limits.values()),
            'efficiency_after':100*sum(after.values())/sum(limits.values())}
