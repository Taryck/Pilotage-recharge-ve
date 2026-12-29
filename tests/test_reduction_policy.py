"""Regression tests for the administrator-editable sandboxed Jinja policy."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_load_manager"
spec = importlib.util.spec_from_file_location("test_reduction_policy", ROOT / "reduction_policy.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Policy = module.ReductionPolicy


def test_example_policy_can_be_copied_and_edited():
    source=(ROOT / "examples/optimisation_maximale.jinja").read_text()
    assert Policy(source)
    assert Policy(source.replace("Optimisation maximale", "Custom optimization"))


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


def test_limit_template_size():
    with pytest.raises(ValueError,match="16 KiB"):
        Policy("a"*(module.MAX_TEMPLATE_BYTES+1))


def test_limit_result_size():
    with pytest.raises(ValueError,match="64 KiB"):
        Policy("{{ 'x' * 65537 }}")({})

@pytest.mark.parametrize("source",[
    "{% if false %}{{ states('sensor.test') }}{% endif %}{}",
    "{% if false %}{{ hass.services.call('switch','turn_on') }}{% endif %}{}",
    "{% if false %}{% include 'secret' %}{% endif %}{}",
    "{% if false %}{{ chargers[0].__class__ }}{% endif %}{}",
])
def test_forbidden_constructs_rejected_at_import_even_when_unreachable(source):
    with pytest.raises(Exception):
        Policy(source)
