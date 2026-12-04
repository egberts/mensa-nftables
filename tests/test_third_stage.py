#!/usr/bin/env python3
"""Tests for src/tui/third-stage.py (DESIGN-TUI-3rd-stage.md)."""

from __future__ import annotations

import importlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "tui"))

ts = importlib.import_module("third-stage")  # noqa: E402
_iface = importlib.import_module("interfaces")  # noqa: E402
_identify = importlib.import_module("identify")  # noqa: E402


class TestLayout(unittest.TestCase):
    def test_title(self):
        self.assertEqual(
            ts.HEADER_TITLE, "Mensa Nftables (3rd-stage Topology Assignment)"
        )

    def test_5_column_headers(self):
        self.assertEqual(
            ts.COLUMN_HEADERS,
            ("Topology", "Subtopology", "Zone", "Device", "Assignment"),
        )

    def test_column_widths(self):
        self.assertEqual(
            (ts.COL_TOPOLOGY_WIDTH, ts.COL_SUBTOPOLOGY_WIDTH, ts.COL_RADIO_WIDTH),
            (30, 30, 7),
        )

    def test_zone_max_len(self):
        self.assertEqual(ts.ZONE_MAX_LEN, 14)


class TestPrepare(unittest.TestCase):
    def test_no_rediscovery_uses_shared_inventory(self):
        inv = [
            _iface.InterfaceTopology(name="eth0", kind="ether", stackable=True),
            _iface.InterfaceTopology(name="br0", kind="bridge", stackable=True),
        ]
        s1 = {
            "first_stage_topology": [
                {"kind": "zone", "name": "dmz", "zone": "dmz"},
                {"kind": "device", "name": "eth0", "device": "eth0"},
            ]
        }
        s2 = {
            "topology_groups": [
                {
                    "name": "dmz",
                    "parent_topology": "dmz",
                    "kind": "zone",
                    "assignments": [{"kind": "zone", "name": "x", "zone": "x"}],
                }
            ],
            "eliminated": ["eth0"],
            "remaining": ["br0"],
            "discovered": ["eth0", "br0"],
        }
        st = ts.prepare(s1, s2, discovered_inventory=inv)
        self.assertEqual(set(st.iface_map), {"eth0", "br0"})  # reused; not rediscovered
        self.assertEqual(st.discovered, ["eth0", "br0"])
        self.assertEqual(st.eliminated, ["eth0"])
        self.assertNotIn("eth0", st.remaining)
        # ordering + parent association preserved
        names = [t.name for t in st.topologies]
        self.assertEqual(names, ["dmz", "eth0"])
        subs = st.flat_subtopologies()
        self.assertEqual(len(subs), 1)
        # subtopology = value provided by 4th column from 2nd UX stage, not duplicate of topology
        self.assertEqual(subs[0].name, "x")
        self.assertNotEqual(subs[0].name, subs[0].parent_topology)
        self.assertTrue(any(s.parent_topology for s in subs))

    def test_subtopology_assignments_belong_to_subtopology(self):
        s1 = {"first_stage_topology": [{"kind": "zone", "name": "dmz", "zone": "dmz"}]}
        s2 = {
            "topology_groups": [
                {
                    "name": "net",
                    "parent_topology": "dmz",
                    "kind": "zone",
                    "assignments": [],
                }
            ]
        }
        st = ts.prepare(s1, s2, discovered_inventory=[])
        sub = st.flat_subtopologies()[0]
        self.assertEqual(sub.parent_topology, "dmz")
        self.assertIsInstance(sub.assignments, list)

    def test_col1_col2_rendering_no_keys(self):
        inv = {
            "eth0": _iface.InterfaceTopology(
                name="eth0", kind="ether", operstate="UP", stackable=True
            )
        }
        self.assertEqual(
            ts.render_col1({"kind": "zone", "name": "dmz", "zone": "dmz"}, inv),
            "dmz (zone)",
        )
        out = ts.render_col1({"kind": "device", "name": "eth0", "device": "eth0"}, inv)
        self.assertTrue(out.startswith("eth0 ("))
        self.assertNotIn("status=", out)
        self.assertNotIn("key=", out)
        self.assertIn("ether", out)
        self.assertEqual(
            ts.render_subtopology_col2({"kind": "zone", "name": "x"}, "x"), "x (zone)"
        )
        self.assertEqual(
            ts.render_subtopology_col2({"kind": "device", "name": "eth0"}, "eth0"),
            "eth0",
        )


class TestAssignments(unittest.TestCase):
    def test_insert_and_unassigned(self):
        sub = ts.Subtopology(
            name="s",
            parent_topology="t",
            col2="s",
            assignments=[ts.Assignment(kind=ts.MODE_ZONE, name="a")],
        )
        n = ts._insert_assignment(sub, 0, insert=False)
        self.assertEqual(len(sub.assignments), 2)
        self.assertEqual(n, 1)
        n = ts._insert_assignment(sub, len(sub.assignments) - 1, insert=True)
        self.assertEqual(len(sub.assignments), 3)
        self.assertEqual(sub.assignments[0].name, "a")  # preserved
        d = sub.to_dict()
        self.assertIn("unassigned", d)
        self.assertIn("standalone_zone", d)

    def test_unassigned_subtopology_in_output(self):
        sub = ts.Subtopology(
            name="s", parent_topology="t", col2="s", assignments=[ts.Assignment()]
        )
        self.assertTrue(sub.to_dict()["unassigned"])

    def test_stackable_interfaces_only(self):
        self.assertFalse(_identify.is_stackable({"kind": "zone", "name": "dmz"}))


class TestEligibility(unittest.TestCase):
    def test_remaining_and_eliminated(self):
        eth0 = _iface.InterfaceTopology(name="eth0", kind="ether", stackable=True)
        eth1 = _iface.InterfaceTopology(name="eth1", kind="ether", stackable=True)
        st = ts.ThirdStageState(
            discovered=["eth0", "eth1"],
            remaining=["eth0", "eth1"],
            iface_map={"eth0": eth0, "eth1": eth1},
            topologies=[
                ts.Topology(
                    name="t",
                    col1="t",
                    subtopologies=[
                        ts.Subtopology(
                            name="s",
                            parent_topology="t",
                            col2="s",
                            assignments=[ts.Assignment()],
                        )
                    ],
                )
            ],
        )
        st.eliminate("eth1")
        self.assertNotIn("eth1", st.next_remaining_for_line())
        self.assertIn("eth1", st.eliminated)


if __name__ == "__main__":
    unittest.main()
