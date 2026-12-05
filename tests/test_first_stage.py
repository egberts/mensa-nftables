#!/usr/bin/env python3
"""Tests for src/tui/first_stage.py (revised DESIGN-TUI first-stage)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "tui"))

import first_stage as fs  # noqa: E402


class TestLayout(unittest.TestCase):
    def test_title_centered_mensa_nftables(self):
        self.assertEqual(fs.HEADER_TITLE, "Mensa Nftables")
        self.assertEqual(fs.HEADER, "Mensa Nftables")
        self.assertEqual(fs.APP_TITLE, "Mensa Nftables")

    def test_3_column_headers(self):
        self.assertEqual(fs.COLUMN_HEADERS, ("Zone", "Device", ""))
        self.assertEqual(list(fs.COLUMN_HEADERS), ["Zone", "Device", ""])

    def test_header_footer(self):
        self.assertIn("Mensa Nftables", fs.HEADER_TITLE)
        self.assertIn("F8", fs.FOOTER)          # next stage
        self.assertIn("F10", fs.FOOTER)         # save-exit
        self.assertNotIn("F9", fs.FOOTER)
        self.assertEqual(len(fs.FOOTER.splitlines()), 2)  # TWO-line status bar
        line1, line2 = fs.footer_lines(fs.FOOTER)
        self.assertIn("Del", line1)
        self.assertIn("F8", line2)

    def test_zone_max_len_14(self):
        self.assertEqual(fs.ZONE_MAX_LEN, 14)

    def test_modes(self):
        self.assertEqual(fs.MODE_ZONE, "zone")
        self.assertEqual(fs.MODE_DEVICE, "device")

    def test_f10_keycode(self):
        self.assertEqual(fs._KEY_F10_ALT, 1237)

    def test_dialog_preferred(self):
        # 'dialog' is the preferred framework; reported in output config.
        # (module-level sanity; no curses needed)
        self.assertTrue(hasattr(fs, "first_stage"))


class TestZoneRule(unittest.TestCase):
    def test_non_whitespace_max14(self):
        self.assertEqual(fs.sanitize_zone("my zone"), "myzone")
        self.assertEqual(fs.sanitize_zone("a b\tc\nd"), "abcd")
        self.assertEqual(len(fs.sanitize_zone("x" * 100)), 14)
        self.assertEqual(fs.sanitize_zone("0123456789ABCDEF"), "0123456789ABCD")
        self.assertEqual(fs.sanitize_zone("\t\n\r "), "")

    def test_zone_is_valid(self):
        self.assertTrue(fs.zone_is_valid("dmz"))
        self.assertTrue(fs.zone_is_valid("x" * 14))
        self.assertFalse(fs.zone_is_valid("x" * 15))
        self.assertFalse(fs.zone_is_valid("has space"))
        self.assertFalse(fs.zone_is_valid(""))
        self.assertFalse(fs.zone_is_valid("   "))


class TestPreparationElimination(unittest.TestCase):
    def test_discovery_and_separate_elimination_list(self):
        st = fs.prepare(override=["eth0", "eth1", "br0", "wlo1"])
        self.assertEqual(st.discovered, ["eth0", "eth1", "br0", "wlo1"])
        self.assertEqual(st.remaining, st.discovered)  # separate copy
        self.assertEqual(st.eliminated, [])
        self.assertIsNot(st.remaining, st.discovered)

    def test_real_discovery(self):
        st = fs.prepare(timeout=5.0)  # `ip link list`, read-only
        self.assertIsInstance(st.discovered, list)
        self.assertEqual(st.remaining, st.discovered)

    def test_eliminate_after_enter_device(self):
        st = fs.prepare(override=["eth0", "eth1", "br0"])
        st.eliminate("eth1")
        self.assertNotIn("eth1", st.remaining)
        self.assertIn("eth1", st.eliminated)
        self.assertIn("eth1", st.discovered)  # original discovered list intact
        self.assertEqual(st.next_remaining_for_line(), ["eth0", "br0"])
        # nth line pulldown shows non-eliminated remaining
        st.eliminate("eth0")
        self.assertEqual(st.next_remaining_for_line(), ["br0"])

    def test_restore_prior_result(self):
        st = fs.prepare(override=["eth0", "eth1"])
        st.lines.append(fs.TopologyLine(mode="device", name="eth1", device="eth1"))
        st.eliminate("eth1")
        prior = {
            "discovered": st.discovered,
            "remaining": st.remaining,
            "eliminated": st.eliminated,
            "first_stage_topology": [ln.to_dict() for ln in st.lines],
        }
        restored = fs.prepare(
            override=["eth0", "eth1"], first_stage_result=prior
        )
        self.assertEqual(restored.remaining, ["eth0"])
        self.assertEqual(restored.eliminated, ["eth1"])
        self.assertEqual([ln.name for ln in restored.lines], ["eth1"])

    def test_delete_last_line_restores_device(self):
        st = fs.prepare(override=["eth0", "eth1"])
        st.lines.append(fs.TopologyLine(mode="device", name="eth1", device="eth1"))
        st.eliminate("eth1")
        removed = st.delete_last_line()
        self.assertEqual(removed.name, "eth1")
        self.assertEqual(st.remaining, ["eth0", "eth1"])
        self.assertEqual(st.eliminated, [])
        self.assertIsNone(st.delete_last_line())

    def test_eliminate_idempotent(self):
        st = fs.prepare(override=["eth0", "eth1"])
        st.eliminate("eth0")
        st.eliminate("eth0")
        self.assertEqual(st.remaining, ["eth1"])
        self.assertEqual(st.eliminated, ["eth0"])


class TestTopologyLine(unittest.TestCase):
    def test_zone_line(self):
        ln = fs.TopologyLine(mode="zone", name="dmz", zone="dmz", user_defined=True)
        d = ln.to_dict()
        self.assertEqual(d["kind"], "zone")
        self.assertEqual(d["name"], "dmz")
        self.assertEqual(d["zone"], "dmz")
        self.assertIsNone(d["device"])
        self.assertEqual(
            d["column_headers"] if "column_headers" in d else d["layout"], "3-column"
        )
        self.assertEqual(d["column1"], "Zone")
        self.assertEqual(d["column2"], "Device")
        self.assertEqual(d["column3"], "dmz")

    def test_device_line(self):
        ln = fs.TopologyLine(mode="device", name="eth1", device="eth1")
        d = ln.to_dict()
        self.assertEqual(d["kind"], "device")
        self.assertEqual(d["device"], "eth1")
        self.assertIsNone(d["zone"])


class TestFiltering(unittest.TestCase):
    def test_filter_devices(self):
        ifaces = [
            fs.Interface(name="eth0", kind="ether"),
            fs.Interface(name="br0", kind="bridge"),
        ]
        names = ["eth0", "br0"]
        self.assertEqual(fs._filter_devices(names, "", ifaces), names)
        self.assertEqual(fs._filter_devices(names, "eth", ifaces), ["eth0"])
        self.assertEqual(
            fs._filter_devices(names, "bridge", ifaces), ["br0"]
        )  # matches label

    def test_jsonable(self):
        out = fs._jsonable({"a": (1, 2), "b": object()})
        self.assertEqual(out["a"], [1, 2])
        self.assertIsInstance(out["b"], str)


if __name__ == "__main__":
    unittest.main()


class TestInterfaceAnnotation(unittest.TestCase):
    def test_parenthesised_annotation(self):
        i = fs.Interface(name="eth0", kind="ether", operstate="UP")
        out = fs.annotate_interface(i)
        self.assertTrue(out.startswith("eth0 ("))
        self.assertIn("type=ether", out)
        self.assertIn("foreign=", out)
        self.assertIn("status", out.lower())

    def test_line_status(self):
        s = fs.line_status("eth0", operstate="UP", used=set(), eliminated=set())
        self.assertIn("available", s); self.assertIn("up", s)
        self.assertIn("eliminated", fs.line_status("eth0", eliminated={"eth0"}))
        self.assertIn("used", fs.line_status("eth0", used={"eth0"}))

    def test_foreign_associations(self):
        self.assertIn("docker", fs.foreign_associations("docker0"))
        self.assertIn("docker", fs.foreign_associations("br-c63fe14b8b62"))
        self.assertIn("libvirt", fs.foreign_associations("virbr0"))
        self.assertIn("libvirt", fs.foreign_associations("vnet6"))
        self.assertIn("lxc", fs.foreign_associations("lxcbr0"))
        self.assertEqual(fs.foreign_associations("eth0"), [])

    def test_interface_type(self):
        self.assertEqual(fs.interface_type(fs.Interface(name="br0", kind="bridge")), "bridge")
        self.assertEqual(fs.interface_type(fs.Interface(name="lo")), "loopback")
        self.assertEqual(fs.interface_type(fs.Interface(name="eth0", kind="ether")), "ether")
        self.assertEqual(fs.interface_type(fs.Interface(name="eth0.100", kind="vlan")), "vlan")
