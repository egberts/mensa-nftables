#!/usr/bin/env python3
"""Tests for src/tui/compilation.py (directed-graph tree printer)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "tui"))

import compilation as comp  # noqa: E402


class TestCompilation(unittest.TestCase):
    def test_blank_entry(self):
        self.assertTrue(
            comp.is_blank_entry(
                {"device": None, "kind": None, "name": None, "type": None, "zone": None}
            )
        )
        self.assertFalse(comp.is_blank_entry({"kind": "zone", "name": "z"}))

    def test_graph_of_full_result(self):
        graph = {"nodes": [], "edges": []}
        self.assertIs(
            comp.graph_of({"directed_graph_tree": graph, "count": 0}), graph
        )
        self.assertIs(comp.graph_of(graph), graph)

    def test_tree_print_skips_blank_and_undefined(self):
        graph = {
            "nodes": [
                {"id": "topology:t", "kind": "topology", "name": "t"},
                {"id": "subtopology:s", "kind": "subtopology", "name": "s"},
                {
                    "id": "assignment:z",
                    "kind": "assignment",
                    "name": "z",
                    "assignment_type": "zone",
                },
                {"id": "interface:eth0", "kind": "interface", "name": "eth0"},
                {
                    "id": "assignment:blank",
                    "kind": None,
                    "name": None,
                    "type": None,
                    "zone": None,
                    "device": None,
                },
            ],
            "edges": [
                {"from": "topology:t", "to": "subtopology:s"},
                {"from": "subtopology:s", "to": "assignment:z"},
                {"from": "assignment:z", "to": "interface:eth0"},
                {"from": "subtopology:s", "to": "assignment:blank"},
                {"from": "subtopology:s", "to": "missing:node"},
            ],
            "roots": ["topology:t"],
        }
        out = comp.format_directed_graph_tree(graph)
        self.assertIn("topology/t", out)
        self.assertIn("*-> zone/z", out)
        self.assertIn("*-> device/eth0", out)
        self.assertNotIn("None", out)
        self.assertNotIn("blank", out)
        self.assertNotIn("missing", out)


if __name__ == "__main__":
    unittest.main()
