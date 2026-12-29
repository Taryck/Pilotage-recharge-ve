"""Pure tests: plan all reductions iteratively BEFORE issuing service calls."""
import importlib.util
from pathlib import Path
import sys

PATH = Path(__file__).resolve().parents[1] / "custom_components/ev_load_manager/planner.py"
spec = importlib.util.spec_from_file_location("ev_planner_batch", PATH)
planner = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = planner
spec.loader.exec_module(planner)


def charger(name, measured, *, current=None, original=None, min_a=6, mode="l1"):
    amps = measured if current is None else current
    phases = {
        "l1": {"l1": measured, "l2": 0, "l3": 0},
        "l2": {"l1": 0, "l2": measured, "l3": 0},
        "tri": {"l1": measured, "l2": measured, "l3": measured},
    }[mode]
    return planner.Charger(name, phases, amps, min_a, 32,
                           original=original, active=True)


def limits(*, l1=100, l2=100, l3=100):
    return {"l1": l1, "l2": l2, "l3": l3}


def totals(*, l1=0, l2=0, l3=0):
    return {"l1": l1, "l2": l2, "l3": l3}


def test_four_amps_only_take_from_largest():
    stations = [charger("16", 16), charger("12", 12), charger("10", 10)]
    plan = planner.plan_reductions(totals(l1=28), limits(l1=24), stations)
    assert plan.targets == {"16": 12}
    assert [step[0] for step in plan.steps] == ["16"] * 4
    assert plan.remaining["l1"] == 0


def test_eight_amps_rerank_every_step_leave_ten_untouched():
    stations = [charger("16", 16), charger("12", 12), charger("10", 10)]
    plan = planner.plan_reductions(totals(l1=28), limits(l1=20), stations)
    assert plan.targets == {"16": 10, "12": 10}
    assert "10" not in plan.targets
    assert len(plan.steps) == 8
    assert plan.remaining["l1"] == 0


def test_equal_consumption_prefers_charger_closest_to_original():
    stations = [
        charger("already_cut", 12, current=12, original=32),
        charger("never_cut", 12, current=12, original=12),
    ]
    plan = planner.plan_reductions(totals(l1=24), limits(l1=23), stations)
    assert plan.targets == {"never_cut": 11}


def test_tie_8A_not_yet_reduced_before_32A_heavily_reduced():
    stations = [
        charger("once_32", 8, current=8, original=32),
        charger("original_8", 8, current=8, original=8, min_a=6),
    ]
    plan = planner.plan_reductions(totals(l1=16), limits(l1=15), stations)
    assert plan.targets == {"original_8": 7}


def test_two_phase_overload_is_compensated_by_triphase_charger():
    stations = [
        charger("three", 15, mode="tri"),
        charger("mono", 9, mode="l1"),
    ]
    plan = planner.plan_reductions(totals(l1=24, l2=15, l3=15),
                                   limits(l1=21, l2=14, l3=100), stations)
    assert plan.targets["three"] == 12
    assert plan.remaining["l1"] == 0
    assert plan.remaining["l2"] == 0


def test_minimum_limits_plan_and_leaves_excess():
    stations = [charger("a", 8, min_a=8), charger("b", 10, min_a=9)]
    plan = planner.plan_reductions(totals(l1=18), limits(l1=10), stations)
    assert plan.targets == {"b": 9}
    assert plan.remaining["l1"] == 7


def test_inflight_reduction_is_reserved_to_avoid_double_cut():
    stations = [charger("pending", 16), charger("ready", 14)]
    plan = planner.plan_reductions(
        totals(l1=30), limits(l1=26), stations,
        reserved={"pending": 4},
        unavailable_ids=frozenset({"pending"}),
    )
    assert plan.targets == {}
    assert plan.remaining["l1"] == 0


def test_unavailable_measurements_not_treated_as_zero():
    bad = planner.Charger("unavailable", {"l1": None, "l2": 0, "l3": 0},
                          16, 6, 32)
    plan = planner.plan_reductions(totals(l1=20), limits(l1=15), [bad])
    assert plan.targets == {}
    assert plan.remaining["l1"] == 5


def test_no_eligible_does_not_change_inactive_charger():
    off = planner.Charger("off", {"l1": 16, "l2": 0, "l3": 0},
                          16, 6, 32, active=False)
    plan = planner.plan_reductions(totals(l1=20), limits(l1=15), [off])
    assert not plan.targets


def test_reduction_only_counts_current_actually_freed():
    stations = [charger("taper", 12, current=48)]
    plan = planner.plan_reductions(totals(l1=28), limits(l1=20), stations, allow_stops=True)
    # Minimum 6 frees 6 A, so a complete solution requires stopping.
    assert plan.targets == {} and plan.stops == ("taper",)
    assert plan.remaining["l1"] == 0


