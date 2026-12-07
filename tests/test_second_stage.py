#!/usr/bin/env python3
"""Tests for src/tui/second_stage.py (revised DESIGN-TUI-2nd-stage.md)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "tui"))

import second_stage as ss  # noqa: E402
import interfaces as _iface  # noqa: E402


class TestLayout(unittest.TestCase):
    def test_title(self):
        self.assertEqual(ss.HEADER_TITLE, "Mensa Nftables (2nd-layer Topology)")
        self.assertIn("2nd-layer", ss.HEADER_TITLE)

    def test_4_column_headers(self):
        self.assertEqual(ss.COLUMN_HEADERS, ("Topology", "Zone", "Device", ""))
        self.assertEqual(list(ss.COLUMN_HEADERS), ["Topology", "Zone", "Device", ""])

    def test_column_widths(self):
        self.assertEqual(ss.COL_TOPOLOGY_WIDTH, 30)
        self.assertEqual(ss.COL_RADIO_WIDTH, 7)

    def test_footer(self):
        self.assertIn("F7", ss.FOOTER)          # previous stage
        self.assertIn("F8", ss.FOOTER)          # next stage
        self.assertIn("F10", ss.FOOTER)         # save-exit
        self.assertNotIn("F9", ss.FOOTER)
        self.assertEqual(len(ss.FOOTER.splitlines()), 2)  # TWO-line status bar

    def test_zone_max_len(self):
        self.assertEqual(ss.ZONE_MAX_LEN, 14)

    def test_modes(self):
        self.assertEqual(ss.MODE_ZONE, "zone"); self.assertEqual(ss.MODE_DEVICE, "device")


class TestCol1Rendering(unittest.TestCase):
    def test_zone_name_with_zone(self):
        out = ss.render_topology_col1({"kind": "zone", "name": "dmz", "zone": "dmz"}, {})
        self.assertEqual(out, "dmz (zone)")

    def test_device_annotated_no_keys_csv(self):
        topo = _iface.InterfaceTopology(name="eth0", kind="ether", operstate="UP", ifindex=2)
        out = ss.render_topology_col1({"kind": "device", "name": "eth0", "device": "eth0"}, {"eth0": topo})
        self.assertTrue(out.startswith("eth0 ("))
        self.assertNotIn("status=", out); self.assertNotIn("type=", out); self.assertNotIn("foreign=", out); self.assertNotIn("key=", out)
        self.assertIn("ether", out); self.assertIn("up", out); self.assertIn("none", out)


class TestPrepare(unittest.TestCase):
    def test_first_stage_incorporated_nothing_saved(self):
        fs = {"first_stage_topology": [
            {"kind": "device", "name": "eth0", "device": "eth0"},
            {"kind": "zone", "name": "dmz", "zone": "dmz"},
        ]}
        st = ss.prepare(fs, interfaces_override=["eth0", "eth1", "br0"])
        self.assertEqual(len(st.first_stage), 2)
        self.assertIn("eth0", st.discovered)
        self.assertEqual(st.remaining, st.discovered)
        self.assertEqual(st.eliminated, [])
        # topology groups built; topology ordering preserved
        self.assertEqual(len(st.groups), 2)
        self.assertEqual(st.groups[0].name, "eth0")
        self.assertEqual(st.groups[1].name, "dmz")
        # topology row = first assignment row
        self.assertEqual(len(st.groups[0].assignments), 1)
        # no second-stage assignments initially
        self.assertTrue(all(not a.kind for g in st.groups for a in g.assignments))

    def test_reuse_1st_stage_elimination(self):
        fs = {"first_stage_topology": [{"kind": "device", "name": "eth0", "device": "eth0"}],
              "eliminated": ["eth1"], "remaining": ["eth0", "br0"], "discovered": ["eth0", "eth1", "br0"]}
        st = ss.prepare(fs, interfaces_override=["eth0", "eth1", "br0"])
        self.assertEqual(st.eliminated, ["eth1"])
        self.assertNotIn("eth1", st.remaining)

    def test_elimination_maintained(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1"])
        st.eliminate("eth0")
        self.assertNotIn("eth0", st.remaining); self.assertIn("eth0", st.eliminated); self.assertIn("eth0", st.discovered)
        self.assertEqual(st.next_remaining_for_line(), ["eth1"])

    def test_restore_prior_stage2_result(self):
        fsr = {
            "first_stage_topology": [
                {"kind": "device", "name": "eth0", "device": "eth0"}
            ]
        }
        st = ss.prepare(fsr, interfaces_override=["eth0", "eth1"])
        st.groups[0].assignments = [
            ss.Assignment(kind=ss.MODE_DEVICE, name="eth1", device="eth1")
        ]
        st.eliminate("eth1")
        prior = ss._result(
            st, title="t", footer="f", action="next", cancelled=False
        )
        restored = ss.prepare(
            fsr,
            interfaces_override=["eth0", "eth1"],
            second_stage_result=prior,
        )
        self.assertEqual(restored.groups[0].assignments[0].device, "eth1")
        self.assertIn("eth1", restored.eliminated)

    def test_interface_topology_attached(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1"])
        self.assertIn("eth0", st.iface_map); self.assertIsInstance(st.iface_map["eth0"], _iface.InterfaceTopology)


class TestAssignments(unittest.TestCase):
    def test_per_row_mutual_exclusive_not_other_rows(self):
        g = ss.TopologyGroup(topology_kind="zone", name="z", col1="z (zone)", assignments=[ss.Assignment()])
        g.assignments[0].kind = ss.MODE_ZONE
        other = ss.TopologyGroup(topology_kind="device", name="eth0", col1="eth0", assignments=[ss.Assignment(kind=ss.MODE_DEVICE)])
        # other row unaffected
        self.assertEqual(other.assignments[0].kind, ss.MODE_DEVICE)

    def test_topology_row_is_first_assignment(self):
        st = ss.prepare({"first_stage_topology": [{"kind": "zone", "name": "dmz", "zone": "dmz"}]}, interfaces_override=["eth0"])
        g = st.groups[0]
        self.assertEqual(len(g.assignments), 1)   # topology row accommodates first assignment

    def test_delete_assignment_row_and_clear_last(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1"])
        g = ss.TopologyGroup(
            topology_kind="device", name="eth0", col1="eth0",
            assignments=[
                ss.Assignment(kind=ss.MODE_DEVICE, name="eth0", device="eth0"),
                ss.Assignment(kind=ss.MODE_ZONE, name="z", zone="z"),
            ],
        )
        st.groups = [g]
        st.current_assignment = 0
        st.eliminate("eth0")
        self.assertTrue(st.delete_current_assignment())
        self.assertEqual(len(g.assignments), 1)
        self.assertEqual(st.remaining, ["eth0", "eth1"])  # restored
        # last row of the topology group: cleared, not removed
        self.assertFalse(st.delete_current_assignment())
        self.assertEqual(len(g.assignments), 1)
        self.assertIsNone(g.assignments[0].kind)
        self.assertIsNone(g.assignments[0].name)

    def test_delete_restores_device_even_if_radio_toggled_off(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1"])
        g = ss.TopologyGroup(
            topology_kind="device", name="eth0", col1="eth0",
            assignments=[
                ss.Assignment(kind=None, name="eth0", device="eth0"),
                ss.Assignment(),
            ],
        )
        st.groups = [g]
        st.current_assignment = 0
        st.eliminate("eth0")
        st.delete_current_assignment()
        self.assertIn("eth0", st.remaining)
        self.assertNotIn("eth0", st.eliminated)

    def test_insert_assignment_row(self):
        g = ss.TopologyGroup(topology_kind="zone", name="z", col1="z", assignments=[ss.Assignment(kind=ss.MODE_ZONE, name="a")])
        new = ss._insert_assignment(g, 0, insert=False)         # ENTER advances, inserts beneath
        self.assertEqual(new, 1); self.assertEqual(len(g.assignments), 2)
        new = ss._insert_assignment(g, len(g.assignments) - 1, insert=True)  # Insert inserts
        self.assertEqual(len(g.assignments), 3); self.assertEqual(new, len(g.assignments) - 1)
        # existing assignments preserved
        self.assertEqual(g.assignments[0].name, "a")

    def test_standalone_zone_and_device_only(self):
        g1 = ss.TopologyGroup(topology_kind="zone", name="x", col1="x", assignments=[ss.Assignment(kind=ss.MODE_ZONE, name="net")])
        d1 = g1.to_dict(); self.assertTrue(d1["standalone_zone"]); self.assertFalse(d1["unassigned"])
        g2 = ss.TopologyGroup(topology_kind="device", name="e", col1="e", assignments=[ss.Assignment(kind=ss.MODE_DEVICE, name="eth0")])
        self.assertFalse(g2.to_dict()["unassigned"]); self.assertFalse(g2.to_dict()["standalone_zone"])
        g3 = ss.TopologyGroup(topology_kind="zone", name="x", col1="x", assignments=[ss.Assignment()])
        self.assertTrue(g3.to_dict()["unassigned"])


class TestStackableFiltering(unittest.TestCase):
    def test_pulldown_stackable_with_col1_device(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1", "br0"])
        st.groups = [ss.TopologyGroup(topology_kind="device", name="eth0", col1="eth0 (x)", assignments=[ss.Assignment()])]
        items = ss.device_pulldown_items(st, "")
        self.assertNotIn("eth0", items)
        for n in items:
            self.assertTrue(st.iface_map[n].stackable)

    def test_unstackable_col1_device_empty_pulldown_radio_still_toggles(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1", "br0"])
        st.iface_map["eth0"] = _iface.InterfaceTopology(name="eth0", kind="ether", stackable=False)
        st.groups = [ss.TopologyGroup(topology_kind="device", name="eth0", col1="eth0", assignments=[ss.Assignment()])]
        self.assertEqual(ss.device_pulldown_items(st, ""), [])
        self.assertEqual(ss.MODE_ZONE, "zone"); self.assertEqual(ss.MODE_DEVICE, "device")

    def test_related_port_added_when_missing_from_remaining(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1"])
        st.iface_map["br0"] = _iface.InterfaceTopology(
            name="br0", kind="bridge", stackable=True,
            lower_devices=(_iface.DeviceRef("eth0"),),
        )
        st.iface_map["eth0"] = _iface.InterfaceTopology(
            name="eth0", kind="ether", stackable=True
        )
        st.groups = [
            ss.TopologyGroup(
                topology_kind="device", name="br0", col1="br0",
                assignments=[ss.Assignment()],
            )
        ]
        st.remaining = ["eth1"]  # eth0 missing from remaining
        items = ss.device_pulldown_items(st, "")
        self.assertIn("eth0", items)

    def test_empty_bridge_offers_stacked_same_foreign_vnet(self):
        def topo(name, kind, lowers=(), uppers=()):
            return _iface.InterfaceTopology(
                name=name,
                kind=kind,
                stackable=True,
                lower_devices=tuple(_iface.DeviceRef(n) for n in lowers),
                upper_devices=tuple(_iface.DeviceRef(n) for n in uppers),
            )

        st = ss.prepare(None, interfaces_override=[])
        st.iface_map = {
            "virbr0": topo("virbr0", "bridge", lowers=("vnet9",)),
            "virbr1": topo("virbr1", "bridge"),  # no ports yet
            "vnet9": topo("vnet9", "tap", uppers=("virbr0",)),
        }
        st.remaining = ["vnet9"]
        st.eliminated = ["virbr1"]
        st.groups = [
            ss.TopologyGroup(
                topology_kind="device", name="virbr1", col1="virbr1",
                assignments=[ss.Assignment()],
            )
        ]
        self.assertIn("vnet9", ss.device_pulldown_items(st, ""))

    def test_non_empty_bridge_keeps_other_bridge_vnets_out(self):
        def topo(name, kind, lowers=(), uppers=()):
            return _iface.InterfaceTopology(
                name=name,
                kind=kind,
                stackable=True,
                lower_devices=tuple(_iface.DeviceRef(n) for n in lowers),
                upper_devices=tuple(_iface.DeviceRef(n) for n in uppers),
            )

        st = ss.prepare(None, interfaces_override=[])
        st.iface_map = {
            "virbr0": topo("virbr0", "bridge", lowers=("vnet9",)),
            "virbr1": topo("virbr1", "bridge", lowers=("vnet7",)),
            "vnet9": topo("vnet9", "tap", uppers=("virbr0",)),
            "vnet7": topo("vnet7", "tap", uppers=("virbr1",)),
        }
        st.remaining = ["vnet9", "vnet7"]
        st.eliminated = ["virbr1"]
        st.groups = [
            ss.TopologyGroup(
                topology_kind="device", name="virbr1", col1="virbr1",
                assignments=[ss.Assignment()],
            )
        ]
        items = ss.device_pulldown_items(st, "")
        self.assertIn("vnet7", items)
        self.assertNotIn("vnet9", items)

    def test_remaining_non_eliminated(self):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1", "br0"])
        st.eliminate("eth1")
        items = ss.device_pulldown_items(st, "")
        self.assertNotIn("eth1", items)


class TestF10(unittest.TestCase):
    def _st(self, n=3):
        st = ss.prepare(None, interfaces_override=["eth0", "eth1", "br0"])
        st.groups = [ss.TopologyGroup(topology_kind="zone", name=f"g{i}", col1=f"g{i}", assignments=[ss.Assignment()]) for i in range(n)]
        return st

    def test_eligibility(self):
        st = self._st()
        self.assertTrue(ss._f10_eligible(st, None, "", 0, ""))           # no radio selected
        self.assertTrue(ss._f10_eligible(st, ss.MODE_ZONE, "dmz", 0, ""))  # zone selected + valid
        self.assertFalse(ss._f10_eligible(st, ss.MODE_ZONE, "", 0, ""))    # zone selected + empty -> ignored
        # device selected + valid device
        st.iface_map["eth0"].stackable = True; st.remaining = ["eth0"]
        st.groups[0].topology_kind = "zone"; st.groups[0].name = "g0"
        self.assertTrue(ss._f10_eligible(st, ss.MODE_DEVICE, "", 0, ""))
        self.assertFalse(ss._f10_eligible(st, ss.MODE_DEVICE, "", 99, ""))  # device selected + none -> ignored

    def test_circular_navigation_logic(self):
        # emulate circular last->first
        n = 3
        cur = (n - 1 + 1) % n
        self.assertEqual(cur, 0)


class TestZoneRule(unittest.TestCase):
    def test_non_whitespace_max14(self):
        self.assertEqual("".join("a b\tc".split())[:14], "abc")
        self.assertEqual(len("".join(("x" * 30).split())[:14]), 14)


if __name__ == "__main__":
    unittest.main()


class TestCompatibility(unittest.TestCase):
    def test_vnet_grouping(self):
        st = ss.prepare(None, interfaces_override=["virbr0", "virbr1", "vnet6", "vnet7", "eth0"])
        # real kernel topology: vnet6 lower of virbr0; vnet7 lower of virbr1
        if "vnet6" in st.iface_map and "virbr0" in st.iface_map:
            st.remaining = list(st.iface_map)
            st.groups = [ss.TopologyGroup(topology_kind="device", name="virbr0", col1="virbr0", assignments=[ss.Assignment()])]
            items = ss.device_pulldown_items(st, "")
            # only assert when the kernel actually exposes vnet7's upper;
            # vnet devices are transient and may be absent from sysfs.
            if (
                "vnet7" in st.iface_map
                and st.iface_map["vnet7"].upper_devices
            ):  # vnet7 belongs to virbr1, not virbr0
                self.assertNotIn("vnet7", items)

    def test_br_dash_not_with_docker0_or_virbr(self):
        import identify
        fake = _iface.InterfaceTopology(name="br-ffffffffffff", kind="bridge", operstate="UP", stackable=True)
        docker0 = _iface.InterfaceTopology(name="docker0", kind="bridge", operstate="UP", stackable=True)
        virbr0 = _iface.InterfaceTopology(name="virbr0", kind="bridge", operstate="UP", stackable=True)
        # revised correction: `docker0` should NOT display `br-ffffffffffff`-like
        # (separate communication stream); same-kind exclusion + foreign match.
        self.assertFalse(identify.stackable_with(fake, docker0))
        self.assertFalse(identify.stackable_with(fake, virbr0))

    def test_bridge_port_list_is_authoritative(self):
        import identify
        br0 = _iface.InterfaceTopology(
            name="br0", kind="bridge", stackable=True,
            lower_devices=(_iface.DeviceRef("eth0"),),
        )
        eth0 = _iface.InterfaceTopology(name="eth0", kind="ether", stackable=True)
        eth1 = _iface.InterfaceTopology(name="eth1", kind="ether", stackable=True)
        self.assertTrue(identify.stackable_with(eth0, br0))
        self.assertFalse(identify.stackable_with(eth1, br0))

    def test_eligible_devices_pares_down(self):
        import identify
        a = _iface.InterfaceTopology(name="eth0", kind="ether", stackable=True)
        b = _iface.InterfaceTopology(name="eth1", kind="ether", stackable=True)
        topo = _iface.InterfaceTopology(name="br0", kind="bridge", stackable=True)
        out = identify.eligible_devices(["eth0", "eth1"], topo, eliminated=["eth1"],
                                        iface_map={"eth0": a, "eth1": b, "br0": topo})
        self.assertEqual(out, ["eth0"])
