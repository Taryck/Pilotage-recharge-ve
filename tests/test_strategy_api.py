"""Strategy API v1: built-in parity, partial rejection, catalogue, offline tests."""
import importlib
from pathlib import Path
import sys
from types import ModuleType
import pytest

ROOT = Path(__file__).resolve().parents[1] / 'custom_components' / 'ev_load_manager'
package = ModuleType('strategy_api_tests')
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
planner = importlib.import_module(package.__name__ + '.planner')
catalog = importlib.import_module(package.__name__ + '.strategy_catalog')
PHASES = planner.PHASES


def currents(a, used=PHASES):
    return {p:a if p in used else 0 for p in PHASES}


def test_catalogue_many_one_active_and_delete():
    a,b = list(catalog.EXAMPLES)
    assert set(catalog.list_catalogue({})) == {a,b}
    opts = catalog.next_options({}, 'upload', 'mine', catalog.example_source(a))
    opts = catalog.next_options(opts, 'upload', 'mine2', catalog.example_source(b))
    assert len(catalog.catalogue(opts)) == 2 and catalog.selected_policy(opts) is None
    opts = catalog.next_options(opts, 'select', a)
    assert catalog.selected_policy(opts) is not None
    opts = catalog.next_options(opts, 'select', 'mine2')
    assert opts[catalog.SELECTED] == 'mine2'
    opts = catalog.next_options(opts, 'delete', 'mine2')
    assert catalog.selected_policy(opts) is None and len(catalog.catalogue(opts)) == 1
    for action in ('delete','edit','upload'):
        with pytest.raises(ValueError):
            catalog.next_options(opts,action,a,catalog.example_source(a))
    with pytest.raises(ValueError):
        catalog.next_options(opts, 'upload', '../evil', '{}')
    with pytest.raises(ValueError):
        catalog.next_options(opts, 'upload', 'missing_metadata', '{}')
    with pytest.raises(ValueError):
        catalog.next_options(opts, 'upload', 'unsafe', '{# title: Unsafe\ndescription: No. #}{% if false %}{{ states("x") }}{% endif %}{}')


def test_partial_rejection_and_residual_completion():
    cs = [planner.Charger('a', currents(24),24,6,32), planner.Charger('b',currents(24),24,6,32)]
    ctx = planner.regulation_context(projected_totals=currents(48), limits=currents(40),projected=cs,unavailable_ids=set(),names={'a':'A','b':'B'})
    accepted,upper,rejected = planner.split_proposal(ctx, {'a':22.9,'b':100,'unknown':6})
    assert accepted == {'a':22} and len(rejected) == 2
    result = planner.plan_reductions(currents(48),currents(40),cs,proposal=accepted)
    assert not any(result.remaining.values()) and result.targets['a'] <= 22


def test_balanced_example_matches_python_for_three_stations():
    chargers = [planner.Charger(sid,currents(a),a,6,48) for sid,a in [('a',32),('b',24),('c',16)]]
    context = planner.regulation_context(projected_totals=currents(72),limits=currents(60),projected=chargers,unavailable_ids=set(),names={c.identifier:c.identifier for c in chargers})
    balanced = catalog.compile_source(catalog.example_source('optimisation_maximale'))(context)
    assert balanced == planner.plan_reductions(currents(72),currents(60),chargers).targets
    assert catalog.compile_source(catalog.example_source('gros_consommateurs'))(context) == balanced


def test_recovery_proposal_and_fallback_respect_phase_budget_and_nominal():
    candidates = [planner.RecoveryCandidate('a',('l1',),12,16,24,6),
                  planner.RecoveryCandidate('b',('l1',),10,14,24,6),
                  planner.RecoveryCandidate('c',('l2',),12,20,24,6)]
    targets, rejected = planner.plan_recovery(candidates,currents(10),reserve=.7,proposal={'a':13,'b':14,'c':24})
    assert targets == {'a':13,'c':20}
    assert set(rejected)=={'b'}


@pytest.mark.parametrize('name',list(catalog.EXAMPLES))
@pytest.mark.parametrize('seed',[12,42,91])
def test_random_configured_parking_both_directions(name,seed):
    rows=[{'id':str(i),'name':f'Borne {i}', 'phases':list(used), 'min_a':6,'max_a':32 if len(used)==1 else 48} for i,used in enumerate([PHASES,('l1',),('l2',),('l3',),PHASES])]
    policy = catalog.compile_source(catalog.example_source(name))
    results = [catalog.evaluate_case(case,policy(case[0])) for case in catalog.scenarios(rows,currents(60),seed)]
    assert len(results)==12 and sum(r['mode']=='restore' for r in results)==4
    assert all(not any(v > 1e-5 for v in r['residual_a'].values()) for r in results if r['feasible'])
    assert all(r['efficiency_after'] > r['efficiency_before'] for r in results if r['mode']=='restore' and r['feasible'])
    assert all(not r['rejected'] for r in results if r['feasible'])
    if name == 'optimisation_maximale':
        for case in catalog.scenarios(rows,currents(60),seed):
            ctx,cs, candidates, margin, scenario = case
            proposed = policy(ctx)
            if scenario=='reduce':
                totals = {p:ctx['phases'][p]['currents_a'] for p in PHASES}
                limits = {p:ctx['phases'][p]['limit_a'] for p in PHASES}
                assert proposed == planner.plan_reductions(totals,limits,cs).targets