def test_residual_not_claimed_solved_when_non_ev_load_exceeds_limit():
    plan = planner.plan_reductions(totals(l1=30), limits(l1=10),
                                    [charger("one",6)], allow_stops=True)
    assert plan.stops == ("one",) and plan.remaining["l1"] == 14


def test_soft_margin_does_not_make_unnecessary_stop_at_minimum():
    plan = planner.plan_reductions(totals(l1=58),limits(l1=55),
                                    [charger("one",8)],allow_stops=True,
                                    stop_reserve={"l1":2})
    assert plan.targets == {"one":6} and not plan.stops
    assert plan.remaining["l1"] == 1


def test_single_phase_overload_does_not_starve_triphasic_charger():
    stations = [charger("mono", 32), charger("tri",16,mode="tri")]
    plan = planner.plan_reductions(totals(l1=64,l2=30,l3=30),
                                   limits(l1=59.5,l2=60,l3=60),stations)
    assert plan.targets == {"mono":27}
    assert not any(plan.remaining.values())


def test_reduce_highest_before_considering_multiphase_advantage():
    stations = [charger("mono", 26), charger("tri", 25, mode="tri")]
    plan = planner.plan_reductions(totals(l1=51,l2=25,l3=25), limits(l1=50,l2=24,l3=24), stations)
    assert plan.targets == {"mono":25,"tri":24}


def test_fractional_legacy_authorization_and_measurements_emit_integer_targets():
    stations = [charger("mono", 12.1, current=12.3)]
    plan = planner.plan_reductions(totals(l1=20.1), limits(l1=20), stations)
    assert plan.targets == {"mono":12}
    assert all(float(v).is_integer() for v in plan.targets.values())


def test_equal_currents_prefer_mono_when_only_one_phase_needs_correction():
    stations = [charger("tri", 20, mode="tri"), charger("mono",20)]
    plan = planner.plan_reductions(totals(l1=40,l2=20,l3=20),
                                   limits(l1=39,l2=30,l3=30),stations)
    assert plan.targets == {"mono":19}


def test_equal_currents_prefer_tri_when_multiple_phases_need_correction():
    stations = [charger("tri",20,mode="tri"),charger("mono",20)]
    plan = planner.plan_reductions(totals(l1=40,l2=20,l3=20),
                                   limits(l1=39,l2=19,l3=19),stations)
    assert plan.targets == {"tri":19}


def test_custom_plan_is_extended_to_cover_residual():
    stations = [charger("a",16),charger("b",16)]
    plan = planner.plan_reductions(totals(l1=32),limits(l1=24),
                                   stations,proposal={"b":12})
    assert plan.targets == {"a":12,"b":12}
    assert not any(plan.remaining.values())


def test_custom_plan_is_atomic_and_cannot_override_safety():
    import pytest
    stations = [charger("a",16),charger("b",16)]
    for proposal in ({"a":12,"unknown":6},{"a":True},{"a":12.3},
                     {"a":5},{"a":17},{"a":12,"b":8}):
        with pytest.raises(ValueError):
            planner.plan_reductions(totals(l1=32),limits(l1=24),stations,
                    proposal=proposal,unavailable_ids=frozenset({"b"}))


def test_context_exposes_single_current_set_and_integer_phase_budgets():
    from dataclasses import replace
    a = charger("a",16,original=24,mode="tri")
    b = replace(charger("b",0),active=False)
    context = planner.regulation_context(
        projected_totals=totals(l1=60.1,l2=59.1,l3=58.9), limits=limits(l1=60,l2=60,l3=60),
        projected=[replace(a,currents=dict.fromkeys(planner.PHASES,12)),b],
        unavailable_ids={"a"}, names={"a":"Alpha","b":"Beta"},
        topology={"b":("l2",)})
    assert context["api_version"]==1
    assert context["phases"]["l1"] == {"currents_a":60.1,"limit_a":60,"reduce_a":1,"available_a":0}
    assert context["phases"]["l2"]["available_a"]==0
    assert context["phases"]["l3"]["available_a"]==1
    assert all(type(context["phases"][p][k]) is int for p in planner.PHASES for k in ("limit_a","reduce_a","available_a"))
    assert context["chargers"][0]["memorized_a"]==24
    assert context["chargers"][0]["currents_a"]==dict.fromkeys(planner.PHASES,12.)
    assert type(context["chargers"][0]["currents_a"]["l1"]) is float
    assert context["chargers"][1]["phases"]==["l2"]
    assert all("projected_a" not in c and "pending" not in c for c in context["chargers"])
    assert "installation" not in context and "mode" not in context
    assert not any(c["editable"] for c in context["chargers"])
