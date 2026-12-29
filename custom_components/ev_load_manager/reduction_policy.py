"""Optional, administrator-authored Jinja policy; no HA API or Python execution.

Only immutable JSON data enters the sandbox. The core planner validates and
completes proposed reductions. A missing file selects the standard strategy.
"""
from __future__ import annotations

import json
from time import monotonic

from jinja2 import StrictUndefined, meta, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment

MAX_TEMPLATE_BYTES = 16384
MAX_OUTPUT_BYTES = 65536


class ReductionPolicy:
    def __init__(self, source: str):
        env = ImmutableSandboxedEnvironment(undefined=StrictUndefined, autoescape=False, extensions=["jinja2.ext.loopcontrols"])
        # No HA functions, imports, file loader, network, arbitrary callables,
        # attribute mutation or unsafe Python attributes. Small set of useful
        # filters; templates are trusted local admin configuration nonetheless.
        env.globals = {k: v for k, v in env.globals.items() if k in ("namespace", "dict", "range")}
        allowed = {"tojson", "int", "float", "round", "min", "max", "sum", "length",
                   "sort", "list", "map", "selectattr", "rejectattr", "default",
                   "abs", "first", "last"}
        env.filters = {k: v for k, v in env.filters.items() if k in allowed}
        if not isinstance(source, str) or len(source.encode("utf-8")) > MAX_TEMPLATE_BYTES:
            raise ValueError("Strategy exceeds 16 KiB")
        tree = env.parse(source)
        globals_allowed = {"api_version", "phases", "chargers", "budget_ok"}
        declared = {n.name for n in tree.find_all(nodes.Name) if n.ctx in ("store", "param")}
        unknown = meta.find_undeclared_variables(tree) - globals_allowed - declared
        if unknown:
            raise ValueError("Unsupported Jinja names: " + ", ".join(sorted(unknown)))
        if any(tree.find_all((nodes.Include, nodes.Import, nodes.FromImport, nodes.Extends))):
            raise ValueError("External Jinja templates and imports are forbidden")
        macros = {node.name for node in tree.find_all(nodes.Macro)}
        for call in tree.find_all(nodes.Call):
            obj = call.node
            if isinstance(obj, nodes.Name) and obj.name in {"dict", "namespace", "range", "budget_ok"} | macros:
                continue
            if isinstance(obj, nodes.Getattr) and obj.attr in {"items", "keys", "values", "get"}:
                continue
            raise ValueError("Only pure Jinja helper calls are allowed")
        for attr in tree.find_all(nodes.Getattr):
            if attr.attr.startswith("_"):
                raise ValueError("Private attributes are forbidden")
        for item in tree.find_all(nodes.Getitem):
            if isinstance(item.arg, nodes.Const) and isinstance(item.arg.value, str) and item.arg.value.startswith("_"):
                raise ValueError("Private attributes are forbidden")
        self.template = env.from_string(source)

    def __call__(self, context):
        parts = []
        size = 0
        deadline = monotonic() + 0.15
        for part in self.template.generate(**context, budget_ok=lambda: monotonic() < deadline):
            size += len(part.encode("utf-8"))
            if size > MAX_OUTPUT_BYTES:
                raise ValueError("Reduction policy result exceeds 64 KiB")
            parts.append(part)
        def unique_object(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("Duplicate strategy key")
                value[key] = item
            return value
        result = json.loads("".join(parts), object_pairs_hook=unique_object)
        if not isinstance(result, dict):
            raise ValueError("Reduction policy must return a JSON object")
        return result
