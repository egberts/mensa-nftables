#!/usr/bin/env python3
"""Unit tests for src/discovery.py (stdlib unittest; no root required).

Run:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import discovery  # noqa: E402


# ---------------------------------------------------------------------------
# interface + address parsing
# ---------------------------------------------------------------------------

IP_LINK_SAMPLE = [
    {
        "ifindex": 1,
        "ifname": "lo",
        "flags": ["LOOPBACK", "UP", "LOWER_UP"],
        "mtu": 65536,
        "qdisc": "noqueue",
        "operstate": "UNKNOWN",
        "linkmode": "DEFAULT",
        "group": "default",
        "txqlen": 1000,
        "link_type": "loopback",
        "address": "00:00:00:00:00:00",
        "broadcast": "00:00:00:00:00:00",
    },
    {
        "ifindex": 2,
        "ifname": "eth0",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "qdisc": "fq_codel",
        "operstate": "UP",
        "linkmode": "DEFAULT",
        "group": "default",
        "txqlen": 1000,
        "link_type": "ether",
        "address": "52:54:00:12:34:56",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "iflink": 2,
        "promiscuity": 0,
        "num_tx_queues": 4,
        "num_rx_queues": 4,
        "altnames": ["enp0s3"],
    },
    {  # VLAN subinterface inside a device (eth0.100 -> eth0)
        "ifindex": 3,
        "ifname": "eth0.100",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "52:54:00:12:34:56",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "iflink": 2,
        "link": "eth0",
        "linkinfo": {
            "info_kind": "vlan",
            "info_data": {"id": 100, "protocol": "802.1Q"},
        },
    },
    {  # bridge domain
        "ifindex": 4,
        "ifname": "br0",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "42:13:a9:20:b5:25",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "linkinfo": {
            "info_kind": "bridge",
            "info_data": {"stp_state": 1, "priority": 32768},
        },
    },
    {  # bridge port enslaved to br0
        "ifindex": 5,
        "ifname": "tap0",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UNKNOWN",
        "link_type": "ether",
        "address": "fe:54:00:82:9f:7b",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "master": "br0",
        "iflink": 5,
        "linkinfo": {
            "info_kind": "tun",
            "info_slave_kind": "bridge",
            "info_slave_data": {"state": "forwarding", "priority": 32, "cost": 2},
        },
    },
    {  # veth pair
        "ifindex": 6,
        "ifname": "veth0",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "aa:bb:cc:dd:ee:ff",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "iflink": 7,
        "linkinfo": {"info_kind": "veth"},
    },
    {
        "ifindex": 7,
        "ifname": "veth1",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "aa:bb:cc:dd:ee:fe",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "iflink": 6,
        "linkinfo": {"info_kind": "veth"},
    },
    {  # bond + slave
        "ifindex": 8,
        "ifname": "bond0",
        "flags": ["BROADCAST", "MULTICAST", "MASTER", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "00:11:22:33:44:55",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "iflink": 8,
        "linkinfo": {"info_kind": "bond"},
    },
    {
        "ifindex": 9,
        "ifname": "eth1",
        "flags": ["BROADCAST", "MULTICAST", "SLAVE", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "00:11:22:33:44:56",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "master": "bond0",
        "iflink": 9,
    },
]

IP_ADDR_SAMPLE = [
    {
        "ifindex": 1,
        "ifname": "lo",
        "flags": ["LOOPBACK", "UP", "LOWER_UP"],
        "mtu": 65536,
        "operstate": "UNKNOWN",
        "link_type": "loopback",
        "address": "00:00:00:00:00:00",
        "broadcast": "00:00:00:00:00:00",
        "addr_info": [
            {
                "family": "inet",
                "local": "127.0.0.1",
                "prefixlen": 8,
                "scope": "host",
                "label": "lo",
                "valid_life_time": 4294967295,
                "preferred_life_time": 4294967295,
            },
            {
                "family": "inet6",
                "local": "::1",
                "prefixlen": 128,
                "scope": "host",
                "valid_life_time": 4294967295,
                "preferred_life_time": 4294967295,
            },
        ],
    },
    {
        "ifindex": 2,
        "ifname": "eth0",
        "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
        "mtu": 1500,
        "operstate": "UP",
        "link_type": "ether",
        "address": "52:54:00:12:34:56",
        "broadcast": "ff:ff:ff:ff:ff:ff",
        "addr_info": [
            {
                "family": "inet",
                "local": "192.168.122.5",
                "prefixlen": 24,
                "broadcast": "192.168.122.255",
                "scope": "global",
                "dynamic": True,
                "label": "eth0",
                "valid_life_time": 3600,
                "preferred_life_time": 3600,
            },
            {
                "family": "inet6",
                "local": "fe80::5054:ff:fe12:3456",
                "prefixlen": 64,
                "scope": "link",
                "valid_life_time": 4294967295,
                "preferred_life_time": 4294967295,
            },
        ],
    },
]


class TestInterfaces(unittest.TestCase):
    def test_parse_link(self):
        ifaces = discovery.parse_ip_link_json(IP_LINK_SAMPLE)
        by_name = {i.ifname: i for i in ifaces}
        self.assertEqual(len(ifaces), 9)
        eth0 = by_name["eth0"]
        self.assertEqual(eth0.kind or eth0.link_type, "ether")
        self.assertIn("enp0s3", eth0.altnames)
        self.assertTrue(eth0.is_up)
        self.assertFalse(eth0.is_loopback)
        self.assertTrue(by_name["lo"].is_loopback)

    def test_subinterface_within_device(self):
        ifaces = discovery.parse_ip_link_json(IP_LINK_SAMPLE)
        by_name = {i.ifname: i for i in ifaces}
        vlan = by_name["eth0.100"]
        self.assertEqual(vlan.kind, "vlan")
        self.assertEqual(vlan.parent, "eth0")
        self.assertEqual(vlan.kind_info.get("id"), 100)

    def test_master_slave(self):
        ifaces = discovery.parse_ip_link_json(IP_LINK_SAMPLE)
        by_name = {i.ifname: i for i in ifaces}
        self.assertEqual(by_name["tap0"].master, "br0")
        self.assertEqual(by_name["tap0"].slave_kind, "bridge")
        self.assertEqual(by_name["tap0"].slave_info.get("state"), "forwarding")
        self.assertTrue(by_name["br0"].is_bridge)
        self.assertEqual(by_name["br0"].kind_info.get("stp_state"), 1)
        self.assertEqual(by_name["eth1"].master, "bond0")
        self.assertTrue(by_name["bond0"].is_bond)

    def test_veth_peering(self):
        ifaces = discovery.parse_ip_link_json(IP_LINK_SAMPLE)
        tree = discovery.build_device_tree(ifaces)
        self.assertEqual(tree.peers.get("veth0"), "veth1")
        self.assertEqual(tree.peers.get("veth1"), "veth0")

    def test_device_tree(self):
        ifaces = discovery.parse_ip_link_json(IP_LINK_SAMPLE)
        tree = discovery.build_device_tree(ifaces)
        # device within device
        self.assertEqual(tree.parents.get("eth0.100"), "eth0")
        self.assertIn("eth0.100", tree.children.get("eth0", ()))
        # master/slave
        self.assertEqual(tree.masters.get("tap0"), "br0")
        self.assertIn("tap0", tree.slaves.get("br0", ()))
        self.assertEqual(tree.masters.get("eth1"), "bond0")
        self.assertIn("eth1", tree.slaves.get("bond0", ()))
        self.assertIn("tap0", tree.within("br0"))
        self.assertIn("eth1", tree.within("bond0"))
        # roots have no parent/master
        self.assertIn("lo", tree.roots)
        self.assertNotIn("tap0", tree.roots)

    def test_parse_addresses(self):
        parsed = discovery.parse_ip_addr_json(IP_ADDR_SAMPLE)
        lo = parsed["lo"]
        self.assertEqual(len(lo), 2)
        self.assertEqual(lo[0].local, "127.0.0.1")
        self.assertEqual(lo[0].prefixlen, 8)
        self.assertEqual(lo[0].scope, "host")
        self.assertEqual(lo[1].family, "inet6")
        eth0 = parsed["eth0"]
        self.assertEqual(eth0[0].local, "192.168.122.5")
        self.assertEqual(eth0[0].prefixlen, 24)
        self.assertEqual(eth0[0].cidr, "192.168.122.5/24")
        self.assertEqual(eth0[0].network, "192.168.122.0/24")
        self.assertTrue(eth0[0].dynamic)
        self.assertEqual(eth0[0].broadcast, "192.168.122.255")
        self.assertIsNone(eth0[0].peer)
        self.assertEqual(eth0[1].scope, "link")
        self.assertEqual(eth0[1].family, "inet6")


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------


class TestRoutes(unittest.TestCase):
    def test_parse_routes(self):
        sample = [
            {
                "dst": "default",
                "gateway": "192.168.122.1",
                "dev": "eth0",
                "protocol": "dhcp",
                "prefsrc": "192.168.122.5",
                "metric": 600,
                "flags": [],
            },
            {
                "dst": "192.168.122.0/24",
                "dev": "eth0",
                "protocol": "kernel",
                "scope": "link",
                "prefsrc": "192.168.122.5",
                "metric": 600,
                "flags": [],
            },
            {
                "dst": "172.17.0.0/16",
                "dev": "docker0",
                "protocol": "kernel",
                "scope": "link",
                "prefsrc": "172.17.0.1",
                "flags": ["linkdown"],
            },
        ]
        routes = discovery.parse_ip_route_json(sample, "inet")
        self.assertEqual(len(routes), 3)
        self.assertTrue(routes[0].is_default)
        self.assertEqual(routes[0].gateway, "192.168.122.1")
        self.assertEqual(routes[0].metric, 600)
        self.assertIn("linkdown", routes[2].flags)
        self.assertEqual(routes[1].scope, "link")

    def test_parse_rules(self):
        sample = [
            {"priority": 0, "src": "all", "table": "local"},
            {"priority": 32766, "src": "all", "table": "main"},
            {"priority": 32767, "src": "all", "table": "default"},
        ]
        rules = discovery.parse_ip_rule_json(sample, "inet")
        self.assertEqual([r.priority for r in rules], [0, 32766, 32767])
        self.assertEqual(rules[1].table, "main")


# ---------------------------------------------------------------------------
# bridges
# ---------------------------------------------------------------------------


class TestBridges(unittest.TestCase):
    def _make_bridge_sysfs(self, root: str, brname: str, port: str) -> None:
        bdir = os.path.join(root, brname, "bridge")
        os.makedirs(bdir)
        vals = {
            "bridge_id": "8000.525400393d39",
            "root_id": "8000.525400393d39",
            "stp_state": "1",
            "priority": "32768",
            "hello_time": "200",
            "forward_delay": "1500",
            "max_age": "2000",
            "ageing_time": "30000",
            "root_port": "0",
            "root_path_cost": "0",
            "topology_change": "0",
            "topology_change_detected": "0",
            "vlan_filtering": "0",
            "vlan_protocol": "802.1Q",
            "vlan_default_pvid": "1",
            "multicast_snooping": "1",
            "multicast_querier": "0",
            "nf_call_iptables": "0",
            "nf_call_ip6tables": "0",
            "nf_call_arptables": "0",
        }
        for k, v in vals.items():
            with open(os.path.join(bdir, k), "w") as f:
                f.write(v + "\n")
        pdir = os.path.join(root, brname, "brif", port)
        os.makedirs(pdir)
        pvals = {
            "state": "forwarding",
            "priority": "32",
            "path_cost": "2",
            "port_id": "0x8001",
            "port_no": "0x1",
            "designated_port": "32769",
            "designated_cost": "0",
            "bridge_id": "8000.525400393d39",
            "root_id": "8000.525400393d39",
            "hairpin_mode": "0",
            "learning": "1",
            "flood": "1",
            "bpdu_guard": "0",
            "root_block": "0",
            "multicast_fast_leave": "0",
            "isolated": "0",
            "config_pending": "0",
            "message_age_timer": "0.00",
            "forward_delay_timer": "0.00",
            "hold_timer": "0.60",
        }
        for k, v in pvals.items():
            with open(os.path.join(pdir, k), "w") as f:
                f.write(v + "\n")

    def test_bridge_from_sysfs(self):
        with tempfile.TemporaryDirectory() as root:
            self._make_bridge_sysfs(root, "br0", "tap0")
            interfaces = [
                discovery.Interface(
                    ifindex=4,
                    ifname="br0",
                    kind="bridge",
                    link_type="ether",
                    flags=("UP", "LOWER_UP"),
                    operstate="UP",
                ),
                discovery.Interface(
                    ifindex=5,
                    ifname="tap0",
                    kind="tun",
                    link_type="ether",
                    master="br0",
                    flags=("UP", "LOWER_UP"),
                    operstate="UNKNOWN",
                ),
            ]
            bridges = discovery.discover_bridges(
                interfaces=interfaces, sys_class_net=root, bridge_binary=None
            )
            self.assertEqual(len(bridges), 1)
            br = bridges[0]
            self.assertEqual(br.name, "br0")
            self.assertTrue(br.stp_enabled)
            self.assertEqual(br.bridge_id, "8000.525400393d39")
            self.assertEqual(br.root_id, "8000.525400393d39")
            self.assertEqual(br.priority, 32768)
            # kernel reports STP times in clock ticks; we expose seconds
            tck = discovery._clk_tck()
            self.assertEqual(br.hello_time, 200.0 / tck)
            self.assertEqual(br.forward_delay, 1500.0 / tck)
            self.assertEqual(br.max_age, 2000.0 / tck)
            self.assertEqual(br.ageing_time, 30000.0 / tck)
            self.assertFalse(br.vlan_filtering)
            self.assertEqual(br.vlan_protocol, "802.1Q")
            self.assertEqual(br.vlan_default_pvid, 1)
            self.assertTrue(br.multicast_snooping)
            self.assertFalse(br.nf_call_iptables)
            self.assertEqual(len(br.ports), 1)
            p = br.ports[0]
            self.assertEqual(p.name, "tap0")
            self.assertEqual(p.state, "forwarding")
            self.assertEqual(p.priority, 32)
            self.assertEqual(p.path_cost, 2)
            self.assertEqual(p.port_id, "0x8001")
            self.assertEqual(p.port_no, 1)
            self.assertEqual(p.designated_port, 32769)
            self.assertEqual(p.designated_cost, 0)
            self.assertFalse(p.hairpin)
            self.assertTrue(p.learning)
            self.assertTrue(p.flood)
            self.assertFalse(p.bpdu_guard)
            self.assertFalse(p.root_block)
            self.assertEqual(p.hold_timer, 0.60)


# ---------------------------------------------------------------------------
# nftables co-existence
# ---------------------------------------------------------------------------


def docker_nftables_sample() -> dict:
    """Shape of `nft -j list ruleset` output on a Docker + libvirt host."""
    return {
        "nftables": [
            {
                "metainfo": {
                    "version": "1.1.3",
                    "release_name": "Commodore Bullmoose #4",
                    "json_schema_version": 1,
                }
            },
            # libvirt (nftables backend)
            {"table": {"family": "ip", "name": "libvirt_network", "handle": 4}},
            {
                "chain": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "name": "forward",
                    "handle": 1,
                    "type": "filter",
                    "hook": "forward",
                    "prio": 0,
                    "policy": "accept",
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "name": "guest_input",
                    "handle": 2,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "name": "guest_output",
                    "handle": 3,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "name": "guest_cross",
                    "handle": 4,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "name": "guest_nat",
                    "handle": 5,
                    "type": "nat",
                    "hook": "postrouting",
                    "prio": 100,
                    "policy": "accept",
                }
            },
            {
                "rule": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "chain": "forward",
                    "handle": 1,
                    "expr": [
                        {"counter": {"packets": 0, "bytes": 0}},
                        {"jump": {"target": "guest_cross"}},
                    ],
                }
            },
            {
                "rule": {
                    "family": "ip",
                    "table": "libvirt_network",
                    "chain": "guest_nat",
                    "handle": 5,
                    "expr": [
                        {
                            "match": {
                                "op": "==",
                                "left": {
                                    "payload": {"protocol": "ip", "field": "saddr"}
                                },
                                "right": {
                                    "prefix": {"addr": "192.168.122.0", "len": 24}
                                },
                            }
                        },
                        {
                            "match": {
                                "op": "!=",
                                "left": {
                                    "payload": {"protocol": "ip", "field": "daddr"}
                                },
                                "right": {
                                    "prefix": {"addr": "192.168.122.0", "len": 24}
                                },
                            }
                        },
                        {"counter": None},
                        {"masquerade": None},
                    ],
                }
            },
            # Docker (iptables-nft backend)
            {"table": {"family": "ip", "name": "nat", "handle": 1}},
            {"table": {"family": "ip", "name": "filter", "handle": 2}},
            {
                "chain": {
                    "family": "ip",
                    "table": "nat",
                    "name": "POSTROUTING",
                    "handle": 1,
                    "type": "nat",
                    "hook": "postrouting",
                    "prio": 100,
                    "policy": "accept",
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "nat",
                    "name": "PREROUTING",
                    "handle": 2,
                    "type": "nat",
                    "hook": "prerouting",
                    "prio": -100,
                    "policy": "accept",
                }
            },
            {"chain": {"family": "ip", "table": "nat", "name": "DOCKER", "handle": 3}},
            {
                "chain": {
                    "family": "ip",
                    "table": "nat",
                    "name": "OUTPUT",
                    "handle": 4,
                    "type": "nat",
                    "hook": "output",
                    "prio": -100,
                    "policy": "accept",
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "filter",
                    "name": "FORWARD",
                    "handle": 1,
                    "type": "filter",
                    "hook": "forward",
                    "prio": 0,
                    "policy": "accept",
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "filter",
                    "name": "DOCKER",
                    "handle": 3,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "filter",
                    "name": "DOCKER-ISOLATION-STAGE-1",
                    "handle": 4,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "filter",
                    "name": "DOCKER-ISOLATION-STAGE-2",
                    "handle": 5,
                }
            },
            {
                "chain": {
                    "family": "ip",
                    "table": "filter",
                    "name": "DOCKER-USER",
                    "handle": 6,
                }
            },
            {
                "rule": {
                    "family": "ip",
                    "table": "nat",
                    "chain": "POSTROUTING",
                    "handle": 4,
                    "comment": "Warning: table ip nat is managed by iptables-nft, do not touch!",
                    "expr": [
                        {
                            "match": {
                                "op": "==",
                                "left": {
                                    "payload": {"protocol": "ip", "field": "saddr"}
                                },
                                "right": {"prefix": {"addr": "172.17.0.0", "len": 16}},
                            }
                        },
                        {
                            "match": {
                                "op": "!=",
                                "left": {"meta": {"key": "oifname"}},
                                "right": "docker0",
                            }
                        },
                        {"counter": {"packets": 0, "bytes": 0}},
                        {"xt": {"type": "target", "name": "MASQUERADE"}},
                    ],
                }
            },
            {
                "rule": {
                    "family": "ip",
                    "table": "filter",
                    "chain": "FORWARD",
                    "handle": 5,
                    "expr": [{"counter": None}, {"jump": {"target": "DOCKER-USER"}}],
                }
            },
        ]
    }


class TestNftablesCoexistence(unittest.TestCase):
    def setUp(self):
        self.r = discovery.parse_nft_ruleset_json(docker_nftables_sample())

    def test_tables_and_chains(self):
        names = {(t.family, t.name) for t in self.r.tables}
        self.assertIn(("ip", "nat"), names)
        self.assertIn(("ip", "filter"), names)
        self.assertIn(("ip", "libvirt_network"), names)
        all_chains = [c.name for t in self.r.tables for c in t.chains]
        for chain in (
            "DOCKER",
            "DOCKER-USER",
            "DOCKER-ISOLATION-STAGE-1",
            "DOCKER-ISOLATION-STAGE-2",
            "guest_input",
            "guest_output",
            "guest_cross",
            "guest_nat",
            "FORWARD",
            "POSTROUTING",
        ):
            self.assertIn(chain, all_chains)

    def test_controllers(self):
        self.assertIn("docker", self.r.controllers)
        self.assertIn("libvirt", self.r.controllers)
        self.assertIn("iptables-nft", self.r.controllers)
        libvirt_tables = self.r.controller_tables("libvirt")
        self.assertEqual([t.name for t in libvirt_tables], ["libvirt_network"])
        docker_tables = {t.name for t in self.r.controller_tables("docker")}
        self.assertIn("nat", docker_tables)
        self.assertIn("filter", docker_tables)

    def test_base_chains_and_priorities(self):
        base_names = {c.name for c in self.r.base_chains}
        self.assertIn("POSTROUTING", base_names)
        self.assertNotIn("DOCKER-USER", base_names)  # regular chain
        self.assertNotIn("guest_cross", base_names)
        # `type nat hook output` etc recorded
        nat_chains = [c for c in self.r.base_chains if c.type == "nat"]
        self.assertTrue(all(c.hook for c in nat_chains))
        # priority numbers used by base chains (doc/SUBSYSTEM-Discovery.md)
        self.assertIn(
            ("srcnat", 100), [(c.priority_name, c.priority_number) for c in nat_chains]
        )
        self.assertIn(
            ("dstnat", -100), [(c.priority_name, c.priority_number) for c in nat_chains]
        )
        self.assertEqual(self.r.occupied_priorities("ip", "nat", "postrouting"), (100,))
        self.assertEqual(self.r.occupied_priorities("ip", "nat", "prerouting"), (-100,))
        self.assertEqual(self.r.occupied_priorities("ip", "filter", "forward"), (0,))
        self.assertEqual(self.r.occupied_priorities("ip", "nat", "output"), (-100,))
        self.assertEqual(self.r.occupied_priorities("ip", "filter", "input"), ())
        self.assertEqual(self.r.priority_bounds("ip", "nat", "postrouting"), (100, 100))
        self.assertEqual(self.r.priority_bounds("ip", "nat", "input"), (None, None))
        self.assertEqual(self.r.priorities_by_hook["ip/filter/forward"], (0,))
        # policy recorded
        forward = [c for c in self.r.base_chains if c.name == "FORWARD"][0]
        self.assertEqual(forward.policy, "accept")

    def test_nat_usage(self):
        kinds = {n.kind for n in self.r.nat_usages}
        self.assertIn("masquerade", kinds)
        mechs = {n.mechanism for n in self.r.nat_usages}
        self.assertIn("xt", mechs)  # Docker iptables-nft MASQUERADE
        self.assertIn("native", mechs)  # libvirt native masquerade
        masq = [n for n in self.r.nat_usages if n.kind == "masquerade"]
        self.assertTrue(
            any(n.table == "nat" and n.chain == "POSTROUTING" for n in masq)
        )
        self.assertTrue(
            any(n.table == "libvirt_network" and n.chain == "guest_nat" for n in masq)
        )
        n = [x for x in self.r.nat_usages if x.table == "nat"][0]
        self.assertEqual(n.family, "ip")
        self.assertEqual(n.chain_type, "nat")
        self.assertEqual(n.hook, "postrouting")
        self.assertEqual(n.priority_number, 100)
        self.assertIn("iptables-nft", n.controllers)

    def test_rule_preservation(self):
        chain = [
            c
            for t in self.r.tables
            if t.name == "nat"
            for c in t.chains
            if c.name == "POSTROUTING"
        ][0]
        self.assertEqual(chain.rule_count, 1)
        self.assertIn("expr", chain.rules[0])


class TestNatDetection(unittest.TestCase):
    def test_native_kinds(self):
        exprs = [
            {"snat": {"addr": "1.2.3.4"}},
            {"dnat": {"addr": "192.168.0.2", "port": 8080}},
            {"masquerade": None},
            {"masquerade": {"port": [1024, 65535]}},
            {"redirect": {"port": 8080}},
            {"netmap": {"addr": "10.0.0.0/24"}},
        ]
        found = discovery.detect_nat_usage(exprs)
        kinds = [f["kind"] for f in found]
        for k in ("snat", "dnat", "masquerade", "redirect", "netmap"):
            self.assertIn(k, kinds)
        self.assertTrue(all(f["mechanism"] == "native" for f in found))

    def test_xt_targets_case_insensitive(self):
        exprs = [
            {"xt": {"type": "target", "name": "MASQUERADE"}},
            {"xt": {"type": "target", "name": "SNAT"}},
            {"xt": {"type": "target", "name": "DNAT"}},
            {"xt": {"type": "target", "name": "REDIRECT"}},
            {"xt": {"type": "target", "name": "MASQUERADE", "info": {}}},
        ]
        found = discovery.detect_nat_usage(exprs)
        kinds = [f["kind"] for f in found]
        self.assertEqual(kinds.count("masquerade"), 2)
        self.assertIn("snat", kinds)
        self.assertIn("dnat", kinds)
        self.assertIn("redirect", kinds)
        self.assertTrue(all(f["mechanism"] == "xt" for f in found))

    def test_nested(self):
        exprs = [
            {
                "match": {
                    "op": "==",
                    "left": {},
                    "right": {"set": [{"masquerade": None}]},
                }
            }
        ]
        self.assertEqual(len(discovery.detect_nat_usage(exprs)), 1)


class TestPriorities(unittest.TestCase):
    def test_names_to_numbers(self):
        self.assertEqual(discovery.priority_name_to_number("filter"), 0)
        self.assertEqual(discovery.priority_name_to_number("dstnat"), -100)
        self.assertEqual(discovery.priority_name_to_number("srcnat"), 100)
        self.assertEqual(discovery.priority_name_to_number("mangle"), -150)
        self.assertEqual(discovery.priority_name_to_number("raw"), -300)
        self.assertEqual(discovery.priority_name_to_number("security"), 50)
        self.assertEqual(discovery.priority_name_to_number("-50"), -50)
        self.assertIsNone(discovery.priority_name_to_number("bogus"))
        self.assertIsNone(discovery.priority_name_to_number(None))

    def test_numbers_to_names(self):
        self.assertEqual(discovery.priority_number_to_name(0), "filter")
        self.assertEqual(discovery.priority_number_to_name(-100), "dstnat")
        self.assertEqual(discovery.priority_number_to_name(100), "srcnat")
        self.assertIsNone(discovery.priority_number_to_name(37))
        self.assertIsNone(discovery.priority_number_to_name(None))

    def test_nft_priority_offsets(self):
        sample = {
            "nftables": [
                {"table": {"family": "inet", "name": "t", "handle": 1}},
                {
                    "chain": {
                        "family": "inet",
                        "table": "t",
                        "name": "c",
                        "handle": 1,
                        "type": "filter",
                        "hook": "forward",
                        "prio": -1,
                        "policy": "accept",
                    }
                },
            ]
        }
        r = discovery.parse_nft_ruleset_json(sample)
        self.assertEqual(r.base_chains[0].priority_number, -1)

    def test_string_priority_names_and_offsets(self):
        self.assertEqual(discovery._parse_prio_number("filter"), 0)
        self.assertEqual(discovery._parse_prio_number("filter - 1"), -1)
        self.assertEqual(discovery._parse_prio_number("filter+1"), 1)
        self.assertEqual(discovery._parse_prio_number("dstnat - 10"), -110)
        self.assertEqual(discovery._parse_prio_number(100), 100)
        self.assertIsNone(discovery._parse_prio_number(None))


class TestControllerAttribution(unittest.TestCase):
    def test_well_known_tables(self):
        self.assertIn("docker", discovery.attribute_controller(table_name="docker"))
        self.assertIn(
            "docker",
            discovery.attribute_controller(table_name="nat", chain_name="DOCKER"),
        )
        self.assertIn(
            "libvirt", discovery.attribute_controller(table_name="libvirt_network")
        )
        self.assertIn("libvirt", discovery.attribute_controller(chain_name="guest_nat"))
        self.assertIn(
            "libvirt", discovery.attribute_controller(chain_name="LIBVIRT_PRT")
        )
        self.assertIn("lxc", discovery.attribute_controller(table_name="lxc"))
        self.assertIn("lxc", discovery.attribute_controller(chain_name="lxc-forward"))
        self.assertIn(
            "firewalld", discovery.attribute_controller(table_name="firewalld")
        )
        self.assertEqual(
            discovery.attribute_controller(table_name="mytable", chain_name="mychain"),
            set(),
        )

    def test_iptables_nft_markers(self):
        self.assertIn(
            "iptables-nft",
            discovery.attribute_controller(
                comment="Warning: table ip nat is managed by iptables-nft, do not touch!"
            ),
        )
        self.assertIn("iptables-nft", discovery.attribute_controller(uses_xt=True))


# ---------------------------------------------------------------------------
# libvirt XML
# ---------------------------------------------------------------------------

LIBVIRT_XML = """<network connections='1'>
  <name>default</name>
  <uuid>885db98b-c887-400a-8c1c-1773373c1742</uuid>
  <forward mode='nat'>
    <nat>
      <port start='1024' end='65535'/>
    </nat>
  </forward>
  <bridge name='virbr0' stp='on' delay='0'/>
  <mac address='52:54:00:39:3d:39'/>
  <ip address='192.168.122.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.122.2' end='192.168.122.254'/>
    </dhcp>
  </ip>
