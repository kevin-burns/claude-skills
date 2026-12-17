"""Stage 1: tgreach graph JSON -> Graph. The only module that knows the JSON shape.

Schema reference: docs/graph-json.md in the tgreach repository. Version 1 only; an
unknown schema_version is refused rather than guessed at, as the schema's own contract asks.
"""

from __future__ import annotations

import json

from .model import GEdge, GNode, Graph, Unit, UnitDep

SUPPORTED_SCHEMA = 1

# Reasons that say "comes after", not "reads a value from" (graph-json.md, "Edges").
ORDERING_REASONS = {"depends_on", "replace_triggered_by"}


class GraphError(ValueError):
    pass


def load(path: str) -> Graph:
    with open(path, encoding="utf-8") as fh:
        try:
            doc = json.load(fh)
        except json.JSONDecodeError as exc:
            raise GraphError(f"{path}: not JSON ({exc})") from None
    return parse(doc, path)


def parse(doc: dict, where: str = "graph") -> Graph:
    if not isinstance(doc, dict) or "schema_version" not in doc:
        raise GraphError(f"{where}: no schema_version; expected the output of `tgreach graph --json`")
    version = doc["schema_version"]
    if version != SUPPORTED_SCHEMA:
        raise GraphError(
            f"{where}: schema_version {version} is not supported (this skill reads {SUPPORTED_SCHEMA}); "
            "update the skill or use a matching tgreach"
        )
    try:
        return _parse(doc, where)
    except (KeyError, TypeError) as exc:
        raise GraphError(f"{where}: not a complete tgreach graph document (missing or malformed {exc})") from None


def _real_unresolved(doc: dict) -> int:
    """References that matched nothing. "(dependent missing) <- X" is a value passed to a
    variable the module does not declare: Terraform ignores it, so it hides no link."""
    return sum(1 for u in doc.get("unresolved", []) for r in u["references"]
               if not r.startswith("(dependent missing)"))


def _parse(doc: dict, where: str) -> Graph:
    level = doc["level"]
    if level == "node" and ("nodes" not in doc or "edges" not in doc):
        raise GraphError(f"{where}: level is node but nodes or edges are absent")

    units = [Unit(u["name"], bool(u["readable"]), u.get("source")) for u in doc["units"]]
    unit_deps = [UnitDep(d["dependent"], d["dependency"], bool(d["ordering_only"])) for d in doc["unit_dependencies"]]

    nodes = [GNode(
        id=n["id"], unit=n["unit"], module=n.get("module", ""), ref=n["ref"], kind=n["kind"],
        layer=n.get("layer", "terraform"), type=n.get("type"), provider_prefix=n.get("provider_prefix"),
        source=n.get("source"), source_dir=n.get("source_dir"), placeholder=n.get("placeholder"),
    ) for n in doc.get("nodes", [])]

    edges = []
    for e in doc.get("edges", []):
        reasons = set(e["reasons"])
        edges.append(GEdge(e["dependency"], e["dependent"], reasons == {"widened"},
                           bool(reasons) and reasons <= ORDERING_REASONS))

    unreadable = {u["unit"]: u["error"] for u in doc["unreadable_units"]}
    deps_unknown = {u["unit"] for u in doc["unreadable_units"] if not u.get("dependencies_known", True)}
    # A module call is opaque exactly when tgreach found no directory for it (graph-json.md,
    # "Module calls"). A widening on a module call can also mean for_each/count/depends_on on a
    # module that WAS read, so widenings are not the test.
    opaque = {n.id for n in nodes if n.kind == "module" and n.layer == "terraform" and not n.source_dir}

    return Graph(
        input=doc["input"], level=level, tgreach_version=doc.get("tgreach_version", "unknown"),
        units=units, unit_deps=unit_deps, nodes=nodes, edges=edges, unreadable=unreadable,
        dependencies_unknown=deps_unknown, opaque_modules=opaque, unresolved=_real_unresolved(doc),
        not_read=list(doc["not_read"]), advisory=doc.get("advisory", ""),
    )
