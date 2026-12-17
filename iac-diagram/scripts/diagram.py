#!/usr/bin/env python3
"""Draw an editable draw.io architecture diagram from `tgreach graph --json` output.

    tgreach graph --live live --json > graph.json
    diagram.py graph.json -o architecture.drawio [--level unit|resource] [--landscape] [--title T] [--cloud azure]

Standard library only. Writes the .drawio file; what was decided and what was left out goes
to stderr, so a reviewer can see why each unit sits where it does.
Exit codes: 0 written, 1 refused (unknown schema, no or mixed cloud, unknown pack), 2 usage.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

# Python puts this script's own directory first on sys.path, so the package beside it imports.
from iacdiagram import classify, emit_drawio, layout, read, selection


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("graph", help="output of `tgreach graph --json` (schema_version 1)")
    ap.add_argument("-o", "--out", required=True, help="the .drawio file to write")
    ap.add_argument("--level", choices=["unit", "resource"],
                    help="unit: one box per Terragrunt unit (default for a tree); resource: resources inside units")
    ap.add_argument("--landscape", action="store_true",
                    help="bands side by side as columns, for a slide (default: stacked, for a document)")
    ap.add_argument("--title", default=None, help="diagram title (default: Architecture)")
    ap.add_argument("--cloud", help="pack to use when the estate mixes clouds (azure, ...)")
    args = ap.parse_args(argv)

    try:
        graph = read.load(args.graph)
        if args.cloud:
            pack = classify.load_pack(args.cloud)
        else:
            pack, votes = classify.detect_cloud(graph, classify.all_packs())
            if pack is None:
                if not votes:
                    packs = ", ".join(p.name for p in classify.all_packs())
                    seen = sorted({n.provider_prefix for n in graph.nodes
                                   if n.kind == "resource" and n.provider_prefix})
                    if graph.units and all(not u.readable for u in graph.units):
                        first = sorted(graph.unreadable.items())[0]
                        print(f"refused: tgreach could not read any of the {len(graph.units)} unit(s), so there is "
                              f"nothing to classify. First: {first[0]}: {first[1]}", file=sys.stderr)
                    elif seen:
                        print(f"refused: resources are from providers {', '.join(seen)}, and no pack covers them "
                              f"(packs: {packs})", file=sys.stderr)
                    else:
                        print(f"refused: no resource or module source matches a cloud pack ({packs})", file=sys.stderr)
                else:
                    found = ", ".join(f"{k} ({v})" for k, v in votes.most_common())
                    print(f"refused: more than one cloud in this estate: {found}. "
                          "One cloud per diagram in this version; pass --cloud.", file=sys.stderr)
                return 1
    except (read.GraphError, classify.PackError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1

    if graph.level == "unit" and args.level == "resource":
        print("refused: the graph was exported with --units-only; re-export without it for --level resource",
              file=sys.stderr)
        return 1
    level = args.level or ("unit" if graph.input == "live" and len(graph.units) > 1 else "resource")
    if graph.level == "unit":
        level = "unit"

    title = args.title or "Architecture"
    build = selection.build_unit_level if level == "unit" else selection.build_resource_level
    diagram = build(graph, pack, title)
    placed = layout.place(diagram, across=args.landscape)
    xml = emit_drawio.emit(placed)

    out = pathlib.Path(args.out)
    data = xml.encode("utf-8")
    out.write_bytes(data)  # bytes, so the file is identical on every platform (no CRLF)
    if out.read_bytes() != data:
        print(f"error: {out} did not read back as written", file=sys.stderr)
        return 1

    certain = sum(1 for n in diagram.nodes if n.certain)
    print(f"wrote {out.resolve()}: {pack.label}, {level} level, {len(diagram.nodes)} boxes "
          f"({len(diagram.nodes) - certain} not read), {len(diagram.edges)} lines, "
          f"{len(placed.band_boxes)} bands", file=sys.stderr)
    for line in diagram.decisions:
        print(f"  {line}", file=sys.stderr)
    for line in diagram.notes:
        print(f"  note: {line}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
