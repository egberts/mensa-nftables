#!/usr/bin/env python3
"""Tests for src/tui/interfaces.py (DESIGN-interfaces.md stacked topology)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "tui"))

import interfaces as it  # noqa: E402


class TestStackable(unittest.TestCase):
    def test_stackable(self):
        self.assertTrue(it.is_stackable("eth0", "ether", "ether"))
        self.assertTrue(it.is_stackable("bond0", "bond", "ether"))  # bond can be lower
        self.assertTrue(
            it.is_stackable("br0", "bridge", "ether")
        )  # bridge can be lower
        self.assertFalse(it.is_stackable("lo", "loopback", "loopback"))
        self.assertFalse(it.is_stackable("lo", None, "loopback"))
        self.assertFalse(it.is_stackable("eth0", "ether", "ether", flags=("LOOPBACK",)))


class TestSysfsRelationships(unittest.TestCase):
    def _make_sysfs(self, root):
        # bond0 upper of eth0/eth1; eth0.100 lower-stacked on eth0
        os.makedirs(os.path.join(root, "bond0"))
        os.makedirs(os.path.join(root, "eth0"))
        os.makedirs(os.path.join(root, "eth1"))
        os.makedirs(os.path.join(root, "eth0.100"))
        for name, idx in [("bond0", 5), ("eth0", 2), ("eth1", 3), ("eth0.100", 9)]:
            open(os.path.join(root, name, "ifindex"), "w").write(str(idx))
        # eth0: upper_bond0, lower_eth0.100
        os.symlink(
            os.path.join(root, "bond0"), os.path.join(root, "eth0", "upper_bond0")
        )
        os.symlink(
            os.path.join(root, "eth0.100"), os.path.join(root, "eth0", "lower_eth0.100")
        )
        # eth1: upper_bond0
        os.symlink(
            os.path.join(root, "bond0"), os.path.join(root, "eth1", "upper_bond0")
        )
        # bond0: lower_eth0, lower_eth1
        os.symlink(
            os.path.join(root, "eth0"), os.path.join(root, "bond0", "lower_eth0")
        )
        os.symlink(
            os.path.join(root, "eth1"), os.path.join(root, "bond0", "lower_eth1")
        )
        # eth0.100: upper_eth0
        os.symlink(
            os.path.join(root, "eth0"), os.path.join(root, "eth0.100", "upper_eth0")
        )

    def test_lower_upper_ifindex_refs(self):
        with tempfile.TemporaryDirectory() as root:
            self._make_sysfs(root)
            bond_lowers = it.lower_devices("bond0", root)
            self.assertEqual({r.name for r in bond_lowers}, {"eth0", "eth1"})
            self.assertEqual(
                {r.ifindex for r in bond_lowers}, {2, 3}
            )  # ifindex references
            eth0_uppers = it.upper_devices("eth0", root)
            self.assertIn("bond0", {r.name for r in eth0_uppers})
            self.assertIn(
                "eth0.100" in {r.name for r in it.lower_devices("eth0", root)},
                [True, False],
            )
            self.assertIn("eth0.100", {r.name for r in it.lower_devices("eth0", root)})
            self.assertEqual(it.lower_devices("eth0.100", root), [])
            self.assertIn("eth0", {r.name for r in it.upper_devices("eth0.100", root)})

    def test_independent_attributes(self):
        with tempfile.TemporaryDirectory() as root:
            self._make_sysfs(root)
            topo = it.discover_interface_topology(
                sys_class_net=root, override=["eth0", "eth1", "bond0", "eth0.100"]
            )
            by = {t.name: t for t in topo}
            # eth0: stacked (has upper bond0) AND upper (has lower eth0.100) AND stackable
            self.assertTrue(by["eth0"].stacked)
            self.assertTrue(by["eth0"].is_upper_device)
            self.assertTrue(by["eth0"].stackable)
            self.assertEqual(by["eth0"].upper, True)
            self.assertEqual(by["eth0"].lower, True)
            # bond0: upper device, not itself stacked
            self.assertTrue(by["bond0"].is_upper_device)
            self.assertFalse(by["bond0"].stacked)
            # eth1: stacked only
            self.assertTrue(by["eth1"].stacked)
            self.assertFalse(by["eth1"].is_upper_device)

    def test_annotate_upper_lower_parenthesised(self):
        with tempfile.TemporaryDirectory() as root:
            self._make_sysfs(root)
            topo = {
                t.name: t
                for t in it.discover_interface_topology(
                    sys_class_net=root, override=["eth0", "eth1", "bond0", "eth0.100"]
                )
            }
            bond = it.annotate(topo["bond0"])
            self.assertTrue(bond.startswith("bond0 ("))
            self.assertIn("upper=", bond)  # has lower devices
            self.assertIn("eth0", bond)
            self.assertIn("eth1", bond)
            self.assertIn("type=", bond)
            self.assertIn("status=", bond)
            self.assertIn("foreign=", bond)
            eth1 = it.annotate(topo["eth1"])
            self.assertIn("lower=", eth1)  # is a lower device (has upper)
            self.assertNotIn("upper=", eth1)

    def test_annotate_order(self):
        topo = it.InterfaceTopology(name="x", kind="ether", operstate="UP")
        a = it.annotate(topo, order="status-type-foreign")
        self.assertIn("status=up", a)
        self.assertIn("type=ether", a)
        b = it.annotate(topo, order="status-foreign-type")
        self.assertIn("foreign=", b)


class TestReal(unittest.TestCase):
    def test_real_discovery(self):
        topo = it.discover_interface_topology(timeout=5.0)
        self.assertIsInstance(topo, list)
        names = {t.name for t in topo}
        self.assertIn("lo", names)
        # ifindex references recorded
        for t in topo:
            for r in list(t.upper_devices) + list(t.lower_devices):
                self.assertTrue(hasattr(r, "ifindex") and hasattr(r, "name"))
        # known libvirt/docker bridge stacked relationships when present
        for t in topo:
            if t.name == "virbr0" and any(r.name == "vnet6" for r in t.lower_devices):
                self.assertTrue(t.is_upper_device)


if __name__ == "__main__":
    unittest.main()
