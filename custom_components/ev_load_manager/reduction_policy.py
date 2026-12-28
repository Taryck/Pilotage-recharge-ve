"""Optional, administrator-authored Jinja policy; no HA API or Python execution.

Only immutable JSON data enters the sandbox. The core planner validates and
completes proposed reductions. A missing file selects the standard strategy.
"""
from __future__ import annotations

import json
from pathlib import Path

from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

MAX_TEMPLATE_BYTES = 16384
MAX_OUTPUT_BYTES = 65536
POLICY_FILENAME = "ev_load_manager_reduction.jinja"


class ReductionPolicy:
    def __init__(self, source: str):
        env = ImmutableSandboxedEnvironment(undefined=StrictUndefined, autoescape=False)
        # No HA functions, imports, file loader, network, arbitrary callables,
        # attribute mutation or unsafe Python attributes. Small set of useful
        # filters; templates are trusted local admin configuration nonetheless.
        env.globals = {k: v for k, v in env.globals.items() if k in ("namespace", "dict")}
        allowed = {"tojson", "int", "float", "round", "min", "max", "sum", "length",
                   "sort", "list", "map", "selectattr", "rejectattr", "default",
                   "abs", "first", "last"}
        env.filters = {k: v for k, v in env.filters.items() if k in allowed}
        self.template = env.from_string(source)

    @classmethod
    def load(cls, config_path: str):
        path = Path(config_path)
        try:
            with path.open("rb") as source:
                data = source.read(MAX_TEMPLATE_BYTES + 1)
        except FileNotFoundError:
            return None
        if len(data) > MAX_TEMPLATE_BYTES:
            raise ValueError("Reduction policy exceeds 16 KiB")
        return cls(data.decode("utf-8"))

    def __call__(self, context):
        parts = []
        size = 0
        for part in self.template.generate(**context):
            size += len(part.encode("utf-8"))
            if size > MAX_OUTPUT_BYTES:
                raise ValueError("Reduction policy result exceeds 64 KiB")
            parts.append(part)
        result = json.loads("".join(parts))
        if not isinstance(result, dict):
            raise ValueError("Reduction policy must return a JSON object")
        return result