</network>"""


class TestLibvirtXml(unittest.TestCase):
    def test_parse_network(self):
        parsed = discovery.parse_libvirt_network_xml(LIBVIRT_XML)
        self.assertEqual(parsed["name"], "default")
        self.assertEqual(parsed["forward_mode"], "nat")
        self.assertEqual(parsed["nat_port_range"], ("1024", "65535"))
        self.assertEqual(parsed["bridge"]["name"], "virbr0")
        self.assertEqual(parsed["bridge"]["stp"], "on")
        self.assertEqual(parsed["mac"], "52:54:00:39:3d:39")
        ip = parsed["ip"][0]
        self.assertEqual(ip["address"], "192.168.122.1")
        self.assertEqual(ip["netmask"], "255.255.255.0")
        self.assertEqual(
            ip["dhcp"]["ranges"], [{"start": "192.168.122.2", "end": "192.168.122.254"}]
        )

    def test_invalid_xml(self):
        self.assertIn("error", discovery.parse_libvirt_network_xml("<not-xml"))
        self.assertEqual(discovery.parse_libvirt_network_xml(""), {})
        self.assertEqual(discovery.parse_libvirt_network_xml(None), {})

    def test_network_addresses(self):
        parsed = discovery.parse_libvirt_network_xml(LIBVIRT_XML)
        net = discovery._libvirt_network_from_parsed(
            parsed, name="default", controller="libvirt", leases=[], source="test"
        )
        self.assertIn("192.168.122.0/24", net.subnets)
        self.assertIn("192.168.122.1", net.gateways)
        self.assertIn("192.168.122.2-192.168.122.254", net.dhcp_ranges)
        self.assertIn("192.168.122.2", net.addresses)
        self.assertIn("192.168.122.254", net.addresses)
        self.assertEqual(net.bridge, "virbr0")
        self.assertEqual(net.forward_mode, "nat")

    def test_virsh_tables(self):
        dom = discovery._parse_virsh_list(
            " Id   Name    State\n---   ---     ---\n 5    debian13  running\n -    win10   shut off\n"
        )
        self.assertEqual(dom, ["debian13", "win10"])
        nets = discovery._parse_virsh_net_list(
            " Name          State    Autostart   Persistent\n---           ---      ---         ---\n default       active   yes         yes\n"
        )
        self.assertEqual(nets, ["default"])


class TestLxc(unittest.TestCase):
    def test_conf_to_kv(self):
        kv = discovery._lxc_conf_to_kv(
            "# comment\nlxc.net.0.type = veth\nlxc.net.0.link = br0\nlxc.net.0.ipv4.address = 10.0.3.5/24\n"
        )
        self.assertEqual(kv["lxc.net.0.type"], "veth")
        self.assertEqual(kv["lxc.net.0.link"], "br0")
        self.assertEqual(kv["lxc.net.0.ipv4.address"], "10.0.3.5/24")

    def test_lxc_networks(self):
        kv = discovery._lxc_conf_to_kv(
            "lxc.net.0.type = veth\nlxc.net.0.link = br0\nlxc.net.0.ipv4.address = 10.0.3.5/24\n"
            "lxc.net.0.ipv4.gateway = 10.0.3.1\n"
        )
        nets = discovery._lxc_networks_from_config(kv, "c1", controller="lxc")
        self.assertEqual(len(nets), 1)
        self.assertEqual(nets[0].bridge, "br0")
        self.assertIn("10.0.3.0/24", nets[0].subnets)
        self.assertIn("10.0.3.1", nets[0].gateways)
        self.assertIn("10.0.3.5/24", nets[0].addresses)


class TestDocker(unittest.TestCase):
    def test_docker_network_from_json(self):
        net = discovery._docker_network_from_json(
            {
                "Name": "bridge",
                "Driver": "bridge",
                "Scope": "local",
                "IPAM": {
                    "Driver": "default",
                    "Options": None,
                    "Config": [{"Subnet": "172.17.0.0/16", "Gateway": "172.17.0.1"}],
                },
                "Internal": False,
                "Options": {
                    "com.docker.network.bridge.name": "docker0",
                    "com.docker.network.bridge.enable_ip_masquerade": "true",
                },
                "Containers": {
                    "abc": {
                        "Name": "web",
                        "IPv4Address": "172.17.0.2/16",
                        "IPv6Address": "",
                    }
                },
            }
        )
        self.assertEqual(net.name, "bridge")
        self.assertEqual(net.bridge, "docker0")
        self.assertIn("172.17.0.0/16", net.subnets)
        self.assertIn("172.17.0.1", net.gateways)
        self.assertIn(
            "172.17.0.2/16", net.addresses
        )  # container IP maintained by controller
        self.assertIn("172.17.0.2", net.addresses)
        self.assertIn("+masquerade", net.forward_mode or "")

    def test_extract_ips(self):
        found = discovery._extract_ips_from_any(
            {"a": "10.0.0.1/24", "b": ["fe80::1", "x", "192.168.1.1"]}
        )
        self.assertIn("10.0.0.1", found)
        self.assertIn("10.0.0.0/24", found)
        self.assertIn("fe80::1", found)
        self.assertIn("192.168.1.1", found)


# ---------------------------------------------------------------------------
# real host smoke test (read-only; nothing asserted about hardware)
# ---------------------------------------------------------------------------


class TestReadOnlyDiscovery(unittest.TestCase):
    def test_discover_interfaces_no_crash(self):
        ifaces = discovery.discover_interfaces(timeout=5.0)
        self.assertIsInstance(ifaces, list)
        for i in ifaces:
            self.assertTrue(i.ifname)
            for a in i.addresses:
                self.assertIn(a.family, ("inet", "inet6"))
                # every address parses
                self.assertTrue(discovery.ip_address(a.local))

    def test_discover_full_report_no_crash(self):
        report = discovery.discover(timeout=5.0)
        payload = report.to_dict()
        # JSON-serializable
        json.dumps(payload, sort_keys=True)
        self.assertIn("interfaces", payload)
        self.assertIn("routes", payload)
        self.assertIn("bridges", payload)
        self.assertIn("virtualization", payload)
        self.assertIn("existing_nftables", payload)
        self.assertIn("device_tree", payload)
        kinds = {p["kind"] for p in payload["virtualization"]}
        self.assertTrue({"docker", "lxc", "libvirt"} <= kinds)
        n = payload["existing_nftables"]
        # honest reporting: not claiming readable ruleset when it failed
        if not n["can_list_ruleset"]:
            self.assertEqual(n["tables"], [])

    def test_run_command_never_raises(self):
        r = discovery.run_command(["definitely-not-a-real-binary-xyz"], timeout=2.0)
        self.assertFalse(r.ok)
        self.assertEqual(r.error, "not-found")
        r2 = discovery.run_command(["/bin/true"], timeout=2.0)
        self.assertTrue(r2.ok)
        r3 = discovery.run_command(["/bin/false"], timeout=2.0)
        self.assertFalse(r3.ok)


if __name__ == "__main__":
    unittest.main()