def test_largest_total_three_phase_reduced_before_32_amp_mono():
    cs=[planner.Charger('mono',currents(32,('l1',)),32,6,32),
        planner.Charger('tri',currents(16),16,6,48)]
    totals={'l1':48,'l2':16,'l3':16}
    limits={'l1':47,'l2':60,'l3':60}
    ctx=planner.regulation_context(projected_totals=totals,limits=limits,projected=cs,unavailable_ids=set(),names={c.identifier:c.identifier for c in cs})
    assert catalog.compile_source(catalog.example_source('gros_consommateurs'))(ctx)=={'tri':15}


def test_mixed_plan_independent_phases_and_clamped_fractional_targets():
    cs=[planner.Charger('mono1',currents(20,('l1',)),20,6,32),
        planner.Charger('mono2',currents(8,('l2',)),8,6,32,24)]
    totals={'l1':65,'l2':20,'l3':12}
    limits=currents(60)
    candidates=[planner.RecoveryCandidate('mono2',('l2',),8,12,24,6)]
    ctx=planner.regulation_context(projected_totals=totals,limits=limits,projected=cs,unavailable_ids=set(),names={c.identifier:c.identifier for c in cs},candidates=candidates)
    low, high, rejected=planner.plan_adjustments(ctx,cs,candidates,{'l1':-5,'l2':40,'l3':48},reserve=.7,proposal={'mono1':18.9,'mono2':24.9})
    assert low.targets=={'mono1':15} and high=={'mono2':12} and not rejected
    assert all(type(target) is int for target in [*low.targets.values(),*high.values()])


def test_unmeasurable_active_charger_is_stopped_in_planner():
    c=planner.Charger('unknown',{'l1':None,'l2':0,'l3':0},16,6,32)
    plan=planner.plan_reductions(currents(70),currents(60),[c],allow_stops=True)
    assert plan.stops==('unknown',)
    with pytest.raises(ValueError):
        planner.plan_reductions(currents(70),currents(60),[c],reserved={'unknown':1},proposal={})


def test_documented_complete_templates_compile_under_current_contract():
    doc=(ROOT.parents[1]/"STRATEGIES.md").read_text()
    import re
    snippets=re.findall(r"```jinja\n(.*?)\n```",doc,re.S)
    ctx=planner.regulation_context(projected_totals=currents(61),limits=currents(60),
          projected=[planner.Charger('a',currents(16),16,6,32)],unavailable_ids=set(),names={'a':'A'})
    templates=[snippet for snippet in snippets if snippet.startswith("{# title:")]
    assert len(templates)>=3
    for template in templates:
        result=catalog.compile_source(template)(ctx)
        assert isinstance(result,dict)


def test_public_contract_without_redundant_flags_and_restart_protection():
    cs = [
        planner.Charger('active', currents(8, ('l1',)), 8, 6, 32, 24),
        planner.Charger('paused', currents(0), 6, 6, 32, 24, False),
        planner.Charger('finished', currents(0), 6, 6, 32, None, False),
        planner.Charger('waiting', currents(8, ('l3',)), 8, 6, 32, 24),
    ]
    limits=currents(60)
    totals={'l1':8., 'l2':0., 'l3':8.}
    topology={'active':('l1',), 'paused':('l2',), 'finished':('l3',), 'waiting':('l3',)}
    candidates=[planner.RecoveryCandidate('active',('l1',),8,16,24,6),
                planner.RecoveryCandidate('paused',('l2',),6,6,6,6,True)]
    ctx=planner.regulation_context(projected_totals=totals,limits=limits,projected=cs,
                topology=topology, unavailable_ids={'waiting'}, names={c.identifier:c.identifier for c in cs},
                candidates=candidates)
    assert ctx['api_version']==1
    rows={c['id']:c for c in ctx['chargers']}
    assert all(set(c)=={'id','name','currents_a','phases','setpoint_a','memorized_a','min_a','max_a','active','editable'} for c in rows.values())
    assert rows['active']['editable'] and rows['paused']['editable']
    assert not rows['finished']['editable'] and not rows['waiting']['editable']
    assert rows['paused']['currents_a']==currents(0) and rows['paused']['phases']==['l2']
    # The user uses the existing fields; the controller owns restart eligibility.
    for name in catalog.EXAMPLES:
        proposed=catalog.compile_source(catalog.example_source(name))(ctx)
        assert proposed=={'paused':6,'active':24}
        low, high, rejected=planner.plan_adjustments(ctx,cs,candidates,{'l1':52,'l2':60,'l3':52},
                reserve=0,proposal={**proposed,'finished':6,'waiting':16})
        assert not low.targets and high=={'paused':6,'active':16}
        assert set(rejected)=={'finished','waiting'}
    # A proposal on an inactive charger cannot itself create restart eligibility.
    _, upper, rejected=planner.split_proposal(ctx,{'paused':6})
    assert not upper and rejected=={'paused':'invalid_restart'}
