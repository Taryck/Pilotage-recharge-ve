"""Regression tests for the administrator-editable sandboxed Jinja policy."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_load_manager"
spec = importlib.util.spec_from_file_location("test_reduction_policy", ROOT / "reduction_policy.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Policy = module.ReductionPolicy


def test_example_policy_can_be_copied_and_edited(tmp_path):
    path = tmp_path / module.POLICY_FILENAME
    assert Policy.load(str(path)) is None
    path.write_text((ROOT / "examples/reduction.jinja").read_text())
    policy = Policy.load(str(path))
    context = {"chargers":[{"id":"a","editable":True,"min_a":6,"max_a":32,
                            "setpoint_a":24,"projected_a":{"l1":24},"phases":["l1"]},
                           {"id":"b","editable":False}],
               "phases":{"l1":{"reduce_a":8}}}
    assert policy(context) == {"a":16}
    path.write_text(path.read_text().replace("c.min_a, 16","c.min_a, 12"))
    assert Policy.load(str(path))(context) == {"a":12}


@pytest.mark.parametrize("source",[
    "{{ [].__class__.__mro__ }}",
    "{{ states('sensor.test') }}",
    "{% include '/etc/passwd' %}",
    "{{ chargers.append('injection') }}",
    "[1,2,3]",
    "{'a': 12}",
])
def test_rejects_unsafe_or_invalid_templates(source):
    with pytest.raises(Exception):
        Policy(source)({"chargers":[]})


def test_limit_template_size(tmp_path):
    path=tmp_path / module.POLICY_FILENAME
    path.write_text("a"*(module.MAX_TEMPLATE_BYTES+1))
    with pytest.raises(ValueError,match="16 KiB"):
        Policy.load(str(path))


def test_limit_result_size():
    with pytest.raises(ValueError,match="64 KiB"):
        Policy("x"*module.MAX_OUTPUT_BYTES+"z")({})
