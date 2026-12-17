"""Stage 3: which nodes are worth drawing, and the edges between them.

This is where opinion lives (what counts as architecture). Per-cloud special cases belong in
the packs, not here; if this module grows an `if cloud == ...`, move it into the pack.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque

from .classify import Pack, dominant, unit_band
from .model import DEdge, Diagram, DNode, GNode, Graph, Service

# More than this many of one service in one unit are drawn as one box with a count.
COLLAPSE_OVER = 2
# A hidden resource that joins this many drawn resources or fewer is drawn as an association
# line between them (subnet <-> route table, firewall <-> Log Analytics). More is noise.
MAX_ASSOCIATED = 3
# A node that is not drawn but has more raw inputs AND more raw outputs than this (a shared
# local.tags, an output listing every subnet ID) would join everything to everything: N inputs
# times M outputs lines. It is not walked through; the skipped hubs are listed on stderr.
HUB_DEGREE = 8

# tgreach makes paths under the tree relative, but an error about a file outside it (an
# _envcommon include above --live) keeps the absolute path. That must not reach a diagram that
# gets shared: the legend keeps the file name only; stderr keeps the full text. A match starts
# at a root (/ or X:\) that is not part of a URL or a relative path, and runs to the last
# separator before the file name, so directory names with spaces are covered.
_ABS_PATH = re.compile(r"""(?<![\w.:/\\-])(?:/|[A-Za-z]:\\)(?:[^/\\\n"':]*[/\\])+""")


def _shareable(text: str) -> str:
    return _ABS_PATH.sub("…/", text)


def _icon_decision(svc: Service | None) -> str:
    if svc is None:
        return "none (no classified resource)"
    return svc.label if svc.icon else f"none ({svc.label} has no icon in the pack)"


def _last(name: str) -> str:
    return name.rsplit("/", 1)[-1]


def _unit_services(graph: Graph, pack: Pack) -> dict[str, list[Service]]:
    out: dict[str, list[Service]] = defaultdict(list)
    for n in graph.nodes:
        if n.layer != "terraform":
            continue
        svc = None
        if n.kind == "resource" and n.type:
            svc = pack.service_for_type(n.type)
        elif n.kind == "module":
            svc = pack.service_for_source(n.source)
        if svc:
            out[n.unit].append(svc)
    for u in graph.units:
        if not u.readable:
            svc = pack.service_for_source(u.source)
            if svc:
                out[u.name].append(svc)
    return out


def _bands(graph: Graph, pack: Pack, decisions: list[str]) -> dict[str, str]:
    services = _unit_services(graph, pack)
    bands = {}
    for u in graph.units:
        band, why = unit_band(u, services.get(u.name, []), pack)
        bands[u.name] = band
        decisions.append(f"{u.name}: band {band} ({why})")
    return bands


def _unlisted_types(graph: Graph, pack: Pack) -> Counter:
    c: Counter = Counter()
    for n in graph.nodes:
        if (n.kind == "resource" and n.layer == "terraform" and n.type and n.provider_prefix in pack.providers
                and n.type not in pack.hidden_types and pack.service_for_type(n.type) is None):
            c[n.type] += 1
    return c


def _common_notes(graph: Graph, pack: Pack) -> list[str]:
    notes = []
    for unit, err in sorted(graph.unreadable.items()):
        notes.append(f"not read: {unit} ({_shareable(err)})")
    for unit in sorted(graph.dependencies_unknown):
        notes.append(f"{unit}: what it depends on is unknown, so it may have inputs not drawn")
    for item in graph.not_read:
        notes.append(f"not read: {_shareable(item)}")
    if graph.unresolved:
        notes.append(f"{graph.unresolved} reference(s) matched nothing tgreach read (see `unresolved` in the graph)")
    unlisted = _unlisted_types(graph, pack)
    if unlisted:
        listed = ", ".join(f"{t} ({c})" if c > 1 else t for t, c in sorted(unlisted.items()))
        notes.append(f"not in the {pack.name} pack, drawn as a plain box: {listed}")
    return notes


def build_unit_level(graph: Graph, pack: Pack, title: str) -> Diagram:
    decisions: list[str] = []
    bands = _bands(graph, pack, decisions)
    services = _unit_services(graph, pack)
    nodes = []
    for u in sorted(graph.units, key=lambda u: u.name):
        svc = dominant(services.get(u.name, []))
        note = ""
        if not u.readable:
            note = "not read: classified from its source" if svc else "not read"
        nodes.append(DNode(
            id=f"u:{u.name}", label=_last(u.name), sublabel=u.name.rsplit("/", 1)[0] if "/" in u.name else "",
            service=svc, band=bands[u.name], group="", certain=u.readable, note=note,
        ))
        decisions.append(f"{u.name}: icon {_icon_decision(svc)}")
    unreadable = {u.name for u in graph.units if not u.readable}
    edges = sorted({
        DEdge(f"u:{d.dependency}", f"u:{d.dependent}", d.ordering_only,
              d.dependent not in unreadable and d.dependency not in unreadable)
        for d in graph.unit_deps
    }, key=lambda e: (e.src, e.dst))
    return Diagram(title, "unit", pack.label, list(pack.bands), nodes, edges,
                   _common_notes(graph, pack), decisions)


class _Walker:
    """Reachability between drawn nodes through everything that is not drawn.

    An edge is (dependency -> dependent), with two flags: widened (tgreach reached it only by
    widening, so uncertain) and ordering (depends_on / replace_triggered_by only). A path is
    certain if no edge on it is widened, and carries data if no edge on it is ordering.
    """

    def __init__(self, graph: Graph, drawn: set[str]):
        self.fwd: dict[str, list[tuple[str, bool, bool]]] = defaultdict(list)
        self.back: dict[str, list[tuple[str, bool, bool]]] = defaultdict(list)
        for e in graph.edges:
            self.fwd[e.dependency].append((e.dependent, e.widened_only, e.ordering_only))
            self.back[e.dependent].append((e.dependency, e.widened_only, e.ordering_only))
        for adj in (self.fwd, self.back):
            for k in adj:
                adj[k].sort()
        self.drawn = drawn
        self.hubs = {n for n in set(self.fwd) | set(self.back)
                     if n not in drawn and len(self.fwd.get(n, ())) > HUB_DEGREE
                     and len(self.back.get(n, ())) > HUB_DEGREE}

    def reach(self, start: str, forward: bool) -> dict[str, tuple[bool, bool]]:
        """Drawn nodes reachable from start -> (certain, data) of the best path to each."""
        adj = self.fwd if forward else self.back
        queue = deque([(start, True, True)])
        seen = {(start, True, True)}
        found: dict[str, tuple[bool, bool]] = {}
        while queue:
            cur, certain, data = queue.popleft()
            for nxt, widened, ordering in adj.get(cur, ()):
                state = (nxt, certain and not widened, data and not ordering)
                if state in seen:
                    continue
                seen.add(state)
                if nxt in self.drawn:
                    old = found.get(nxt)
                    if old is None or state[1:] > old:
                        found[nxt] = state[1:]
                elif nxt not in self.hubs:
                    queue.append(state)
        return found


def build_resource_level(graph: Graph, pack: Pack, title: str) -> Diagram:
    decisions: list[str] = []
    bands = _bands(graph, pack, decisions)
    by_id = {n.id: n for n in graph.nodes}

    drawn: dict[str, DNode] = {}
    other_providers: Counter = Counter()
    for n in graph.nodes:
        if n.layer != "terraform":
            continue
        if n.kind == "resource" and n.type:
            if n.provider_prefix not in pack.providers:
                other_providers[n.provider_prefix or "?"] += 1
                continue
            if n.type in pack.hidden_types:
                continue
            svc = pack.service_for_type(n.type)
            name = n.ref.split(".", 1)[1] if "." in n.ref else n.ref
            where = n.module.replace("module.", "") + "/" if n.module else ""
            drawn[n.id] = DNode(f"r:{n.id}", svc.label if svc else n.type, where + name, svc,
                                bands[n.unit], n.unit, True)
        elif n.kind == "module" and n.id in graph.opaque_modules:
            svc = pack.service_for_source(n.source)
            drawn[n.id] = DNode(f"r:{n.id}", svc.label if svc else "module", n.ref.replace("module.", ""), svc,
                                bands[n.unit], n.unit, False, note="module not read")
        elif n.kind == "placeholder" and n.placeholder == "unreadable_unit":
            unit = next(u for u in graph.units if u.name == n.unit)
            svc = pack.service_for_source(unit.source)
            drawn[n.id] = DNode(f"r:{n.id}", svc.label if svc else "unit", _last(n.unit), svc,
                                bands[n.unit], n.unit, False,
                                note="not read: classified from its source" if svc else "not read")
        elif n.kind == "placeholder":
            drawn[n.id] = DNode(f"r:{n.id}", "unread files", n.module or _last(n.unit), None,
                                bands[n.unit], n.unit, False, note="not read")

    walker = _Walker(graph, set(drawn))
    for hub in sorted(walker.hubs):
        decisions.append(f"not walked through (joins more than {HUB_DEGREE} inputs to more than "
                         f"{HUB_DEGREE} outputs): {hub}")

    members: dict[str, str] = {gid: d.id for gid, d in drawn.items()}
    final: dict[str, DNode] = {d.id: d for d in drawn.values()}

    # Fold contained services into their container (subnets into the virtual network they are
    # declared in): containment is nesting, not data flow, and drawn as arrows it buried the
    # real links in a render review. Only when exactly one container of the right service in
    # the same unit is a certain data input.
    folded: dict[str, list[str]] = defaultdict(list)
    for gid, d in sorted(drawn.items()):
        if not d.certain or not d.service or d.service.key not in pack.fold_into:
            continue
        target = pack.fold_into[d.service.key]
        parents = [p for p, (certain, data) in walker.reach(gid, forward=False).items()
                   if certain and data and drawn[p].certain and drawn[p].group == d.group
                   and drawn[p].service and drawn[p].service.key == target]
        if len(parents) == 1:
            members[gid] = drawn[parents[0]].id
            final.pop(d.id, None)
            folded[drawn[parents[0]].id].append(d.sublabel)
    for pid, names in sorted(folded.items()):
        parent = final[pid]
        parent.note = f"{len(names)} subnet(s): {', '.join(sorted(names))}"
        decisions.append(f"{parent.group}: {len(names)} subnet(s) drawn inside {parent.label} {parent.sublabel}")

    # Collapse many of one service in one unit into a counted box.
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for gid, d in drawn.items():
        if d.service and d.certain and members[gid] == d.id:
            groups[(d.group, d.service.key)].append(gid)
    for (unit, key), gids in sorted(groups.items()):
        if len(gids) <= COLLAPSE_OVER:
            continue
        gids.sort()
        first = drawn[gids[0]]
        merged_id = f"c:{unit}:{key}"
        names = sorted(drawn[g].sublabel for g in gids)
        merged = DNode(merged_id, f"{first.label} ×{len(gids)}", ", ".join(names), first.service,
                       first.band, unit, True, count=len(gids))
        old_ids = {drawn[g].id for g in gids}
        for g in gids:
            final.pop(drawn[g].id, None)
        for k, v in members.items():
            if v in old_ids:
                members[k] = merged_id
        final[merged_id] = merged
        decisions.append(f"{unit}: {len(gids)} × {first.label} drawn as one box")

    _disambiguate(final, by_id)
    uncertain = {d.id for d in final.values() if not d.certain}
    edges = _edges(graph, walker, members, uncertain)

    notes = _common_notes(graph, pack)
    if other_providers:
        listed = ", ".join(f"{p} ({c})" for p, c in sorted(other_providers.items()))
        notes.append(f"resources of other providers left out: {listed}")
    return Diagram(title, "resource", pack.label, list(pack.bands),
                   sorted(final.values(), key=lambda d: d.id), edges, notes, decisions)


def _disambiguate(nodes: dict[str, DNode], by_id: dict[str, GNode]) -> None:
    """Two boxes in one unit with the same label and name (a policy definition and its
    assignment, both called allowed_locations) get the resource type as a third line."""
    seen: dict[tuple[str, str, str], list[DNode]] = defaultdict(list)
    for d in nodes.values():
        seen[(d.group, d.label, d.sublabel)].append(d)
    for same in seen.values():
        if len(same) < 2:
            continue
        for d in same:
            g = by_id.get(d.id[2:])
            if g and g.type:
                d.note = g.type.split("_", 1)[1] if "_" in g.type else g.type


def _edges(graph: Graph, walker: _Walker, members: dict[str, str], uncertain: set[str]) -> list[DEdge]:
    """Edges between drawn boxes, following the graph through everything not drawn.

    Variables, locals, outputs, Terragrunt dependency blocks and hidden resources are walked
    through, so an output in one unit feeding a variable in another becomes one line between
    the two resources. A line is certain only if its path uses no widened edge AND neither end
    is a box tgreach could not read. It is order, not data, when no path to it carries data
    (every path has a depends_on or replace_triggered_by edge). A hidden resource with nothing
    drawn downstream but two or three drawn inputs (an association, a role assignment, a
    diagnostic setting) becomes a plain line between those inputs.
    """
    best: dict[tuple[str, str], DEdge] = {}

    def rank(e: DEdge) -> tuple[bool, bool]:
        return (e.certain, not e.ordering)

    def add(a: str, b: str, certain: bool, data: bool, assoc: bool):
        src, dst = members[a], members[b]
        if src == dst:
            return
        if assoc and dst < src:
            src, dst = dst, src
        certain = certain and src not in uncertain and dst not in uncertain
        new = DEdge(src, dst, not data, certain, assoc)
        old = best.get((src, dst))
        if old is None or rank(new) > rank(old):
            best[(src, dst)] = new

    for gid in sorted(members):
        for t, (certain, data) in sorted(walker.reach(gid, forward=True).items()):
            add(gid, t, certain, data, False)

    for n in sorted(graph.nodes, key=lambda n: n.id):
        if n.id in members or n.kind != "resource" or n.layer != "terraform" or n.id in walker.hubs:
            continue
        if walker.reach(n.id, forward=True):
            continue
        inputs = sorted(t for t, (certain, data) in walker.reach(n.id, forward=False).items() if certain and data)
        if 2 <= len({members[i] for i in inputs}) <= MAX_ASSOCIATED:
            for i, a in enumerate(inputs):
                for b in inputs[i + 1:]:
                    if (members[a], members[b]) not in best and (members[b], members[a]) not in best:
                        add(a, b, True, True, True)

    return sorted(best.values(), key=lambda e: (e.src, e.dst))
