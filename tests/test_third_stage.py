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

    def test_two_line_status_bar(self):
        self.assertEqual(len(ts.FOOTER.splitlines()), 2)
        line1, line2 = ts._first.footer_lines(ts.FOOTER)
        self.assertIn("F3", line1)
        self.assertIn("F5", line1)
        self.assertIn("F7", line1)
        self.assertIn("F10", line2)
        self.assertNotIn("F9", ts.FOOTER)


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

    def test_every_stage2_assignment_becomes_subtopology(self):
        s1 = {
            "first_stage_topology": [
                {"kind": "zone", "name": "HOMENET", "zone": "HOMENET"}
            ]
        }
        s2 = {
            "topology_groups": [
                {
                    "name": "HOMENET",
                    "parent_topology": "HOMENET",
                    "topology_kind": "zone",
                    "assignments": [
                        {"kind": "device", "name": "eth0", "device": "eth0"},
                        {"kind": "device", "name": "virbr1", "device": "virbr1"},
                        {"kind": "device", "name": "wlan0", "device": "wlan0"},
                    ],
                }
            ]
        }
        st = ts.prepare(s1, s2, discovered_inventory=[])
        subs = st.topologies[0].subtopologies
        self.assertEqual([s.name for s in subs], ["eth0", "virbr1", "wlan0"])
        # Device subtopologies are not tagged "(zone)".
        self.assertEqual([s.col2 for s in subs], ["eth0", "virbr1", "wlan0"])

    def test_restore_prior_stage3_result(self):
        sub = ts.Subtopology(
            name="s", parent_topology="t", col2="s", assignments=[]
        )
        st = ts.ThirdStageState(
            discovered=["eth0"],
            remaining=["eth0"],
            topologies=[ts.Topology(name="t", col1="t", subtopologies=[sub])],
        )
        sub.assignments = [
            ts.Assignment(kind=ts.MODE_ZONE, name="z", zone="z")
        ]
        prior = ts._result(
            st, title="t", footer="f", action="next", cancelled=False
        )
        restored = ts.prepare(
            {"first_stage_topology": [{"kind": "zone", "name": "t", "zone": "t"}]},
            {
                "topology_groups": [
                    {
                        "name": "t",
                        "parent_topology": "t",
                        "assignments": [
                            {"kind": "zone", "name": "s", "zone": "s"}
                        ],
                    }
                ]
            },
            discovered_inventory=[_iface.InterfaceTopology(name="eth0")],
            third_stage_result=prior,
        )
        sub_restored = restored.topologies[0].subtopologies[0]
        self.assertEqual(sub_restored.name, "s")
        self.assertEqual(sub_restored.assignments[0].name, "z")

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
        # assignment kind wins over the parent topology kind: a Device
        # assignment under a Zone topology is NOT tagged "(zone)".
        self.assertEqual(
            ts.render_subtopology_col2(
                {
                    "topology_kind": "zone",
                    "assignments": [
                        {"kind": "device", "name": "eth0", "device": "eth0"}
                    ],
                },
                "eth0",
            ),
            "eth0",
        )
        self.assertEqual(
            ts.render_subtopology_col2(
                {
                    "topology_kind": "device",
                    "assignments": [{"kind": "zone", "name": "dmz", "zone": "dmz"}],
                },
                "dmz",
            ),
            "dmz (zone)",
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

    def test_delete_assignment_row_and_clear_last(self):
        sub = ts.Subtopology(
            name="s", parent_topology="t", col2="s",
            assignments=[
                ts.Assignment(kind=ts.MODE_DEVICE, name="eth0", device="eth0"),
                ts.Assignment(kind=ts.MODE_ZONE, name="z", zone="z"),
            ],
        )
        st = ts.ThirdStageState(
            discovered=["eth0"],
            remaining=[],
            eliminated=["eth0"],
            iface_map={"eth0": _iface.InterfaceTopology(name="eth0")},
            topologies=[ts.Topology(name="t", col1="t", subtopologies=[sub])],
        )
        self.assertTrue(st.delete_current_assignment())
        self.assertEqual(len(sub.assignments), 1)
        self.assertEqual(st.remaining, ["eth0"])  # restored
        # last row of the subtopology: cleared, not removed
        self.assertFalse(st.delete_current_assignment())
        self.assertEqual(len(sub.assignments), 1)
        self.assertIsNone(sub.assignments[0].kind)
        self.assertIsNone(sub.assignments[0].name)

    def test_delete_restores_device_even_if_radio_toggled_off(self):
        sub = ts.Subtopology(
            name="s", parent_topology="t", col2="s",
            assignments=[
                ts.Assignment(kind=None, name="eth0", device="eth0"),
                ts.Assignment(),
            ],
        )
        st = ts.ThirdStageState(
            discovered=["eth0"],
            remaining=[],
            eliminated=["eth0"],
            iface_map={"eth0": _iface.InterfaceTopology(name="eth0")},
            topologies=[ts.Topology(name="t", col1="t", subtopologies=[sub])],
        )
        st.delete_current_assignment()
        self.assertIn("eth0", st.remaining)
        self.assertNotIn("eth0", st.eliminated)

    def test_unassigned_subtopology_in_output(self):
        sub = ts.Subtopology(
            name="s", parent_topology="t", col2="s", assignments=[ts.Assignment()]
        )
        self.assertTrue(sub.to_dict()["unassigned"])

    def test_stackable_interfaces_only(self):
        self.assertFalse(_identify.is_stackable({"kind": "zone", "name": "dmz"}))


class _FakeWin:
    """Minimal curses window for layout tests."""

    def __init__(self, h=24, w=120):
        self.h, self.w = h, w
        self.text: dict[tuple[int, int], str] = {}

    def getmaxyx(self):
        return self.h, self.w

    def erase(self):
        self.text.clear()

    def refresh(self):
        pass

    def addnstr(self, y, x, text, n, attr=0):
        if 0 <= y < self.h and 0 <= x < self.w:
            self.text[(y, x)] = str(text)[:n]


class TestMultipleAssignments(unittest.TestCase):
    def _sub(self, name, n):
        return ts.Subtopology(
            name=name,
            parent_topology="t",
            col2=name,
            assignments=[ts.Assignment(kind=ts.MODE_ZONE, name=f"{name}{i}") for i in range(n)],
        )

    def test_draw_assignments_returns_all_rows(self):
        sub = self._sub("s", 3)
        st = ts.ThirdStageState()
        win = _FakeWin()
        used = ts._draw_assignments(win, 3, 10, 17, 24, sub, True, st, None, 2, "", 24)
        self.assertEqual(used, 3)
        self.assertEqual(win.text[(3, 24)], "s0")
        self.assertEqual(win.text[(4, 24)], "s1")
        self.assertEqual(win.text[(5, 24)], "s2")

    def test_next_subtopology_pushed_below_assignment_rows(self):
        st = ts.ThirdStageState(
            topologies=[
                ts.Topology(
                    name="t",
                    col1="t",
                    subtopologies=[self._sub("s1", 3), self._sub("s2", 1)],
                )
            ]
        )
        win = _FakeWin()
        ts._draw(
            win,
            title="t",
            footer="f",
            state=st,
            mode=None,
            col=2,
            zone_text="",
            device_index=0,
            top=0,
            search="",
            status="",
        )
        s1_y = next(y for (y, x), txt in win.text.items() if x == 32 and txt == "s1")
        s2_y = next(y for (y, x), txt in win.text.items() if x == 32 and txt == "s2")
        self.assertEqual(s2_y, s1_y + 3)  # 3 assignment rows of s1


class TestSubtopologyDeviceEligibility(unittest.TestCase):
    def _topo(self, name, kind, lowers=(), uppers=()):
        return _iface.InterfaceTopology(
            name=name,
            kind=kind,
            stackable=True,
            lower_devices=tuple(_iface.DeviceRef(n) for n in lowers),
            upper_devices=tuple(_iface.DeviceRef(n) for n in uppers),
        )

    def test_related_interfaces_added_when_missing_from_remaining(self):
        inv = {
            "virbr0": self._topo("virbr0", "bridge", lowers=("vnet6",)),
            "vnet6": self._topo("vnet6", "ether", uppers=("virbr0",)),
            "eth0": self._topo("eth0", "ether"),
        }
        sub = ts.Subtopology(
            name="virbr0",
            parent_topology="t",
            col2="virbr0",
            source={
                "_stage2_assignment": {
                    "kind": "device",
                    "name": "virbr0",
                    "device": "virbr0",
                }
            },
            assignments=[ts.Assignment()],
        )
        st = ts.ThirdStageState(
            discovered=list(inv),
            remaining=["eth0"],  # vnet6 missing from the remaining list
            iface_map=inv,
            topologies=[ts.Topology(name="t", col1="t", subtopologies=[sub])],
        )
        items = ts.device_pulldown_items(st, "")
        self.assertIn("vnet6", items)

    def test_vnet_only_under_its_virbr(self):
        inv = {
            "virbr0": self._topo("virbr0", "bridge", lowers=("vnet6",)),
            "virbr1": self._topo("virbr1", "bridge", lowers=("vnet7",)),
            "vnet6": self._topo("vnet6", "ether", uppers=("virbr0",)),
            "vnet7": self._topo("vnet7", "ether", uppers=("virbr1",)),
            "eth0": self._topo("eth0", "ether"),
        }
        sub = ts.Subtopology(
            name="virbr0",
            parent_topology="t",
            col2="virbr0",
            source={
                "_stage2_assignment": {
                    "kind": "device",
                    "name": "virbr0",
                    "device": "virbr0",
                }
            },
            assignments=[ts.Assignment()],
        )
        st = ts.ThirdStageState(
            discovered=list(inv),
            remaining=list(inv),
            iface_map=inv,
            topologies=[ts.Topology(name="t", col1="t", subtopologies=[sub])],
        )
        items = ts.device_pulldown_items(st, "")
        self.assertIn("vnet6", items)
        self.assertNotIn("vnet7", items)
        self.assertNotIn("eth0", items)  # not a port of virbr0


class TestDirectedGraphCleanup(unittest.TestCase):
    def test_blank_entries(self):
        self.assertTrue(
            ts.is_blank_graph_entry(
                {"device": None, "kind": None, "name": None, "type": None, "zone": None}
            )
        )
        self.assertFalse(ts.is_blank_graph_entry({"kind": "zone", "name": "z"}))

    def test_blank_rows_and_undefined_edges_removed(self):
        sub = ts.Subtopology(
            name="s",
            parent_topology="t",
            col2="s",
            assignments=[
                ts.Assignment(),  # blank row
                ts.Assignment(kind=ts.MODE_ZONE, name="z", zone="z"),
            ],
        )
        st = ts.ThirdStageState(iface_map={})
        topologies = [
            ts.Topology(name="t", col1="t", subtopologies=[sub]).to_dict()
        ]
        graph = ts._build_directed_graph(
            st,
            topologies,
            [sub.to_dict()],
            [a.to_dict() for a in sub.assignments if a.kind],
        )
        ids = {n["id"] for n in graph["nodes"]}
        self.assertNotIn("assignment:None", ids)
        for node in graph["nodes"]:
            self.assertFalse(ts.is_blank_graph_entry(node))
        for edge in graph["edges"]:
            self.assertIn(edge["from"], ids)
            self.assertIn(edge["to"], ids)

    def test_device_refs_produce_stacking_edges(self):
        st = ts.ThirdStageState(
            iface_map={
                "eth0": _iface.InterfaceTopology(
                    name="eth0", upper_devices=(_iface.DeviceRef("br0"),)
                ),
                "br0": _iface.InterfaceTopology(
                    name="br0", lower_devices=(_iface.DeviceRef("eth0"),)
                ),
            }
        )
        graph = ts._build_directed_graph(st, [], [], [])
        stacking = {
            (e["from"], e["to"])
            for e in graph["edges"]
            if e["type"] == "lower->upper"
        }
        self.assertIn(("interface:eth0", "interface:br0"), stacking)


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
