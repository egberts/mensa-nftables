#!/usr/bin/env python3
"""Compile and print the stage-3 directed graph tree.

The graph is the `directed_graph` / `directed_graph_tree` JSON produced by
`src/tui/third-stage.py`. Nodes are printed as `kind/name` (assignments and
interfaces use the basic `zone/...` or `device/...` form), connected with
`*->` arrows:

    zone/HOMENET
      *-> device/eth0
      *-> device/virbr1
        *-> device/vnet6

Blank entries (all of `device`, `kind`, `name`, `type`, `zone` null/empty)
and edges to undefined nodes are ignored.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Mapping, TextIO

#: fields that make an entry meaningful; all-null means blank.
BLANK_FIELDS = ("device", "kind", "name", "type", "zone")


def is_blank_entry(entry: Mapping[str, Any]) -> bool:
    """True when device/kind/name/type/zone are all null/empty."""
    return all(entry.get(f) in (None, "") for f in BLANK_FIELDS)


def graph_of(result: Mapping[str, Any]) -> Mapping[str, Any]:
    """Accept a full stage-3 result or the graph itself."""
    if not isinstance(result, Mapping):
        return {}
    if "nodes" in result:
        return result
    return (
        result.get("directed_graph_tree")
        or result.get("directed_graph")
        or {}
    )


def node_label(node: Mapping[str, Any]) -> str:
    """Basic `zone/name` or `device/name` label."""
    kind = str(node.get("kind") or "?")
    if kind == "assignment":
        kind = str(node.get("assignment_type") or "assignment")
    elif kind == "interface":
        kind = "device"
    name = (
        node.get("name") or node.get("zone") or node.get("device") or "?"
    )
    return f"{kind}/{name}"


def format_directed_graph_tree(
    graph: Mapping[str, Any], *, arrow: str = "*->"
) -> str:
    """Render the directed graph as an indented tree."""
    nodes = {
        n.get("id"): n
        for n in graph.get("nodes", [])
        if isinstance(n, Mapping)
        and n.get("id")
        and not is_blank_entry(n)
    }
    children: dict[Any, list[Any]] = {}
    incoming: set[Any] = set()
    for edge in graph.get("edges", []):
        if not isinstance(edge, Mapping):
            continue
        src, dst = edge.get("from"), edge.get("to")
        if src in nodes and dst in nodes:
            children.setdefault(src, []).append(dst)
            incoming.add(dst)

    roots = [
        r for r in graph.get("roots", []) if r in nodes and r not in incoming
    ]
    roots += [nid for nid in nodes if nid not in incoming and nid not in roots]

    lines: list[str] = []
    seen: set[Any] = set()

    def walk(nid: Any, depth: int) -> None:
        if nid in seen or nid not in nodes:
            return
        seen.add(nid)
        node = nodes[nid]
        label = node_label(node)
        lines.append(label if depth == 0 else f"{'  ' * depth}{arrow} {label}")
        for child in children.get(nid, []):
            walk(child, depth + 1)

    for root in roots:
        walk(root, 0)
    # disconnected/cyclic leftovers
    for nid in nodes:
        walk(nid, 0)
    return "\n".join(lines)


def print_directed_graph_tree(
    graph: Mapping[str, Any],
    *,
    file: TextIO | None = None,
    arrow: str = "*->",
) -> None:
    """Print the directed graph tree to `file` (default stdout)."""
    print(
        format_directed_graph_tree(graph, arrow=arrow),
        file=file or sys.stdout,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="compilation",
        description="Print the stage-3 directed graph tree.",
    )
    parser.add_argument(
        "json_file",
        nargs="?",
        help="stage-3 JSON result file (default: stdin)",
    )
    parser.add_argument("--arrow", default="*->")
    args = parser.parse_args(argv)
    if args.json_file:
        with open(args.json_file, encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = json.load(sys.stdin)
    print_directed_graph_tree(graph_of(data), arrow=args.arrow)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
