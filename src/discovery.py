#!/usr/bin/env python3
"""Discovery subsystem for the mensa-nftables compiler.

Implements doc/SUBSYSTEM-Discovery.md on top of the architecture in
doc/DESIGN.md.  The Discovery subsystem gathers *facts* about the current
host; it never changes anything.  In particular it never applies, removes
or rewrites nftables rules, never creates/deletes interfaces or addresses,
and never talks to a container/VM controller in a mutating way.  Only
read-only commands are executed (``ip -j ...``, ``nft -j list ruleset``,
``docker network inspect``, ``virsh net-dumpxml`` ...), always with a
timeout, and every failure is captured in ``errors``/``notes`` instead of
raising.  Anything that could not be checked is reported honestly rather
than silently treated as absent.

Responsibilities (doc/SUBSYSTEM-Discovery.md):

Interface
    Identify all network interface devices in current host.
Addresses
    Identify all addresses used on each network interface device.
Routes
    Maintain a route table.
Bridges
    Identify all bridge ports, bridge domains, and spanning tree settings.
Virtualization
    Identify LXC, Libvirt, and Docker containerization, via known
    executable, running processes, its controller's state, and any settings
    from its controller; obtain all addresses used and maintained by such
    controllers (Virtualization - network).
Co-existence detection
    Identify any prior settings of nftables; identify controllers
    associated by well-known table names and well-known chain names;
    obtain current priorities used by base chains; identify any
    masquerading/SNAT/DNAT used.

Downstream note (doc/DESIGN.md): ordering of nftables <family>,
<chain-type>, <hook>, <priority_name>, <pre|post>, <protocol>, <port> is
absolute, and pre/post insertion next to existing Docker/LXC/Libvirt
tables requires knowing the priorities already in use; this module exposes
that inventory (``ExistingNftables.base_chains`` /
``occupied_priorities``) without interpreting it.

Design points honored from doc/DESIGN.md:
  * devices can be within a device (subinterfaces e.g. eth0.0, bond0,
    tun0): parent/child linkage plus veth peering plus master/slave
    relationships are exposed (``Interface.parent``, ``DeviceTree``);
  * the device/zone relationship is N:M and owned by the Topology
    subsystem; Discovery deliberately emits no zone assignments;
  * no optimization in the compiler may change security semantics; raw
    kernel/controller data is preserved verbatim alongside normalized
    fields so nothing is lost downstream.

Pure parsing helpers (``parse_ip_link_json``, ``parse_ip_addr_json``,
``parse_ip_route_json``, ``parse_ip_rule_json``, ``parse_nft_ruleset_json``,
``parse_libvirt_network_xml`` ...) are separated from the collectors so
they can be unit-tested without a live host.  Standard library only.

CLI: ``python3 src/discovery.py [--pretty] [--section NAME]...`` prints a
JSON ``DiscoveryReport``; it changes nothing on the host.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict, replace
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "CommandResult",
    "Address",
    "Interface",
    "DeviceTree",
    "Route",
    "RoutingRule",
    "BridgePort",
    "Bridge",
    "ControllerProcess",
    "VirtualizationNetwork",
    "VirtualizationInstance",
    "VirtualizationProvider",
    "NatUsage",
    "NftChain",
    "NftTable",
    "ExistingNftables",
    "DiscoveryReport",
    "STANDARD_PRIORITY_NAMES",
    "NFT_FAMILIES",
    "NFT_CHAIN_TYPES",
    "NFT_HOOKS",
    "VIRTUALIZATION_KINDS",
    "KNOWN_EXECUTABLES",
    "KNOWN_PROCESS_NAMES",
    "WELL_KNOWN_CHAIN_NAMES",
    "WELL_KNOWN_CHAIN_PREFIXES",
    "WELL_KNOWN_TABLE_COMMENTS",
    "WELL_KNOWN_TABLE_NAMES",
    "KNOWN_STATE_PATHS",
    "KNOWN_SETTINGS_PATHS",
    "CONTROLLERS",
    "NAT_KINDS",
    "SCHEMA_VERSION",
    "discover",
    "discover_interfaces",
    "discover_addresses",
    "discover_routes",
    "discover_bridges",
    "discover_virtualization",
    "discover_docker",
    "discover_lxc",
    "discover_lxd",
    "discover_libvirt",
    "discover_existing_nftables",
    "parse_ip_link_json",
    "parse_ip_addr_json",
    "parse_ip_route_json",
    "parse_ip_rule_json",
    "parse_nft_ruleset_json",
    "detect_nat_usage",
    "priority_name_to_number",
    "priority_number_to_name",
    "attribute_controller",
    "parse_libvirt_network_xml",
    "find_executable",
    "run_command",
    "build_device_tree",
    "main",
]

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# nftables model constants (doc/DESIGN.md ordering vocabulary)
# ---------------------------------------------------------------------------

#: address families nftables understands (`nft list tables` family column).
NFT_FAMILIES = ("ip", "ip6", "inet", "arp", "bridge", "netdev")

#: base chain types nftables understands.
NFT_CHAIN_TYPES = ("filter", "nat", "route")

#: netfilter hooks; availability depends on family and chain type (AGENT.md
#: section 4.4); discovery reports what exists, it does not filter.
NFT_HOOKS = (
    "prerouting",
    "input",
    "forward",
    "output",
    "postrouting",
    "ingress",
    "egress",
)

#: which hooks each chain type can attach to (kernel rules, best effort for
#: validation by the downstream Validator subsystem, not used to hide data).
NFT_HOOKS_BY_TYPE: Mapping[str, tuple[str, ...]] = {
    "filter": (
        "prerouting",
        "input",
        "forward",
        "output",
        "postrouting",
        "ingress",
        "egress",
    ),
    "nat": ("prerouting", "input", "output", "postrouting", "ingress"),
    "route": ("output",),
}

#: nftables standard priority *names* -> numeric priority, as printed by
#: `nft list ruleset`.  The kernel stores a plain integer; nft renders
#: well-known values with these names.  Hook-specific kernel constants
#: (conntrack etc.) are deliberately not hidden: numeric values are kept
#: verbatim in ``NftChain.priority_raw`` / ``priority_number``.
STANDARD_PRIORITY_NAMES: Mapping[str, int] = {
    "raw": -300,
    "mangle": -150,
    "dstnat": -100,
    "filter": 0,
    "security": 50,
    "srcnat": 100,
    "out": 300,
}

#: reverse lookup, numeric -> canonical name (first name wins on collision).
_NUMBER_TO_PRIORITY_NAME: Mapping[int, str] = {
    number: name for name, number in STANDARD_PRIORITY_NAMES.items()
}

# Kernel base-chain priorities that nft does not render with a short name
# (informational only; never used to rewrite data).
KERNEL_PRIORITY_CONSTANTS: Mapping[str, int] = {
    "first": -2147483648,
    "raw-before-defrag": -450,
    "conntrack-defrag": -400,
    "raw": -300,
    "selinux-first": -225,
    "conntrack": -200,
    "mangle": -150,
    "dstnat": -100,
    "filter": 0,
    "security": 50,
    "srcnat": 100,
    "selinux-last": 225,
    "conntrack-helper": 300,
    "out": 300,
    "conntrack-confirm": 2147483647,
    "last": 2147483647,
}


def priority_name_to_number(name: str) -> int | None:
    """Map an nftables priority name to its numeric value, else ``None``."""
    if name is None:
        return None
    key = str(name).strip().lower()
    if key in STANDARD_PRIORITY_NAMES:
        return STANDARD_PRIORITY_NAMES[key]
    if key in KERNEL_PRIORITY_CONSTANTS:
        return KERNEL_PRIORITY_CONSTANTS[key]
    try:
        return int(key, 10)
    except (ValueError, TypeError):
        return None


def priority_number_to_name(number: int | None) -> str | None:
    """Map a numeric priority to its canonical nft name, else ``None``."""
    if number is None:
        return None
    try:
        return _NUMBER_TO_PRIORITY_NAME.get(int(number))
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Virtualization model constants
# ---------------------------------------------------------------------------

#: containerizations Discovery knows about (doc/SUBSYSTEM-Discovery.md).
#: "lxc" covers plain LXC; "lxd" (LXD daemon driving LXC containers) is
#: reported as its own kind when detected; libvirt covers KVM/QEMU/LXC
#: guests it manages.
VIRTUALIZATION_KINDS = ("docker", "lxc", "lxd", "libvirt")

#: known controller executables per virtualization kind.  Detection only
#: uses ``shutil.which``; absence of an executable does not imply absence
#: of the controller (it may run elsewhere / in a namespace).
KNOWN_EXECUTABLES: Mapping[str, tuple[str, ...]] = {
    "docker": (
        "docker",
        "dockerd",
        "containerd",
        "containerd-shim-runc-v2",
        "podman-docker",
    ),
    "lxc": (
        "lxc-ls",
        "lxc-info",
        "lxc-start",
        "lxc-stop",
        "lxc-create",
        "lxc-attach",
        "lxc-config",
        "lxc",
        "lxc-copy",
        "lxc-autostart",
        "lxc-user-nic",
        "lxc-net",
        "lxc-unshare",
    ),
    "lxd": ("lxd", "lxc", "lxc-query", "lxd-agent"),
    "libvirt": (
        "virsh",
        "libvirtd",
        "virtqemud",
        "virtlogd",
        "virtlockd",
        "qemu-kvm",
        "qemu-system-x86_64",
        "qemu-system-aarch64",
        "qemu-system-arm",
        "qemu-system-i386",
        "kvm",
        "virt-manager",
        "virt-install",
        "virt-xml",
        "virtproxyd",
        "virtinterfaced",
        "virtnetworkd",
        "virtnodedevd",
        "virtnwfilterd",
        "virtsecretd",
        "virtstoraged",
    ),
}

#: process names (``/proc/<pid>/comm``) indicating a running controller.
KNOWN_PROCESS_NAMES: Mapping[str, tuple[str, ...]] = {
    "docker": (
        "dockerd",
        "docker",
        "containerd",
        "containerd-shim",
        "containerd-shim-runc-v2",
        "docker-init",
        "docker-proxy",
        "podman",
        "podman-user-helper",
    ),
    "lxc": (
        "lxc-start",
        "lxc-monitor",
        "lxc-user-nic",
        "lxc-net",
        "lxc-autostart",
        "lxc-init",
    ),
    "lxd": ("lxd", "lxd-agent", "lxd-user"),
    "libvirt": (
        "libvirtd",
        "virtqemud",
        "virtlogd",
        "virtlockd",
        "virtnodedevd",
        "virtnetworkd",
        "virtinterfaced",
        "virtnwfilterd",
        "virtsecretd",
        "virtstoraged",
        "virtproxyd",
        "qemu-kvm",
        "qemu-system-x86_64",
        "qemu-system-aarch64",
        "qemu-system-arm",
        "qemu-system-i386",
        "qemu-system-ppc64",
        "qemu-system-s390x",
        "qemu-system-riscv64",
        "kvm",
        "dnsmasq",
        "virtiofsd",
    ),
}

#: controller runtime sockets / state paths (checked for existence only).
KNOWN_STATE_PATHS: Mapping[str, tuple[str, ...]] = {
    "docker": (
        "/var/run/docker.sock",
        "/run/docker.sock",
        "/run/containerd/containerd.sock",
        "/var/run/docker",
    ),
    "lxc": ("/run/lxc", "/var/lib/lxc", "/var/run/lxc", "/sys/fs/cgroup/lxc"),
    "lxd": (
        "/var/lib/lxd/unix.socket",
        "/run/lxd/unix.socket",
        "/var/snap/lxd/common/lxd/unix.socket",
        "/var/lib/lxd",
        "/var/snap/lxd/common/lxd",
    ),
    "libvirt": (
        "/run/libvirt/libvirt-sock",
        "/var/run/libvirt/libvirt-sock",
        "/run/libvirt/virtqemud-sock",
        "/run/libvirt/virtnetworkd-sock",
        "/var/run/libvirtd.pid",
        "/run/libvirt",
        "/var/lib/libvirt",
    ),
}

#: controller settings files read verbatim (never written).
KNOWN_SETTINGS_PATHS: Mapping[str, tuple[str, ...]] = {
    "docker": (
        "/etc/docker/daemon.json",
        "/etc/docker/key.json",
        "/etc/containerd/config.toml",
    ),
    "lxc": (
        "/etc/lxc/default.conf",
        "/etc/lxc/lxc.conf",
        "/etc/lxc/lxc-usernet",
        "/etc/lxc/lxc.container.conf",
    ),
    "lxd": ("/etc/lxd/", "/var/snap/lxd/common/config", "/var/lib/lxd/"),
    "libvirt": (
        "/etc/libvirt/libvirtd.conf",
        "/etc/libvirt/qemu.conf",
        "/etc/libvirt/qemu/networks",
        "/etc/libvirt/libxl.conf",
        "/etc/libvirt/lxc.conf",
        "/var/lib/libvirt/dnsmasq",
    ),
}

# ---------------------------------------------------------------------------
# Co-existence: well-known nftables table / chain names -> controller
# ---------------------------------------------------------------------------

#: controller names used in attribution.
CONTROLLERS = (
    "docker",  # Docker (native nftables or iptables-nft backend)
    "libvirt",  # libvirt networks + nwfilter
    "lxc",  # LXC
    "lxd",  # LXD
    "firewalld",  # firewalld
    "ufw",  # Uncomplicated Firewall (usually iptables-nft)
    "iptables-nft",  # legacy iptables front-end on nftables kernel backend
    "nftables",  # hand-written / unattributed nftables
    "unknown",
)

#: well-known table names (lower-case) -> controller.
WELL_KNOWN_TABLE_NAMES: Mapping[str, str] = {
    # Docker
    "docker": "docker",  # inet docker (native nftables)
    # libvirt
    "libvirt": "libvirt",
    "libvirt_network": "libvirt",
    "libvirt_network_ip6": "libvirt",
    "nwfilter": "libvirt",
    "libvirt-nwfilter": "libvirt",
    # LXC / LXD
    "lxc": "lxc",
    "lxd": "lxd",
    # firewalld
    "firewalld": "firewalld",
    # iptables-nft generic tables are ambiguous; see chain names + comments.
}

#: well-known exact chain names (upper-cased) -> controller.
WELL_KNOWN_CHAIN_NAMES: Mapping[str, str] = {
    # Docker (iptables-nft backend chain names)
    "DOCKER": "docker",
    "DOCKER-USER": "docker",
    "DOCKER-FORWARD": "docker",
    "DOCKER-INGRESS": "docker",
    "DOCKER-ISOLATION": "docker",
    "DOCKER-ISOLATION-STAGE-1": "docker",
    "DOCKER-ISOLATION-STAGE-2": "docker",
    "DOCKER-CT": "docker",
    "DOCKER-BRIDGE": "docker",
    "DOCKER-INTERNAL": "docker",
    "DOCKER-NAT-INPUT": "docker",
    "DOCKER-SWARM": "docker",
    "DOCKER-SERVICE": "docker",
    # libvirt (iptables backend chain names)
    "LIBVIRT_INP": "libvirt",
    "LIBVIRT_OUT": "libvirt",
    "LIBVIRT_FWI": "libvirt",
    "LIBVIRT_FWO": "libvirt",
    "LIBVIRT_FWX": "libvirt",
    "LIBVIRT_FWD": "libvirt",
    "LIBVIRT_PRT": "libvirt",
    "LIBVIRT_PSI": "libvirt",
    "LIBVIRT_PSO": "libvirt",
    # libvirt (nftables backend chain names)
    "GUEST_INPUT": "libvirt",
    "GUEST_OUTPUT": "libvirt",
    "GUEST_CROSS": "libvirt",
    "GUEST_NAT": "libvirt",
    "GUEST_FORWARD": "libvirt",
    # LXC
    "LXC-INPUT": "lxc",
    "LXC-FORWARD": "lxc",
    "LXC-OUTPUT": "lxc",
    "LXC-POSTROUTING": "lxc",
    "LXC-NAT": "lxc",
    "LXC-OUTPUT-UDP": "lxc",
    "LXC-INPUT-UDP": "lxc",
}

#: well-known chain-name prefixes (lower-case) -> controller.
WELL_KNOWN_CHAIN_PREFIXES: Mapping[str, str] = {
    "docker": "docker",
    "libvirt_": "libvirt",
    "guest_": "libvirt",  # libvirt nftables guest_* chains
    "lxc-": "lxc",
    "fwd.": "lxd",  # LXD nftables chains
    "pstrt.": "lxd",
    "inp.": "lxd",
    "out.": "lxd",
    "nat.": "lxd",
    "filter_": "firewalld",
    "nat_": "firewalld",
    "mangle_": "firewalld",
    "raw_": "firewalld",
    "ufw-": "ufw",
    "ufw_": "ufw",
}

#: marker substrings in nftables comments -> controller.
WELL_KNOWN_TABLE_COMMENTS: Mapping[str, str] = {
    "managed by iptables-nft": "iptables-nft",
    "managed by iptables": "iptables-nft",
    "do not touch": "iptables-nft",  # `# Warning: ... do not touch!`
    "docker": "docker",
    "libvirt": "libvirt",
    "lxd": "lxd",
    "firewalld": "firewalld",
}


def attribute_controller(
    *,
    table_name: str | None = None,
    chain_name: str | None = None,
    comment: str | None = None,
    uses_xt: bool = False,
) -> set[str]:
    """Return the set of controllers attributable to a table/chain.

    Attribution is *evidence-based*: well-known table names, well-known
    chain names/prefixes, well-known comment markers, and use of legacy
    ``xt`` matches/targets (implies iptables-nft).  Unknown entries return
    an empty set; callers decide the default (usually ``nftables``).
    """
    found: set[str] = set()
    if table_name:
        hit = WELL_KNOWN_TABLE_NAMES.get(table_name.strip().lower())
        if hit:
            found.add(hit)
    if chain_name:
        key = chain_name.strip().upper()
        if key in WELL_KNOWN_CHAIN_NAMES:
            found.add(WELL_KNOWN_CHAIN_NAMES[key])
        low = chain_name.strip().lower()
        for prefix, controller in WELL_KNOWN_CHAIN_PREFIXES.items():
            if low.startswith(prefix):
                found.add(controller)
    if comment:
        c = comment.lower()
        for marker, controller in WELL_KNOWN_TABLE_COMMENTS.items():
            if marker in c:
                found.add(controller)
    if uses_xt:
        found.add("iptables-nft")
    return found


# ---------------------------------------------------------------------------
# NAT usage
# ---------------------------------------------------------------------------

#: canonical NAT kinds discovered (doc/SUBSYSTEM-Discovery.md
#: "Identify any masquerading/SNAT/DNAT used").  ``redirect`` and
#: ``netmap`` are reported too because they are NAT-class rewrites and the
#: security invariant (never change semantics) requires knowing about them.
NAT_KINDS = ("masquerade", "snat", "dnat", "redirect", "netmap")

# nftables expression keys -> canonical kind.
_NAT_EXPR_KEYS: Mapping[str, str] = {
    "masquerade": "masquerade",
    "snat": "snat",
    "dnat": "dnat",
    "redirect": "redirect",
    "netmap": "netmap",
}

# legacy iptables (xt target) names -> canonical kind, upper-case.
_NAT_XT_TARGETS: Mapping[str, str] = {
    "MASQUERADE": "masquerade",
    "SNAT": "snat",
    "DNAT": "dnat",
    "REDIRECT": "redirect",
    "NETMAP": "netmap",
    "MASQUERADEV6": "masquerade",
    "TPROXY": "redirect",  # transparent proxy, NAT-class rewriting
}


def detect_nat_usage(exprs: Sequence[Any]) -> list[dict[str, Any]]:
    """Scan an nftables rule ``expr`` list for NAT usage.

    Returns a list of dicts: ``{"kind": ..., "mechanism": "native"|"xt",
    "detail": ..., "raw": ...}``.  Scans recursively so NAT hidden inside
    nested expressions/sets is still found.  ``masquerade``, ``snat``,
    ``dnat`` are matched case-insensitively for ``xt`` targets
    (Docker emits e.g. ``xt target "MASQUERADE"``).
    """
    found: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                k = str(key).lower()
                if k in _NAT_EXPR_KEYS:
                    found.append(
                        {
                            "kind": _NAT_EXPR_KEYS[k],
                            "mechanism": "native",
                            "detail": (
                                value
                                if isinstance(
                                    value,
                                    (Mapping, list, str, int, float, bool, type(None)),
                                )
                                else repr(value)
                            ),
                            "raw": {key: value},
                        }
                    )
                elif k == "xt" and isinstance(value, Mapping):
                    xt_type = str(value.get("type", "")).lower()
                    name = str(value.get("name", ""))
                    canonical = _NAT_XT_TARGETS.get(name.upper())
                    if canonical and xt_type in ("target", "", "match"):
                        found.append(
                            {
                                "kind": canonical,
                                "mechanism": "xt",
                                "detail": value,
                                "raw": {key: value},
                            }
                        )
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    for expr in exprs or []:
        walk(expr)
    return found


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CommandResult:
    """Outcome of a read-only subprocess; never raises."""

    ok: bool
    command: tuple[str, ...]
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None  # e.g. "not-found", "timeout", ...


@dataclass(frozen=True)
class Address:
    """One address configured on an interface."""

    family: str  # "inet" | "inet6"
    local: str
    prefixlen: int | None = None
    scope: str | None = None
    label: str | None = None
    broadcast: str | None = None
    peer: str | None = None
    dynamic: bool = False
    secondary: bool = False
    temporary: bool = False
    tentative: bool = False
    deprecated: bool = False
    dadfailed: bool = False
    noprefixroute: bool = False
    mngtmpaddr: bool = False
    valid_life_time: int | None = None
    preferred_life_time: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def cidr(self) -> str:
        return (
            f"{self.local}/{self.prefixlen}"
            if self.prefixlen is not None
            else self.local
        )

    @property
    def network(self) -> str | None:
        """Canonical network (host bits masked); None if unparseable."""
        if self.prefixlen is None:
            return None
        try:
            return str(ip_network(f"{self.local}/{self.prefixlen}", strict=False))
        except ValueError:
            return None


@dataclass(frozen=True)
class Interface:
    """One network interface device (doc: Interface / devices N:M)."""

    ifindex: int | None
    ifname: str
    altnames: tuple[str, ...] = ()
    kind: str | None = (
        None  # ip `linkinfo.info_kind`, e.g. vlan/bridge/bond/veth/tun/...
    )
    link_type: str | None = None  # kernel link_type, e.g. ether/loopback/tunnel/...
    hardware_address: str | None = None
    broadcast_address: str | None = None
    mtu: int | None = None
    flags: tuple[str, ...] = ()
    operstate: str | None = None
    qdisc: str | None = None
    group: str | None = None
    txqlen: int | None = None
    alias: str | None = None
    promiscuity: int | None = None
    num_tx_queues: int | None = None
    num_rx_queues: int | None = None
    carrier: bool | None = None
    speed_mbit: int | None = None
    duplex: str | None = None
    # device-within-device linkage (doc/DESIGN.md):
    parent: str | None = None  # underlying device (ip `link`, VLAN parent, ...)
    parent_ifindex: int | None = None  # kernel iflink when it differs from ifindex
    peer_ifindex: int | None = None  # veth pair peer ifindex
    peer_name: str | None = None  # resolved veth peer name
    master: str | None = None  # bridge/bond/team/ovs master
    slaves: tuple[str, ...] = ()  # enslaved devices
    link_netnsid: int | None = None
    # ---- stacked-interface hierarchy (doc/DESIGN-interfaces.md) ----
    # independent attributes; read-only from kernel topology.
    stackable: bool = False  # capable of serving as a LOWER device
    stacked: bool = False  # currently has an UPPER device (is lower)
    is_upper_device: bool = False  # currently has >=1 LOWER device
    upper_devices: tuple[
        tuple[str, int | None], ...
    ] = ()  # upper_* refs (this iface is lower); prefer ifindex
    lower_devices: tuple[
        tuple[str, int | None], ...
    ] = ()  # lower_* refs (this iface is upper); prefer ifindex
    # ---- topology relationship + packet traversal semantics ----
    topology: str | None = None
    traversal: str | None = None
    topology_relationship: str | None = None
    traversal_direction: str | None = None
    kind_info: Mapping[str, Any] = field(
        default_factory=dict
    )  # ip `linkinfo.info_data`
    slave_kind: str | None = None  # ip `linkinfo.info_slave_kind`
    slave_info: Mapping[str, Any] = field(
        default_factory=dict
    )  # ip `linkinfo.info_slave_data`
    addresses: tuple[Address, ...] = ()
    physical: bool | None = None  # backed by real hardware (sysfs device)
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_up(self) -> bool:
        return "UP" in self.flags or self.operstate in ("UP", "UNKNOWN")

    @property
    def is_loopback(self) -> bool:
        return "LOOPBACK" in self.flags or self.link_type == "loopback"

    @property
    def is_bridge(self) -> bool:
        return self.kind == "bridge" or self.link_type == "bridge"

    @property
    def is_bond(self) -> bool:
        return self.kind == "bond"

    @property
    def is_vlan_subinterface(self) -> bool:
        return self.kind == "vlan" or (
            self.parent is not None and self.kind not in ("bridge", "bond", "veth")
        )

    @property
    def is_virtual(self) -> bool:
        if self.is_loopback:
            return True
        if self.physical is not None:
            return not self.physical
        return self.kind is not None and self.kind not in ("", "ether", "wlan")

    def ipv4_addresses(self) -> tuple[Address, ...]:
        return tuple(a for a in self.addresses if a.family == "inet")

    def ipv6_addresses(self) -> tuple[Address, ...]:
        return tuple(a for a in self.addresses if a.family == "inet6")


@dataclass(frozen=True)
class DeviceTree:
    """Parent/child + master/slave + peer linkage (devices N:M)."""

    parents: Mapping[str, str] = field(default_factory=dict)  # child -> parent
    children: Mapping[str, tuple[str, ...]] = field(
        default_factory=dict
    )  # parent -> children
    masters: Mapping[str, str] = field(default_factory=dict)  # slave -> master
    slaves: Mapping[str, tuple[str, ...]] = field(
        default_factory=dict
    )  # master -> slaves
    peers: Mapping[str, str] = field(default_factory=dict)  # veth <-> veth
    roots: tuple[str, ...] = ()  # no parent & no master

    def within(self, name: str) -> tuple[str, ...]:
        """All devices contained inside `name`, transitively."""
        seen: list[str] = []
        stack = list(self.children.get(name, ())) + list(self.slaves.get(name, ()))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == name:
                continue
            seen.append(cur)
            stack.extend(self.children.get(cur, ()))
            stack.extend(self.slaves.get(cur, ()))
        return tuple(sorted(seen))


def build_device_tree(interfaces: Sequence[Interface]) -> DeviceTree:
    by_index = {i.ifindex: i.ifname for i in interfaces if i.ifindex is not None}
    names = {i.ifname for i in interfaces}
    parents: dict[str, str] = {}
    masters: dict[str, str] = {}
    peers: dict[str, str] = {}
    for iface in interfaces:
        parent = iface.parent
        if parent and parent in names and parent != iface.ifname:
            parents[iface.ifname] = parent
        if iface.master and iface.master in names and iface.master != iface.ifname:
            masters[iface.ifname] = iface.master
        # veth pair: peer in same namespace resolved via iflink.
        peer_name = iface.peer_name
        if peer_name is None and iface.peer_ifindex is not None:
            peer_name = by_index.get(iface.peer_ifindex)
        if peer_name and peer_name in names and peer_name != iface.ifname:
            peers[iface.ifname] = peer_name
            peers.setdefault(peer_name, iface.ifname)
    children: dict[str, list[str]] = {}
    for child, parent in parents.items():
        children.setdefault(parent, []).append(child)
    slaves: dict[str, list[str]] = {}
    for slave, master in masters.items():
        slaves.setdefault(master, []).append(slave)
    for iface in interfaces:
        for s in iface.slaves:
            slaves.setdefault(iface.ifname, [])
            if s in names and s not in slaves[iface.ifname]:
                slaves[iface.ifname].append(s)
            masters.setdefault(s, iface.ifname)
    roots = tuple(
        sorted(
            i.ifname
            for i in interfaces
            if i.ifname not in parents and i.ifname not in masters
        )
    )
    return DeviceTree(
        parents=dict(parents),
        children={k: tuple(sorted(v)) for k, v in children.items()},
        masters=dict(masters),
        slaves={k: tuple(sorted(v)) for k, v in slaves.items()},
        peers=dict(peers),
        roots=roots,
    )


@dataclass(frozen=True)
class Route:
    """One routing table entry."""

    family: str  # "inet" | "inet6"
    dst: str  # CIDR or "default"
    gateway: str | None = None
    dev: str | None = None
    prefsrc: str | None = None
    metric: int | None = None
    protocol: str | None = None
    scope: str | None = None
    type: str | None = None
    table: str | None = None
    flags: tuple[str, ...] = ()
    multipath: tuple[Mapping[str, Any], ...] = ()
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_default(self) -> bool:
        return self.dst in ("default", "0.0.0.0/0", "::/0")


@dataclass(frozen=True)
class RoutingRule:
    """One `ip rule` policy-routing entry."""

    family: str
    priority: int | None = None
    src: str | None = None
    dst: str | None = None
    table: str | None = None
    fwmark: str | None = None
    iif: str | None = None
    oif: str | None = None
    goto: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BridgePort:
    """One bridge port + spanning-tree port state."""

    name: str
    ifindex: int | None = None
    state: str | None = None  # forwarding/learning/blocking/listening/disabled
    priority: int | None = None
    path_cost: int | None = None
    hairpin: bool | None = None
    bpdu_guard: bool | None = None
    root_block: bool | None = None
    multicast_fast_leave: bool | None = None
    learning: bool | None = None
    flood: bool | None = None
    port_id: str | None = None
    port_no: int | None = None
    designated_port: int | None = None
    designated_cost: int | None = None
    bridge_id: str | None = None
    root_id: str | None = None
    designated_bridge: str | None = None
    designated_root: str | None = None
    isolated: bool | None = None
    backup_port: str | None = None
    config_pending: bool | None = None
    message_age_timer: float | None = None
    forward_delay_timer: float | None = None
    hold_timer: float | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Bridge:
    """A bridge domain + spanning-tree settings."""

    name: str
    ifindex: int | None = None
    ports: tuple[BridgePort, ...] = ()
    bridge_id: str | None = None
    root_id: str | None = None
    stp_enabled: bool | None = None  # STP state
    priority: int | None = None
    hello_time: float | None = None  # seconds
    forward_delay: float | None = None  # seconds
    max_age: float | None = None  # seconds
    ageing_time: float | None = None  # seconds
    root_port: int | None = None
    root_path_cost: int | None = None
    topology_change: bool | None = None
    topology_change_detected: bool | None = None
    vlan_filtering: bool | None = None  # VLAN bridge domains
    vlan_protocol: str | None = None
    vlan_default_pvid: int | None = None
    multicast_snooping: bool | None = None
    multicast_querier: bool | None = None
    nf_call_iptables: bool | None = None  # netfilter visibility
    nf_call_ip6tables: bool | None = None
    nf_call_arptables: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ControllerProcess:
    pid: int | None
    comm: str
    cmdline: str = ""


@dataclass(frozen=True)
class VirtualizationNetwork:
    """A virtualization-managed network + all addresses it maintains."""

    controller: str
    name: str
    bridge: str | None = None
    driver: str | None = None
    forward_mode: str | None = None
    subnets: tuple[str, ...] = ()
    gateways: tuple[str, ...] = ()
    dhcp_ranges: tuple[str, ...] = ()  # "start-end"
    addresses: tuple[str, ...] = ()  # every address used/maintained
    source: str | None = None  # how we learned it
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VirtualizationInstance:
    """A container / virtual machine managed by a controller."""

    controller: str
    name: str
    id: str | None = None
    state: str | None = None
    addresses: tuple[str, ...] = ()
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VirtualizationProvider:
    """A virtualization subsystem + everything Discovery can learn.

    The four identification vectors from doc/SUBSYSTEM-Discovery.md:
    known executable, running processes, controller's state, settings.
    """

    kind: str  # docker | lxc | lxd | libvirt
    executables: Mapping[str, str | None] = field(default_factory=dict)
    executable_found: bool = False
    known_process_names: tuple[str, ...] = ()
    processes: tuple[ControllerProcess, ...] = ()
    process_running: bool = False
    controller_state: Mapping[str, Any] = field(
        default_factory=dict
    )  # raw controller query results
    controller_accessible: bool | None = None
    settings: Mapping[str, Any] = field(
        default_factory=dict
    )  # controller settings read
    networks: tuple[VirtualizationNetwork, ...] = ()
    instances: tuple[VirtualizationInstance, ...] = ()
    addresses: tuple[str, ...] = ()  # aggregated addresses used/maintained
    detected: bool = False  # any positive vector
    notes: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class NatUsage:
    """One masquerading / SNAT / DNAT / redirect / netmap statement."""

    kind: str  # NAT_KINDS
    mechanism: str  # "native" | "xt"
    family: str | None = None
    table: str | None = None
    chain: str | None = None
    chain_type: str | None = None
    hook: str | None = None
    priority_raw: Any = None
    priority_name: str | None = None
    priority_number: int | None = None
    rule_handle: int | None = None
    rule_raw: Mapping[str, Any] = field(default_factory=dict)
    detail: Any = None
    controllers: tuple[str, ...] = ()


@dataclass(frozen=True)
class NftChain:
    """One nftables chain (base or regular)."""

    family: str
    table: str
    name: str
    handle: int | None = None
    base_chain: bool = False
    type: str | None = None  # filter|nat|route
    hook: str | None = None
    priority_raw: Any = None  # verbatim JSON value
    priority_name: str | None = None
    priority_number: int | None = None
    policy: str | None = None  # accept|drop
    dev: str | None = None  # netdev/ingress device binding
    rules: tuple[Mapping[str, Any], ...] = ()
    rule_count: int = 0
    nat_usages: tuple[NatUsage, ...] = ()
    controllers: tuple[str, ...] = ()
    comment: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NftTable:
    """One nftables table."""

    family: str
    name: str
    handle: int | None = None
    flags: tuple[str, ...] = ()
    controllers: tuple[str, ...] = ()
    chains: tuple[NftChain, ...] = ()
    comment: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExistingNftables:
    """Co-existence detection: prior nftables settings on this host."""

    available: bool = False  # `nft` binary found
    nft_binary: str | None = None
    nft_version: str | None = None
    can_list_ruleset: bool = False  # kernel ruleset actually readable
    tables: tuple[NftTable, ...] = ()
    controllers: tuple[str, ...] = ()  # attributed controllers
    base_chains: tuple[NftChain, ...] = ()
    nat_usages: tuple[NatUsage, ...] = ()
    # (family, chain_type, hook) -> sorted occupied priority numbers.
    priorities_by_hook: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    errors: tuple[str, ...] = ()
    raw: Any = None  # verbatim `nft -j list ruleset` output

    def occupied_priorities(
        self, family: str, chain_type: str, hook: str
    ) -> tuple[int, ...]:
        return self.priorities_by_hook.get(f"{family}/{chain_type}/{hook}", ())

    def priority_bounds(
        self, family: str, chain_type: str, hook: str
    ) -> tuple[int | None, int | None]:
        """(min, max) occupied priority for inserting pre/post (doc/DESIGN.md)."""
        occupied = self.occupied_priorities(family, chain_type, hook)
        if not occupied:
            return (None, None)
        return (occupied[0], occupied[-1])

    def controller_tables(self, controller: str) -> tuple[NftTable, ...]:
        return tuple(t for t in self.tables if controller in t.controllers)


@dataclass(frozen=True)
class DiscoveryReport:
    """Everything Discovery knows, JSON-serializable."""

    schema_version: int = SCHEMA_VERSION
    generated_at_unix: float = 0.0
    host: Mapping[str, Any] = field(default_factory=dict)
    interfaces: tuple[Interface, ...] = ()
    device_tree: DeviceTree = field(default_factory=DeviceTree)
    routes: tuple[Route, ...] = ()
    routing_rules: tuple[RoutingRule, ...] = ()
    bridges: tuple[Bridge, ...] = ()
    virtualization: tuple[VirtualizationProvider, ...] = ()
    existing_nftables: ExistingNftables = field(default_factory=ExistingNftables)
    sources: tuple[str, ...] = ()  # which collectors ran
    errors: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))

    def to_json(self, pretty: bool = False) -> str:
        return json.dumps(self.to_dict(), indent=2 if pretty else None, sort_keys=True)


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


# ---------------------------------------------------------------------------
# Read-only subprocess + filesystem helpers
# ---------------------------------------------------------------------------

_SBIN_SEARCH_PATH = ":".join(
    [
        os.environ.get("PATH", ""),
        "/sbin",
        "/usr/sbin",
        "/usr/local/sbin",
        "/bin",
        "/usr/bin",
        "/usr/local/bin",
    ]
)


def _which(name: str) -> str | None:
    """shutil.which + /sbin /usr/sbin fallback (they're not always in PATH)."""
    if os.path.isabs(name):
        return name if (os.path.isfile(name) and os.access(name, os.X_OK)) else None
    return shutil.which(name) or shutil.which(name, path=_SBIN_SEARCH_PATH)


def find_executable(
    names: Iterable[str], extra_paths: Iterable[str] = ()
) -> str | None:
    """First ``_which`` hit for any candidate name; read-only."""
    for name in names:
        path = _which(name)
        if path:
            return path
    for path in extra_paths:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def run_command(command: Sequence[str], timeout: float = 10.0) -> CommandResult:
    """Run a read-only command; capture everything; never raise."""
    cmd = tuple(str(c) for c in command)
    if not cmd:
        return CommandResult(ok=False, command=cmd, error="not-found")
    resolved = _which(cmd[0])
    if resolved is None:
        return CommandResult(ok=False, command=cmd, error="not-found")
    try:
        proc = subprocess.run(
            [resolved, *cmd[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C", "LANG": "C"},
        )
    except FileNotFoundError:
        return CommandResult(ok=False, command=cmd, error="not-found")
    except subprocess.TimeoutExpired:
        return CommandResult(ok=False, command=cmd, error="timeout")
    except PermissionError:
        return CommandResult(ok=False, command=cmd, error="permission")
    except OSError as exc:
        return CommandResult(ok=False, command=cmd, error=f"os-error:{exc}")
    return CommandResult(
        ok=proc.returncode == 0,
        command=cmd,
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        error=None if proc.returncode == 0 else "nonzero-exit",
    )


def _read_text(path: str | os.PathLike[str]) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, ValueError):
        return None


def _read_int(path: str | os.PathLike[str]) -> int | None:
    text = _read_text(path)
    if text is None:
        return None
    try:
        return int(text.strip(), 10)
    except (ValueError, TypeError):
        return None


def _read_flag(path: str | os.PathLike[str]) -> bool | None:
    value = _read_int(path)
    if value is None:
        return None
    return bool(value)


def _read_json_file(path: str | os.PathLike[str]) -> tuple[Any, str | None]:
    text = _read_text(path)
    if text is None:
        return None, "unreadable"
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"invalid-json:{exc}"


# ---------------------------------------------------------------------------
# Interface + address discovery
# ---------------------------------------------------------------------------

IP_BINARY_CANDIDATES = ("ip", "/sbin/ip", "/usr/sbin/ip", "/bin/ip", "/usr/bin/ip")
NFT_BINARY_CANDIDATES = (
    "nft",
    "/sbin/nft",
    "/usr/sbin/nft",
    "/bin/nft",
    "/usr/bin/nft",
)
BRIDGE_BINARY_CANDIDATES = ("bridge", "/sbin/bridge", "/usr/sbin/bridge")

DEFAULT_SYS_CLASS_NET = "/sys/class/net"
DEFAULT_PROC = "/proc"

#: kernel link types that are never "physical hardware".
_VIRTUAL_LINK_TYPES = frozenset(
    {
        "loopback",
        "tunnel",
        "sit",
        "gre",
        "ip6gre",
        "vti",
        "bond",
        "bridge",
        "vlan",
        "dummy",
        "macvlan",
        "macvtap",
        "veth",
        "wireguard",
        "vxlan",
        "geneve",
        "gtp",
        "erspan",
        "ipip",
        "tun",
        "ppp",
        "hdlc",
        "can",
    }
)


def _find_ip_binary(ip_binary: str | None = None) -> str | None:
    if ip_binary:
        return ip_binary if os.path.isfile(ip_binary) else _which(ip_binary)
    return find_executable(IP_BINARY_CANDIDATES)


def parse_ip_addr_json(data: Any) -> dict[str, list[Address]]:
    """Parse `ip -j addr` output -> {ifname: [Address,...]}."""
    out: dict[str, list[Address]] = {}
    entries = data if isinstance(data, list) else []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        ifname = str(entry.get("ifname") or "")
        if not ifname:
            continue
        addresses = out.setdefault(ifname, [])
        addresses.extend(
            _parse_addr_info(entry.get("addr_info") or [], default_label=ifname)
        )
    return out


def _parse_addr_info(addr_info: Any, default_label: str | None = None) -> list[Address]:
    addresses: list[Address] = []
    if not isinstance(addr_info, list):
        return addresses
    for info in addr_info:
        if not isinstance(info, Mapping):
            continue
        local = info.get("local")
        if local is None:
            continue
        family_raw = str(info.get("family", ""))
        family = (
            "inet"
            if family_raw in ("inet", "ipv4", "4")
            else (
                "inet6"
                if family_raw in ("inet6", "ipv6", "6")
                else family_raw or "inet"
            )
        )
        prefixlen = info.get("prefixlen")
        try:
            prefixlen = int(prefixlen) if prefixlen is not None else None
        except (ValueError, TypeError):
            prefixlen = None

        def _int_or_none(v: Any) -> int | None:
            try:
                return int(v)
            except (ValueError, TypeError):
                return None

        addresses.append(
            Address(
                family=family,
                local=str(local),
                prefixlen=prefixlen,
                scope=info.get("scope"),
                label=info.get("label") or default_label,
                broadcast=info.get("broadcast"),
                peer=info.get("peer"),
                dynamic=bool(info.get("dynamic", False)),
                secondary=bool(info.get("secondary", False)),
                temporary=bool(info.get("temporary", False)),
                tentative=bool(info.get("tentative", False)),
                deprecated=bool(info.get("deprecated", False)),
                dadfailed=bool(info.get("dadfailed", False)),
                noprefixroute=bool(info.get("noprefixroute", False)),
                mngtmpaddr=bool(info.get("mngtmpaddr", False)),
                valid_life_time=_int_or_none(info.get("valid_life_time")),
                preferred_life_time=_int_or_none(info.get("preferred_life_time")),
                raw=dict(info),
            )
        )
    return addresses


def parse_ip_link_json(data: Any) -> list[Interface]:
    """Parse `ip -j -d link` output -> [Interface,...] (no addresses)."""
    interfaces: list[Interface] = []
    entries = data if isinstance(data, list) else []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        ifname = str(entry.get("ifname") or "")
        if not ifname:
            continue
        ifindex = entry.get("ifindex")
        try:
            ifindex = int(ifindex) if ifindex is not None else None
        except (ValueError, TypeError):
            ifindex = None
        iflink = entry.get("iflink")
        try:
            iflink = int(iflink) if iflink is not None else None
        except (ValueError, TypeError):
            iflink = None
        linkinfo = entry.get("linkinfo") or {}
        if not isinstance(linkinfo, Mapping):
            linkinfo = {}
        info_kind = linkinfo.get("info_kind")
        info_data = linkinfo.get("info_data") or {}
        if not isinstance(info_data, Mapping):
            info_data = {}
        slave_data = linkinfo.get("info_slave_data") or {}
        if not isinstance(slave_data, Mapping):
            slave_data = {}
        kind_info = dict(info_data)
        # address-info carried inline by `ip -j addr` style output.
        inline_addresses = _parse_addr_info(
            entry.get("addr_info") or [], default_label=ifname
        )
        parent = entry.get("link") or kind_info.get("link") or None
        # VLAN-style kinds name their parent device; some ip versions use
        # `link`, some put it in info_data.
        if parent is not None:
            parent = str(parent)
        slaves = tuple(str(s) for s in (entry.get("slaves") or []) if s)
        peer_ifindex = None
        if (
            iflink is not None
            and ifindex is not None
            and iflink != ifindex
            and parent is None
        ):
            # veth peering: iflink points at the peer on the same host.
            peer_ifindex = iflink

        def _int_or_none(v: Any) -> int | None:
            try:
                return int(v)
            except (ValueError, TypeError):
                return None

        interfaces.append(
            Interface(
                ifindex=ifindex,
                ifname=ifname,
                altnames=tuple(str(a) for a in (entry.get("altnames") or [])),
                kind=(str(info_kind) if info_kind else None),
                link_type=(str(entry["link_type"]) if entry.get("link_type") else None),
                hardware_address=entry.get("address"),
                broadcast_address=entry.get("broadcast"),
                mtu=_int_or_none(entry.get("mtu")),
                flags=tuple(str(f) for f in (entry.get("flags") or [])),
                operstate=entry.get("operstate"),
                qdisc=entry.get("qdisc"),
                group=entry.get("group"),
                txqlen=_int_or_none(entry.get("txqlen")),
                alias=entry.get("ifalias"),
                promiscuity=_int_or_none(entry.get("promiscuity")),
                num_tx_queues=_int_or_none(entry.get("num_tx_queues")),
                num_rx_queues=_int_or_none(entry.get("num_rx_queues")),
                parent=parent,
                parent_ifindex=iflink if iflink != ifindex else None,
                peer_ifindex=peer_ifindex,
                master=(str(entry["master"]) if entry.get("master") else None),
                slaves=slaves,
                link_netnsid=_int_or_none(entry.get("link_netnsid")),
                kind_info=kind_info,
                slave_kind=(
                    str(linkinfo["info_slave_kind"])
                    if linkinfo.get("info_slave_kind")
                    else None
                ),
                slave_info=dict(slave_data),
                addresses=tuple(inline_addresses),
                raw=dict(entry),
            )
        )
    return interfaces


def _sysfs_link_refs(
    base: str, prefix: str, sys_class_net: str
) -> list[tuple[str, int | None]]:
    """Read /sys/class/net/<iface>/<prefix>* symlinks -> [(name, ifindex)]."""
    refs: list[tuple[str, int | None]] = []
    try:
        entries = os.listdir(base)
    except OSError:
        return refs
    for entry in entries:
        if not entry.startswith(prefix):
            continue
        try:
            target = os.path.basename(os.readlink(os.path.join(base, entry)))
        except OSError:
            target = entry[len(prefix) :]
        if not target:
            continue
        ifindex = _read_int(os.path.join(sys_class_net, target, "ifindex"))
        refs.append((target, ifindex))
    return sorted(refs, key=lambda r: (r[1] if r[1] is not None else 1 << 30, r[0]))


def _is_stackable(
    ifname: str, kind: str | None, link_type: str | None, flags=()
) -> bool:
    """Capable of serving as a lower device for another network device."""
    if ifname == "lo":
        return False
    if (link_type or "") == "loopback" or "LOOPBACK" in flags:
        return False
    if (kind or "") == "loopback":
        return False
    return True


# ---------------------------------------------------------------------------
# topology relationship + packet traversal semantics (seed table)
# ---------------------------------------------------------------------------
INTERFACE_TOPOLOGY: Mapping[str, tuple[str, str, str, str]] = {
    "bridge": (
        "many-lower-to-one-upper",
        "bidirectional",
        "Many lower → one upper",
        "Bidirectional",
    ),
    "bond": (
        "many-lower-to-one-upper",
        "bidirectional",
        "Many lower → one upper",
        "Bidirectional",
    ),
    "vlan": ("lower-to-upper", "bidirectional", "Lower → upper", "Bidirectional"),
    "macvlan": ("lower-to-upper", "bidirectional", "Lower → upper", "Bidirectional"),
    "tap": (
        "lower<->upper",
        "primarily-permissive-policy-dependent",
        "Lower ↔ upper",
        "Primarily permissive, policy-dependent",
    ),
    "tun": (
        "lower<->upper",
        "primarily-permissive-policy-dependent",
        "Lower ↔ upper",
        "Primarily permissive, policy-dependent",
    ),
    "vxlan": (
        "underlay<->overlay",
        "bidirectional-encapsulated",
        "Underlay ↔ overlay",
        "Bidirectional, encapsulated",
    ),
}


def _kind_str(kind: str | None, kind_info: Mapping[str, Any] | None = None) -> str:
    k = (kind or "").lower()
    info = kind_info or {}
    subtype = str(info.get("type") or info.get("link_type") or "").lower()
    if k in ("tun", "tap"):
        if subtype == "tap" or k == "tap":
            return "tap"
        return "tun"
    return k


def interface_topology_traversal(kind, kind_info=None):
    """(topology, traversal, topology_text, traversal_text)."""
    return INTERFACE_TOPOLOGY.get(_kind_str(kind, kind_info), (None, None, None, None))


# ---------------------------------------------------------------------------
# `bridge fdb list` — exact lower->upper forwarding DB; inverted upper->{lower}
# ---------------------------------------------------------------------------


def _find_bridge_binary() -> str | None:
    return find_executable(BRIDGE_BINARY_CANDIDATES)


def read_fdb(
    sys_class_net: str = DEFAULT_SYS_CLASS_NET, timeout: float = 5.0
) -> list[dict]:
    """Read-only `bridge fdb list` -> raw entries.

    Each entry maps a MAC to `dev` (lower port) + optional `master` (upper
    bridge); `self` entries have no `master`. Lower->upper only; invert with
    `fdb_upper_to_lower`.
    """
    bridge = _find_bridge_binary()
    if not bridge:
        return []
    # JSON first
    try:
        proc = subprocess.run(
            [bridge, "-j", "fdb", "list"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C"},
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            if isinstance(data, list):
                return [e for e in data if isinstance(e, dict)]
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        pass
    # text fallback
    entries: list[dict] = []
    try:
        proc = subprocess.run(
            [bridge, "fdb", "list"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C"},
        )
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) < 3 or parts[1] != "dev":
                continue
            mac = parts[0]
            dev = parts[2]
            master = None
            if "master" in parts:
                mi = parts.index("master")
                if mi + 1 < len(parts):
                    master = parts[mi + 1]
            flags = [
                p
                for p in parts[3:]
                if p
                not in (
                    "master",
                    master,
                    "vlan",
                    "1",
                    "offload",
                    "router",
                    "extern_learn",
                    "local",
                )
                and not p.isdigit()
            ]
            entries.append(
                {
                    "mac": mac,
                    "ifname": dev,
                    "master": master,
                    "flags": flags + (["self"] if "self" in parts else []),
                    "state": "permanent" if "permanent" in parts else "dynamic",
                }
            )
    except (OSError, subprocess.SubprocessError):
        pass
    return entries


def _ifindex_of(sys_class_net: str, name: str) -> int | None:
    return _read_int(os.path.join(sys_class_net, name, "ifindex"))


def fdb_lower_to_upper(
    sys_class_net: str = DEFAULT_SYS_CLASS_NET, timeout: float = 5.0
) -> list[tuple[str, int | None, str, int | None]]:
    """`bridge fdb list` inventory: (lower_name, lower_ifindex, upper_name, upper_ifindex).

    `bridge fdb list` only lists lower->upper; `self` entries (no master) skipped.
    """
    out: list[tuple[str, int | None, str, int | None]] = []
    for e in read_fdb(sys_class_net, timeout=timeout):
        lower = e.get("ifname") or e.get("dev")
        upper = e.get("master")
        if not lower or not upper or lower == upper:
            continue
        out.append(
            (
                str(lower),
                _ifindex_of(sys_class_net, str(lower)),
                str(upper),
                _ifindex_of(sys_class_net, str(upper)),
            )
        )
    return out


def fdb_upper_to_lower(
    sys_class_net: str = DEFAULT_SYS_CLASS_NET, timeout: float = 5.0
) -> dict[str, set[str]]:
    """**Matrix remap**: `lower->upper` fdb list inverted to `upper -> {lower}`.

    UX column-4 needs, for a device-based topology (`upper`), the set of
    non-eliminated `lower` devices actually mapped to it.
    """
    mapping: dict[str, set[str]] = {}
    for lower, _li, upper, _ui in fdb_lower_to_upper(sys_class_net, timeout=timeout):
        mapping.setdefault(upper, set()).add(lower)
    return mapping


def _augment_stacked(
    interfaces: list[Interface], sys_class_net: str
) -> list[Interface]:
    """Mark each interface with upper/lower/stackable (DESIGN-interfaces.md).

    lower_* = this iface is upper; upper_* = this iface is lower. References
    are (name, ifindex) pairs. Independent attributes; read-only.
    """
    out: list[Interface] = []
    # `bridge fdb list` exact lower<->upper; inverted matrix upper->{lower}.
    _fdb_low_up = fdb_lower_to_upper(sys_class_net)
    _fdb_up_low = fdb_upper_to_lower(sys_class_net)
    _fdb_up_idx = {u: _ifindex_of(sys_class_net, u) for u in _fdb_up_low}
    for iface in interfaces:
        base = os.path.join(sys_class_net, iface.ifname)
        lower = _sysfs_link_refs(base, "lower_", sys_class_net)
        upper = _sysfs_link_refs(base, "upper_", sys_class_net)
        # fall back to known master/slave relationships
        if not upper and iface.master:
            upper = list(upper) + [(iface.master, None)]
        if not lower and iface.slaves:
            lower = list(lower) + [(s, None) for s in iface.slaves]
        # merge `bridge fdb list` exact lower<->upper (non-eliminated inventory)
        nm = iface.ifname
        for ln, _li, un, _ui in _fdb_low_up:
            if ln == nm and (un, _ui) not in upper:
                upper = upper + [(un, _ui)]  # this iface is lower
            if un == nm and (ln, _li) not in lower:
                lower = lower + [(ln, _li)]  # this iface is upper
        # fdb upper->{lower} matrix remap
        for ln in _fdb_up_low.get(nm, ()):  # nm is upper
            if not any(l[0] == ln for l in lower):
                lower = lower + [(ln, _ifindex_of(sys_class_net, ln))]
        for un in {u for (l, _li, u, _ui) in _fdb_low_up if l == nm}:  # nm is lower
            if not any(u[0] == un for u in upper):
                upper = upper + [(un, _fdb_up_idx.get(un))]
        out.append(
            Interface(
                **{
                    **iface.__dict__,
                    "stackable": _is_stackable(
                        iface.ifname, iface.kind, iface.link_type, iface.flags
                    ),
                    "stacked": bool(upper),
                    "is_upper_device": bool(lower),
                    "upper_devices": tuple(upper),
                    "lower_devices": tuple(lower),
                    "topology": interface_topology_traversal(
                        iface.kind, iface.kind_info
                    )[0],
                    "traversal": interface_topology_traversal(
                        iface.kind, iface.kind_info
                    )[1],
                    "topology_relationship": interface_topology_traversal(
                        iface.kind, iface.kind_info
                    )[2],
                    "traversal_direction": interface_topology_traversal(
                        iface.kind, iface.kind_info
                    )[3],
                }
            )
        )
    return out


def _sysfs_interfaces(sys_class_net: str) -> list[Interface]:
    """Fallback interface enumeration straight from /sys/class/net."""
    interfaces: list[Interface] = []
    try:
        names = sorted(os.listdir(sys_class_net))
    except OSError:
        return interfaces
    for name in names:
        base = os.path.join(sys_class_net, name)
        if not os.path.isdir(base):
            continue
        hw = _read_text(os.path.join(base, "address"))
        bcast = _read_text(os.path.join(base, "broadcast"))
        ifindex = _read_int(os.path.join(base, "ifindex"))
        iflink = _read_int(os.path.join(base, "iflink"))
        flags_text = _read_text(os.path.join(base, "flags"))
        flags_num = (
            int(flags_text, 16) if flags_text and flags_text.startswith("0x") else None
        )
        # Linux IFF_* flags (subset).
        flag_names = _if_flags_from_bits(flags_num) if flags_num is not None else ()
        operstate = _read_text(os.path.join(base, "operstate"))
        master_link = None
        try:
            master_link = os.path.basename(os.readlink(os.path.join(base, "master")))
        except OSError:
            master_link = None
        parent = None
        # kernel exposes `lower_<something>` symlinks for linked devices;
        # scan rather than assuming the exact name.
        try:
            for entry in os.listdir(base):
                if entry.startswith("lower_"):
                    parent = (
                        os.path.basename(os.readlink(os.path.join(base, entry))) or None
                    )
                    break
        except OSError:
            parent = None
        physical = os.path.exists(os.path.join(base, "device"))
        link_type_num = _read_int(os.path.join(base, "type"))
        interfaces.append(
            Interface(
                ifindex=ifindex,
                ifname=name,
                kind=None,
                link_type=_kernel_link_type(link_type_num),
                hardware_address=hw,
                broadcast_address=bcast,
                mtu=_read_int(os.path.join(base, "mtu")),
                flags=flag_names,
                operstate=operstate.upper() if operstate else None,
                txqlen=_read_int(os.path.join(base, "tx_queue_len")),
                alias=_read_text(os.path.join(base, "ifalias")) or None,
                parent_ifindex=(
                    iflink
                    if (
                        iflink is not None and ifindex is not None and iflink != ifindex
                    )
                    else None
                ),
                master=master_link,
                parent=parent,
                physical=physical,
                carrier=_read_flag(os.path.join(base, "carrier")),
                speed_mbit=_read_int(os.path.join(base, "speed")),
                duplex=_read_text(os.path.join(base, "duplex")),
                raw={"source": "sysfs", "path": base},
            )
        )
    return _augment_stacked(interfaces, sys_class_net)


# Linux IFF_* bits (include/uapi/linux/if.h).
_KERNEL_IFF = (
    (0x1, "UP"),
    (0x2, "BROADCAST"),
    (0x4, "DEBUG"),
    (0x8, "LOOPBACK"),
    (0x10, "POINTOPOINT"),
    (0x20, "NOTRAILERS"),
    (0x40, "RUNNING"),
    (0x80, "NOARP"),
    (0x100, "PROMISC"),
    (0x200, "ALLMULTI"),
    (0x400, "MASTER"),
    (0x800, "SLAVE"),
    (0x1000, "MULTICAST"),
    (0x2000, "PORTSEL"),
    (0x4000, "AUTOMEDIA"),
    (0x8000, "DYNAMIC"),
    (0x10000, "LOWER_UP"),
    (0x20000, "DORMANT"),
    (0x40000, "ECHO"),
)


def _if_flags_from_bits(bits: int | None) -> tuple[str, ...]:
    if bits is None:
        return ()
    return tuple(name for mask, name in _KERNEL_IFF if bits & mask)


def _kernel_link_type(type_num: int | None) -> str | None:
    # ARPHRD_* (subset).
    table = {
        0: "void",
        1: "ether",
        2: "eether",
        3: "ax25",
        4: "pronet",
        5: "chaos",
        6: "ieee802",
        7: "arcnet",
        8: "appletlk",
        15: "dlci",
        19: "atm",
        23: "metricom",
        24: "ieee1394",
        27: "eui64",
        32: "infiniband",
        256: "slip",
        257: "cslip",
        258: "slip6",
        259: "cslip6",
        260: "rsrvd",
        264: "adapt",
        272: "rose",
        273: "x25",
        274: "hwx25",
        275: "ppp",
        276: "cisco",
        280: "lapb",
        281: "ddcmp",
        282: "rawhdlc",
        283: "tunnel",
        284: "tunnel6",
        285: "frad",
        286: "skip",
        287: "loopback",
        288: "localtlk",
        289: "fddi",
        290: "bif",
        291: "sit",
        292: "ipddp",
        293: "ipgre",
        294: "pimreg",
        295: "hippi",
        296: "ash",
        297: "econet",
        298: "irda",
        299: "fcpp",
        300: "fcal",
        301: "hippiarp",
        302: "fcfabric",
        303: "ieee802_tr",
        304: "ieee80211",
        305: "ieee80211_prism",
        306: "ieee80211_radiotap",
        307: "ieee802154",
        308: "ieee802154_monitor",
        309: "phonet",
        310: "ieee802154_phy",
        311: "caif",
        312: "ip6gre",
        313: "netlink",
        314: "6lowpan",
        315: "vsockmon",
        772: "loopback",
    }
    if type_num is None:
        return None
    return table.get(type_num, f"arphrd_{type_num}")


def discover_addresses(
    *,
    ip_binary: str | None = None,
    sys_class_net: str = DEFAULT_SYS_CLASS_NET,
    timeout: float = 10.0,
) -> dict[str, tuple[Address, ...]]:
    """Addresses used on each network interface device.

    Primary source: ``ip -j addr``.  Fallback (no `ip` binary or failure):
    per-interface ``ioctl(SIOCGIFADDR/SIOCGIFNETMASK/SIOCGIFBRDADDR)`` for
    IPv4 + ``/proc/net/if_inet6`` for IPv6 + sysfs.
    """
    ip = _find_ip_binary(ip_binary)
    if ip:
        result = run_command([ip, "-j", "addr"], timeout=timeout)
        if result.ok and result.stdout.strip():
            try:
                parsed = parse_ip_addr_json(json.loads(result.stdout))
                return {name: tuple(addrs) for name, addrs in parsed.items()}
            except json.JSONDecodeError:
                pass
    return _addresses_fallback(sys_class_net=sys_class_net)


def _addresses_fallback(sys_class_net: str) -> dict[str, tuple[Address, ...]]:
    out: dict[str, list[Address]] = {}
    # IPv4 via ioctl on a datagram socket (no privileges needed).
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        sock = None
    try:
        names = sorted(os.listdir(sys_class_net))
    except OSError:
        names = [n for _, n in socket.if_nameindex()]
    import fcntl  # Linux-only; guarded.

    SIOCGIFADDR = 0x8915
    SIOCGIFNETMASK = 0x891B
    SIOCGIFBRDADDR = 0x8919
    for name in names:
        addrs: list[Address] = out.setdefault(name, [])
        if sock is not None:
            try:
                packed = struct.pack("256s", name.encode("utf-8", "ignore")[:15])
                addr = socket.inet_ntoa(
                    fcntl.ioctl(sock.fileno(), SIOCGIFADDR, packed)[20:24]
                )
                try:
                    mask = socket.inet_ntoa(
                        fcntl.ioctl(sock.fileno(), SIOCGIFNETMASK, packed)[20:24]
                    )
                    prefixlen = _netmask_to_prefix(mask)
                except OSError:
                    prefixlen = None
                try:
                    brd = socket.inet_ntoa(
                        fcntl.ioctl(sock.fileno(), SIOCGIFBRDADDR, packed)[20:24]
                    )
                except OSError:
                    brd = None
                addrs.append(
                    Address(
                        family="inet",
                        local=addr,
                        prefixlen=prefixlen,
                        scope="host" if addr.startswith("127.") else "global",
                        broadcast=brd,
                        label=name,
                        raw={"source": "ioctl"},
                    )
                )
            except OSError:
                pass
    if sock is not None:
        sock.close()
    # IPv6 via /proc/net/if_inet6.
    proc6 = _read_text(os.path.join(DEFAULT_PROC, "net", "if_inet6"))
    if proc6:
        for line in proc6.splitlines():
            parts = line.split()
            if len(parts) < 6:
                continue
            hexaddr, _ifindex, plen_hex, scope_hex, _flags, name = parts[:6]
            try:
                addr = socket.inet_ntop(socket.AF_INET6, bytes.fromhex(hexaddr))
                prefixlen = int(plen_hex, 16)
            except ValueError:
                continue
            scope_num = int(scope_hex, 16)
            scope = (
                "host"
                if scope_num == 0x10
                else ("link" if scope_num == 0x20 else "global")
            )
            out.setdefault(name, []).append(
                Address(
                    family="inet6",
                    local=addr,
                    prefixlen=prefixlen,
                    scope=scope,
                    label=name,
                    raw={"source": "proc-net-if_inet6"},
                )
            )
    return {k: tuple(v) for k, v in out.items()}


def _netmask_to_prefix(mask: str) -> int | None:
    try:
        packed = socket.inet_aton(mask)
        return bin(struct.unpack("!I", packed)[0]).count("1")
    except OSError:
        return None


def discover_interfaces(
    *,
    ip_binary: str | None = None,
    sys_class_net: str = DEFAULT_SYS_CLASS_NET,
    timeout: float = 10.0,
    with_addresses: bool = True,
) -> list[Interface]:
    """Identify all network interface devices in current host."""
    ip = _find_ip_binary(ip_binary)
    interfaces: list[Interface] = []
    used_source = "sysfs"
    if ip:
        result = run_command([ip, "-j", "-d", "link"], timeout=timeout)
        if result.ok and result.stdout.strip():
            try:
                interfaces = parse_ip_link_json(json.loads(result.stdout))
                used_source = "ip-json"
            except json.JSONDecodeError:
                interfaces = []
    if not interfaces:
        interfaces = _sysfs_interfaces(sys_class_net)
        used_source = "sysfs"
    else:
        # Enrich sysfs-only facts (physical backing, carrier, speed, ...).
        sysfs = {i.ifname: i for i in _sysfs_interfaces(sys_class_net)}
        enriched: list[Interface] = []
        for iface in interfaces:
            s = sysfs.get(iface.ifname)
            if s is None:
                enriched.append(iface)
                continue
            enriched.append(
                Interface(
                    **{
                        **iface.__dict__,
                        "physical": s.physical,
                        "carrier": (
                            iface.carrier if iface.carrier is not None else s.carrier
                        ),
                        "speed_mbit": (
                            iface.speed_mbit
                            if iface.speed_mbit is not None
                            else s.speed_mbit
                        ),
                        "duplex": iface.duplex or s.duplex,
                        "parent": iface.parent or s.parent,
                    }
                )
            )
        interfaces = enriched
    if with_addresses:
        address_map = discover_addresses(
            ip_binary=ip_binary, sys_class_net=sys_class_net, timeout=timeout
        )
        merged: list[Interface] = []
        for iface in interfaces:
            extra = address_map.get(iface.ifname, ())
            combined = tuple(iface.addresses) + tuple(
                a
                for a in extra
                if (a.family, a.local, a.prefixlen)
                not in {(x.family, x.local, x.prefixlen) for x in iface.addresses}
            )
            merged.append(Interface(**{**iface.__dict__, "addresses": combined}))
        interfaces = merged
    # Resolve veth peer names by ifindex.
    by_index = {i.ifindex: i.ifname for i in interfaces if i.ifindex is not None}
    resolved: list[Interface] = []
    for iface in interfaces:
        peer_name = iface.peer_name or (
            by_index.get(iface.peer_ifindex) if iface.peer_ifindex is not None else None
        )
        resolved.append(Interface(**{**iface.__dict__, "peer_name": peer_name}))
    interfaces = sorted(
        resolved,
        key=lambda i: (i.ifindex if i.ifindex is not None else 1 << 30, i.ifname),
    )
    _ = used_source
    return _augment_stacked(interfaces, sys_class_net)


# ---------------------------------------------------------------------------
# Route discovery
# ---------------------------------------------------------------------------


def parse_ip_route_json(data: Any, family: str) -> list[Route]:
    """Parse `ip -j route` output -> [Route,...]."""
    routes: list[Route] = []
    entries = data if isinstance(data, list) else []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        dst = entry.get("dst", "default")
        if dst is None:
            dst = "default"
        multipath = entry.get("nexthops") or []
        if not isinstance(multipath, list):
            multipath = []

        def _int_or_none(v: Any) -> int | None:
            try:
                return int(v)
            except (ValueError, TypeError):
                return None

        routes.append(
            Route(
                family=family,
                dst=str(dst),
                gateway=entry.get("gateway"),
                dev=entry.get("dev"),
                prefsrc=entry.get("prefsrc"),
                metric=_int_or_none(entry.get("metric")),
                protocol=entry.get("protocol"),
                scope=entry.get("scope"),
                type=entry.get("type"),
                table=entry.get("table"),
                flags=tuple(str(f) for f in (entry.get("flags") or [])),
                multipath=tuple(dict(m) for m in multipath if isinstance(m, Mapping)),
                raw=dict(entry),
            )
        )
    return routes


def parse_ip_rule_json(data: Any, family: str) -> list[RoutingRule]:
    """Parse `ip -j rule` output -> [RoutingRule,...]."""
    rules: list[RoutingRule] = []
    entries = data if isinstance(data, list) else []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue

        def _int_or_none(v: Any) -> int | None:
            try:
                return int(v)
            except (ValueError, TypeError):
                return None

        rules.append(
            RoutingRule(
                family=family,
                priority=_int_or_none(
                    entry.get("priority")
                    if entry.get("priority") is not None
                    else entry.get("pref")
                ),
                src=entry.get("src"),
                dst=entry.get("dst"),
                table=entry.get("table"),
                fwmark=entry.get("fwmark"),
                iif=entry.get("iif"),
                oif=entry.get("oif"),
                goto=_int_or_none(entry.get("goto")),
                raw=dict(entry),
            )
        )
    return rules


def _routes_from_proc(default_route_table: str = "main") -> list[Route]:
    """Fallback route discovery from /proc/net/route + /proc/net/ipv6_route."""
    routes: list[Route] = []
    proc = DEFAULT_PROC
    v4 = _read_text(os.path.join(proc, "net", "route"))
    if v4:
        lines = v4.splitlines()
        for line in lines[1:]:
            parts = line.split()
            if len(parts) < 11:
                continue
            dev, dest_hex, gw_hex, flags_hex, _refcnt, _use, metric_s, mask_hex = parts[
                :8
            ]
            try:
                dest = socket.inet_ntoa(struct.pack("<I", int(dest_hex, 16)))
                gw = socket.inet_ntoa(struct.pack("<I", int(gw_hex, 16)))
                mask = socket.inet_ntoa(struct.pack("<I", int(mask_hex, 16)))
                prefixlen = _netmask_to_prefix(mask)
                metric = int(metric_s)
            except (ValueError, OSError):
                continue
            dst = (
                "default"
                if dest == "0.0.0.0" and prefixlen == 0
                else (dest if prefixlen == 32 else f"{dest}/{prefixlen}")
            )
            routes.append(
                Route(
                    family="inet",
                    dst=dst,
                    gateway=gw if gw != "0.0.0.0" else None,
                    dev=dev,
                    metric=metric,
                    table=default_route_table,
                    raw={"source": "proc-net-route", "flags": flags_hex},
                )
            )
    v6 = _read_text(os.path.join(proc, "net", "ipv6_route"))
    if v6:
        for line in v6.splitlines():
            parts = line.split()
            if len(parts) < 10:
                continue
            try:
                dest = socket.inet_ntop(socket.AF_INET6, bytes.fromhex(parts[0]))
                plen = int(parts[1], 16)
                gw = socket.inet_ntop(socket.AF_INET6, bytes.fromhex(parts[4]))
                metric = int(parts[5], 16)
            except ValueError:
                continue
            dev = parts[9]
            dst = (
                "default"
                if plen == 0 and dest == "::"
                else (dest if plen == 128 else f"{dest}/{plen}")
            )
            routes.append(
                Route(
                    family="inet6",
                    dst=dst,
                    gateway=gw if gw != "::" else None,
                    dev=dev,
                    metric=metric,
                    table=default_route_table,
                    raw={"source": "proc-net-ipv6_route"},
                )
            )
    return routes


def discover_routes(
    *,
    ip_binary: str | None = None,
    timeout: float = 10.0,
    table: str = "all",
) -> tuple[list[Route], list[RoutingRule]]:
    """Maintain a route table: routes (+ policy-routing rules).

    ``table="all"`` asks `ip` for every routing table; rule output is
    best-effort.  Falls back to /proc parsing when `ip` is unavailable.
    """
    ip = _find_ip_binary(ip_binary)
    routes: list[Route] = []
    rules: list[RoutingRule] = []
    if ip:
        for family, fam_flag in (("inet", "-4"), ("inet6", "-6")):
            args = [ip, "-j", fam_flag, "route", "show", "table", table]
            result = run_command(args, timeout=timeout)
            if result.ok and result.stdout.strip():
                try:
                    routes.extend(
                        parse_ip_route_json(json.loads(result.stdout), family)
                    )
                except json.JSONDecodeError:
                    pass
            rresult = run_command([ip, "-j", fam_flag, "rule"], timeout=timeout)
            if rresult.ok and rresult.stdout.strip():
                try:
                    rules.extend(parse_ip_rule_json(json.loads(rresult.stdout), family))
                except json.JSONDecodeError:
                    pass
        if routes:
            return routes, rules
    return _routes_from_proc(), rules


# ---------------------------------------------------------------------------
# Bridge discovery
# ---------------------------------------------------------------------------


def _parse_float(v: Any) -> float | None:
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def _parse_int(v: Any) -> int | None:
    try:
        return int(str(v).strip(), 0)
    except (ValueError, TypeError):
        return None


def _clk_tck() -> int:
    try:
        return int(os.sysconf("SC_CLK_TCK"))
    except (ValueError, TypeError, OSError, AttributeError):
        return 100


def _ticks_to_seconds(v: Any) -> float | None:
    """Kernel STP bridge timers are in clock ticks (1/SC_CLK_TCK s)."""
    f = _parse_float(v)
    if f is None:
        return None
    tck = _clk_tck() or 100
    return f / tck


def _parse_bool(v: Any) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "on", "enabled"):
        return True
    if s in ("0", "false", "no", "off", "disabled"):
        return False
    return None


def discover_bridges(
    *,
    interfaces: Sequence[Interface] | None = None,
    ip_binary: str | None = None,
    sys_class_net: str = DEFAULT_SYS_CLASS_NET,
    bridge_binary: str | None = None,
    timeout: float = 10.0,
) -> list[Bridge]:
    """Identify all bridge ports, bridge domains, and spanning tree settings.

    Sources (merged, never requiring root):
      * `ip -j -d link` (bridge + per-port `info_slave_data`),
      * `/sys/class/net/<br>/bridge/*` (STP state, timers, ids, VLAN, mcast,
        netfilter-call flags),
      * `/sys/class/net/<br>/brif/<port>/*` (per-port STP fallback),
      * `bridge -j link show` / `bridge -j vlan show` if the `bridge`
        binary exists (best effort).
    """
    if interfaces is None:
        interfaces = discover_interfaces(
            ip_binary=ip_binary,
            sys_class_net=sys_class_net,
            timeout=timeout,
            with_addresses=False,
        )
    by_name = {i.ifname: i for i in interfaces}
    bridge_names = sorted(i.ifname for i in interfaces if i.is_bridge)
    bridges: list[Bridge] = []
    bb = bridge_binary or find_executable(BRIDGE_BINARY_CANDIDATES)
    for name in bridge_names:
        iface = by_name[name]
        base = os.path.join(sys_class_net, name)
        bdir = os.path.join(base, "bridge")
        sysfs_info = _read_sysfs_bridge(bdir) if os.path.isdir(bdir) else {}
        info = {**sysfs_info, **(dict(iface.kind_info or {}))}
        brif = os.path.join(base, "brif")
        port_names = sorted(os.listdir(brif)) if os.path.isdir(brif) else []
        ports_by_name: dict[str, BridgePort] = {}
        # members from master linkage on other interfaces.
        member_names = set(port_names)
        member_names.update(i.ifname for i in interfaces if i.master == name)
        # `ip -j -d link` info_slave_data for ports.
        slave_by_name = {i.ifname: i for i in interfaces if i.master == name}
        for port_name in sorted(member_names):
            slave_iface = slave_by_name.get(port_name)
            slave = (
                dict(slave_iface.slave_info)
                if slave_iface and slave_iface.slave_info
                else {}
            )
            port_dir = os.path.join(brif, port_name)
            sys_port = _read_sysfs_port(port_dir) if os.path.isdir(port_dir) else {}
            merged = {**sys_port, **slave}
            ports_by_name[port_name] = BridgePort(
                name=port_name,
                ifindex=(
                    slave_iface.ifindex
                    if slave_iface
                    else (
                        by_name.get(port_name).ifindex if port_name in by_name else None
                    )
                ),
                state=merged.get("state"),
                priority=_parse_int(merged.get("priority")),
                path_cost=_parse_int(merged.get("cost", merged.get("path_cost"))),
                hairpin=_parse_bool(merged.get("hairpin")),
                bpdu_guard=_parse_bool(merged.get("guard", merged.get("bpdu_guard"))),
                root_block=_parse_bool(merged.get("root_block")),
                multicast_fast_leave=_parse_bool(
                    merged.get("fastleave", merged.get("multicast_fast_leave"))
                ),
                learning=_parse_bool(merged.get("learning")),
                flood=_parse_bool(merged.get("flood")),
                port_id=(merged.get("id") or merged.get("port_id")),
                port_no=_parse_int(merged.get("no", merged.get("port_no"))),
                designated_port=_parse_int(merged.get("designated_port")),
                designated_cost=_parse_int(merged.get("designated_cost")),
                bridge_id=merged.get("bridge_id"),
                root_id=merged.get("root_id"),
                designated_bridge=merged.get("designated_bridge"),
                designated_root=merged.get("designated_root"),
                isolated=_parse_bool(merged.get("isolated")),
                backup_port=merged.get("backup_port"),
                config_pending=_parse_bool(merged.get("config_pending")),
                message_age_timer=_parse_float(merged.get("message_age_timer")),
                forward_delay_timer=_parse_float(merged.get("forward_delay_timer")),
                hold_timer=_parse_float(merged.get("hold_timer")),
                raw=merged,
            )
        # optional `bridge` tool data; `bridge link show` lists every
        # bridge port, so filter by master == this bridge.
        if bb:
            r = run_command([bb, "-j", "link", "show"], timeout=timeout)
            if r.ok and r.stdout.strip():
                try:
                    _merge_bridge_tool_link(
                        ports_by_name, json.loads(r.stdout), master=name
                    )
                except json.JSONDecodeError:
                    pass
        # `bridge vlan show` output (non-JSON) best effort for VLAN domains.
        vlan_details: list[str] = []
        if bb:
            r = run_command([bb, "vlan", "show", name], timeout=timeout)
            if r.ok:
                vlan_details = [
                    ln.strip() for ln in r.stdout.splitlines() if ln.strip()
                ]
        stp_state = _parse_bool(info.get("stp_state", info.get("stp")))
        bridges.append(
            Bridge(
                name=name,
                ifindex=iface.ifindex,
                ports=tuple(ports_by_name[k] for k in sorted(ports_by_name)),
                bridge_id=info.get("bridge_id"),
                root_id=info.get("root_id"),
                stp_enabled=stp_state,
                priority=_parse_int(info.get("priority")),
                hello_time=_ticks_to_seconds(info.get("hello_time")),
                forward_delay=_ticks_to_seconds(info.get("forward_delay")),
                max_age=_ticks_to_seconds(info.get("max_age")),
                ageing_time=_ticks_to_seconds(info.get("ageing_time")),
                root_port=_parse_int(info.get("root_port")),
                root_path_cost=_parse_int(info.get("root_path_cost")),
                topology_change=_parse_bool(info.get("topology_change")),
                topology_change_detected=_parse_bool(
                    info.get("topology_change_detected")
                ),
                vlan_filtering=_parse_bool(info.get("vlan_filtering")),
                vlan_protocol=info.get("vlan_protocol"),
                vlan_default_pvid=_parse_int(info.get("vlan_default_pvid")),
                multicast_snooping=_parse_bool(
                    info.get("multicast_snooping", info.get("mcast_snooping"))
                ),
                multicast_querier=_parse_bool(
                    info.get("multicast_querier", info.get("mcast_querier"))
                ),
                nf_call_iptables=_parse_bool(info.get("nf_call_iptables")),
                nf_call_ip6tables=_parse_bool(info.get("nf_call_ip6tables")),
                nf_call_arptables=_parse_bool(info.get("nf_call_arptables")),
                raw={**info, "vlan_details": vlan_details, "source": "ip-json+sysfs"},
            )
        )
    return bridges


def _read_sysfs_bridge(bdir: str) -> dict[str, Any]:
    """Read every scalar file under /sys/class/net/<br>/bridge."""
    info: dict[str, Any] = {}
    try:
        names = os.listdir(bdir)
    except OSError:
        return info
    for fname in names:
        path = os.path.join(bdir, fname)
        if os.path.isdir(path):
            continue
        value = _read_text(path)
        if value is not None and value != "":
            info[fname] = value
    return info


def _read_sysfs_port(port_dir: str) -> dict[str, Any]:
    info: dict[str, Any] = {}
    try:
        names = os.listdir(port_dir)
    except OSError:
        return info
    for fname in names:
        path = os.path.join(port_dir, fname)
        if os.path.isdir(path):
            continue
        value = _read_text(path)
        if value is not None and value != "":
            info[fname] = value
    return info


def _merge_bridge_tool_link(
    ports_by_name: dict[str, BridgePort], data: Any, master: str | None = None
) -> None:
    entries = data if isinstance(data, list) else []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        name = entry.get("ifname") or entry.get("name")
        if not name:
            continue
        # Only merge ports that belong to *this* bridge, and never invent
        # members: `bridge link show` output spans all bridges.
        if master is not None and entry.get("master") not in (None, master):
            continue
        if name not in ports_by_name:
            continue
        existing = ports_by_name[name]
        merged = dict(existing.raw)
        merged.update(
            {k: v for k, v in entry.items() if isinstance(v, (str, int, float, bool))}
        )
        state = entry.get("state", merged.get("state"))
        ports_by_name[name] = replace(
            existing,
            ifindex=(
                _parse_int(entry.get("ifindex", merged.get("ifindex")))
                if merged.get("ifindex") is not None
                else existing.ifindex
            ),
            state=(state if isinstance(state, str) else existing.state),
            priority=(
                _parse_int(entry.get("priority", merged.get("priority")))
                if merged.get("priority") is not None
                else existing.priority
            ),
            path_cost=(
                _parse_int(
                    entry.get("cost", merged.get("cost", merged.get("path_cost")))
                )
                if (
                    merged.get("cost") is not None
                    or merged.get("path_cost") is not None
                )
                else existing.path_cost
            ),
            hairpin=(
                _parse_bool(entry.get("hairpin", merged.get("hairpin")))
                if merged.get("hairpin") is not None
                else existing.hairpin
            ),
            root_block=(
                _parse_bool(entry.get("root_block", merged.get("root_block")))
                if merged.get("root_block") is not None
                else existing.root_block
            ),
            learning=(
                _parse_bool(entry.get("learning", merged.get("learning")))
                if merged.get("learning") is not None
                else existing.learning
            ),
            flood=(
                _parse_bool(entry.get("flood", merged.get("flood")))
                if merged.get("flood") is not None
                else existing.flood
            ),
            raw=merged,
        )


# ---------------------------------------------------------------------------
# Virtualization discovery (LXC, Libvirt, Docker)
# ---------------------------------------------------------------------------


def _scan_processes(
    proc_root: str, known_names: Iterable[str]
) -> list[ControllerProcess]:
    """Scan /proc for running controller processes (no ps/pgrep needed)."""
    wanted = {n.lower() for n in known_names}
    found: list[ControllerProcess] = []
    try:
        pids = [p for p in os.listdir(proc_root) if p.isdigit()]
    except OSError:
        pids = []
    for pid in pids:
        comm = _read_text(os.path.join(proc_root, pid, "comm")) or ""
        cmdline_raw = None
        try:
            cmdline_raw = Path(os.path.join(proc_root, pid, "cmdline")).read_bytes()
        except OSError:
            cmdline_raw = None
        cmdline = (
            (cmdline_raw or b"").replace(b"\0", b" ").decode("utf-8", "replace").strip()
        )
        comm_l = comm.strip().lower()
        base = (
            os.path.basename((cmdline.split() or [""])[0]).lower()
            if cmdline
            else comm_l
        )
        match = (
            comm_l in wanted
            or base in wanted
            or any(
                comm_l.startswith(w) or base.startswith(w)
                for w in wanted
                if len(w) >= 4
            )
        )
        # also match kernel threads named like controllers
        if match:
            found.append(
                ControllerProcess(pid=int(pid), comm=comm.strip(), cmdline=cmdline)
            )
    return sorted(found, key=lambda p: (p.pid or 0, p.comm))


def _which_all(names: Iterable[str]) -> dict[str, str | None]:
    return {name: _which(name) for name in names}


def discover_docker(
    *,
    proc_root: str = DEFAULT_PROC,
    timeout: float = 10.0,
    etc: str = "/etc",
    var_run: str = "/var/run",
    run: str = "/run",
) -> VirtualizationProvider:
    """Identify Docker: known executable, processes, controller state, settings."""
    kind = "docker"
    errors: list[str] = []
    notes: list[str] = []
    executables = _which_all(KNOWN_EXECUTABLES[kind])
    executable_found = any(executables.values())
    docker_bin = _which("docker")
    processes = tuple(_scan_processes(proc_root, KNOWN_PROCESS_NAMES[kind]))
    process_running = bool(processes)
    controller_state: dict[str, Any] = {}
    controller_accessible: bool | None = None
    networks: list[VirtualizationNetwork] = []
    instances: list[VirtualizationInstance] = []
    # controller state via `docker info`
    if docker_bin:
        info_res = run_command([docker_bin, "info"], timeout=timeout)
        controller_state["docker info"] = {
            "ok": info_res.ok,
            "stdout": info_res.stdout.strip(),
            "stderr": info_res.stderr.strip(),
            "error": info_res.error,
        }
        controller_accessible = info_res.ok
        if not info_res.ok:
            notes.append(
                "docker executable found but `docker info` failed; controller not accessible"
            )
        # networks
        ls = run_command([docker_bin, "network", "ls", "-q"], timeout=timeout)
        names: list[str] = []
        if ls.ok and ls.stdout.strip():
            names = [n.strip() for n in ls.stdout.split() if n.strip()]
        else:
            names_err = ls.stderr.strip() or ls.error or "unknown"
            errors.append(f"docker network ls failed: {names_err}")
        net_ids = names or ["bridge", "host", "none"]
        inspect = run_command(
            [docker_bin, "network", "inspect", *net_ids], timeout=timeout
        )
        if inspect.ok and inspect.stdout.strip():
            try:
                netlist = json.loads(inspect.stdout)
                controller_state["docker network inspect"] = netlist
                for net in netlist if isinstance(netlist, list) else []:
                    networks.append(_docker_network_from_json(net))
            except json.JSONDecodeError as exc:
                errors.append(f"docker network inspect: invalid json: {exc}")
        elif net_ids and not names:
            # fall back to inspecting well-known defaults individually
            for net_id in net_ids:
                r = run_command(
                    [docker_bin, "network", "inspect", net_id], timeout=timeout
                )
                if r.ok and r.stdout.strip():
                    try:
                        for net in json.loads(r.stdout):
                            networks.append(_docker_network_from_json(net))
                    except json.JSONDecodeError:
                        pass
        else:
            errors.append(
                f"docker network inspect failed: "
                f"{inspect.stderr.strip() or inspect.error or 'no output'}"
            )
        # containers
        ps = run_command(
            [docker_bin, "ps", "-a", "--no-trunc", "--format", "json"], timeout=timeout
        )
        if ps.ok and ps.stdout.strip():
            try:
                for line in ps.stdout.splitlines():
                    if not line.strip():
                        continue
                    c = json.loads(line)
                    addrs = _extract_ips_from_any(c)
                    instances.append(
                        VirtualizationInstance(
                            controller=kind,
                            name=str(
                                c.get("Names") or c.get("Name") or c.get("name") or ""
                            ),
                            id=str(c.get("ID") or c.get("Id") or c.get("id") or "")
                            or None,
                            state=str(c.get("State") or c.get("Status") or "") or None,
                            addresses=tuple(sorted(addrs)),
                            raw={
                                k: v
                                for k, v in c.items()
                                if isinstance(v, (str, int, float, bool, type(None)))
                            },
                        )
                    )
            except json.JSONDecodeError:
                # `--format json` unsupported; record raw text.
                controller_state["docker ps"] = ps.stdout.strip()
        # container addresses are folded into `networks` via
        # _docker_network_from_json and into `instances` above.
    else:
        notes.append(
            "docker executable not found (`docker` not on PATH); only process/state paths checked"
        )
        controller_accessible = None
    # controller settings
    settings: dict[str, Any] = {}
    daemon = _read_json_file(os.path.join(etc, "docker", "daemon.json"))
    if daemon[0] is not None:
        settings["/etc/docker/daemon.json"] = daemon[0]
    elif os.path.exists(os.path.join(etc, "docker", "daemon.json.disabled")):
        notes.append("/etc/docker/daemon.json exists only as .disabled; not read")
    for sock in KNOWN_STATE_PATHS[kind]:
        if os.path.exists(sock):
            controller_state.setdefault("state_paths", []).append(sock)
    # aggregate addresses used/maintained by the controller
    addresses: set[str] = set()
    for net in networks:
        addresses.update(net.addresses)
    for inst in instances:
        addresses.update(inst.addresses)
    addresses.update(_extract_ips_from_any(controller_state))
    detected = (
        executable_found
        or process_running
        or bool(controller_accessible)
        or bool(settings)
        or bool(networks)
    )
    return VirtualizationProvider(
        kind=kind,
        executables=executables,
        executable_found=executable_found,
        known_process_names=KNOWN_PROCESS_NAMES[kind],
        processes=processes,
        process_running=process_running,
        controller_state=controller_state,
        controller_accessible=controller_accessible,
        settings=settings,
        networks=tuple(networks),
        instances=tuple(instances),
        addresses=tuple(sorted(addresses)),
        detected=detected,
        notes=tuple(notes),
        errors=tuple(errors),
    )


def _docker_network_from_json(net: Mapping[str, Any]) -> VirtualizationNetwork:
    name = str(net.get("Name") or net.get("name") or "")
    driver = net.get("Driver") or net.get("driver")
    ipam = net.get("IPAM") if isinstance(net.get("IPAM"), Mapping) else {}
    config = ipam.get("Config") if isinstance(ipam.get("Config"), list) else []
    subnets: list[str] = []
    gateways: list[str] = []
    addresses: set[str] = set()
    if isinstance(config, list):
        for c in config:
            if not isinstance(c, Mapping):
                continue
            subnet = c.get("Subnet")
            gateway = c.get("Gateway")
            ip_range = c.get("IPRange")
            if subnet:
                subnets.append(str(subnet))
                addresses.add(str(subnet))
            if gateway:
                gateways.append(str(gateway))
                addresses.add(str(gateway))
                addresses.add(_bare_ip(str(gateway)))
            if ip_range:
                addresses.add(str(ip_range))
    bridge = None
    options = net.get("Options") or {}
    if isinstance(options, Mapping):
        bridge = options.get("com.docker.network.bridge.name")
    containers = net.get("Containers") or {}
    if isinstance(containers, Mapping):
        for c in containers.values():
            if isinstance(c, Mapping):
                for key in ("IPv4Address", "IPv6Address", "IPAddress"):
                    v = c.get(key)
                    if v:
                        addresses.add(str(v))
                        addresses.add(_bare_ip(str(v)))
    forward_mode = None
    if driver == "bridge":
        forward_mode = "bridge"
    elif driver in ("host", "none", "overlay", "macvlan", "ipvlan", "null"):
        forward_mode = str(driver)
    # Docker NAT/masquerade: userland proxy + kernel NAT unless disabled.
    masquerade = (
        isinstance(options, Mapping)
        and str(
            options.get("com.docker.network.bridge.enable_ip_masquerade", "")
        ).lower()
        == "true"
    )
    if masquerade:
        forward_mode = (forward_mode or "bridge") + "+masquerade"
    elif driver == "bridge" and not net.get("Internal"):
        # Docker bridge networks masquerade by default; recorded as-is,
        # actual masquerade/SNAT usage is discovered from nftables.
        forward_mode = forward_mode or "bridge"
    return VirtualizationNetwork(
        controller="docker",
        name=name,
        bridge=bridge or (name if driver == "bridge" else None),
        driver=str(driver) if driver else None,
        forward_mode=forward_mode,
        subnets=tuple(subnets),
        gateways=tuple(gateways),
        addresses=tuple(sorted(addresses | {_bare_ip(a) for a in addresses})),
        source="docker network inspect",
        raw={
            k: v
            for k, v in net.items()
            if isinstance(v, (str, int, float, bool, type(None)))
        },
    )


def _bare_ip(cidr: str) -> str:
    s = cidr.strip()
    if s.endswith("/32") or s.endswith("/128"):
        s = s.rsplit("/", 1)[0]
    if "/" in s:
        s = s.split("/", 1)[0]
    return s


def _extract_ips_from_any(obj: Any, _depth: int = 0) -> set[str]:
    """Pull every valid IPv4/IPv6 address/subnet string out of arbitrary JSON."""
    found: set[str] = set()
    if _depth > 12:
        return found
    if isinstance(obj, str):
        for token in re.findall(r"[0-9A-Fa-f:.]+(?:/\d{1,3})?", obj):
            token = token.strip(".,;:'\"()[]{}")
            if not token:
                continue
            if "/" in token:
                host = token.split("/", 1)[0]
                try:
                    ip_address(host)
                    found.add(host)
                except ValueError:
                    pass
                try:
                    net = ip_network(token, strict=False)
                    found.add(str(net))
                    found.add(str(net.network_address))
                except ValueError:
                    pass
                continue
            try:
                ip_address(token)
                found.add(token)
                continue
            except ValueError:
                pass
            try:
                net = ip_network(token, strict=False)
                found.add(str(net))
                found.add(str(net.network_address))
            except ValueError:
                pass
    elif isinstance(obj, Mapping):
        for v in obj.values():
            found.update(_extract_ips_from_any(v, _depth + 1))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            found.update(_extract_ips_from_any(v, _depth + 1))
    return found


def discover_libvirt(
    *,
    proc_root: str = DEFAULT_PROC,
    timeout: float = 10.0,
    etc: str = "/etc",
    var_lib: str = "/var/lib",
    run: str = "/run",
) -> VirtualizationProvider:
    """Identify Libvirt (KVM/QEMU/LXC guests): executable, processes,
    controller state, settings; collect controller-maintained addresses."""
    kind = "libvirt"
    errors: list[str] = []
    notes: list[str] = []
    executables = _which_all(KNOWN_EXECUTABLES[kind])
    executable_found = any(executables.values())
    virsh = _which("virsh")
    processes = tuple(_scan_processes(proc_root, KNOWN_PROCESS_NAMES[kind]))
    process_running = bool(processes)
    controller_state: dict[str, Any] = {}
    controller_accessible: bool | None = None
    networks: list[VirtualizationNetwork] = []
    instances: list[VirtualizationInstance] = []
    if virsh:
        uri = run_command([virsh, "uri"], timeout=timeout)
        controller_state["virsh uri"] = {
            "ok": uri.ok,
            "stdout": uri.stdout.strip(),
            "stderr": uri.stderr.strip(),
            "error": uri.error,
        }
        version = run_command([virsh, "version"], timeout=timeout)
        controller_state["virsh version"] = {
            "ok": version.ok,
            "stdout": version.stdout.strip(),
            "stderr": version.stderr.strip(),
            "error": version.error,
        }
        controller_accessible = uri.ok or version.ok
        if not controller_accessible:
            notes.append(
                "virsh found but no libvirt daemon reachable; controller not accessible"
            )
        # domains
        dom = run_command([virsh, "list", "--all"], timeout=timeout)
        domain_names: list[str] = []
        if dom.ok:
            controller_state["virsh list --all"] = dom.stdout.strip()
            domain_names = _parse_virsh_list(dom.stdout)
            for name in domain_names:
                state = _virsh_domstate(virsh, name, timeout)
                addrs = _virsh_domifaddr(virsh, name, timeout)
                instances.append(
                    VirtualizationInstance(
                        controller=kind,
                        name=name,
                        id=None,
                        state=state,
                        addresses=tuple(sorted(addrs)),
                        raw={"source": "virsh list --all"},
                    )
                )
        else:
            errors.append(f"virsh list --all failed: {dom.stderr.strip() or dom.error}")
        # networks
        netlist = run_command([virsh, "net-list", "--all"], timeout=timeout)
        net_names: list[str] = []
        if netlist.ok:
            controller_state["virsh net-list --all"] = netlist.stdout.strip()
            net_names = _parse_virsh_net_list(netlist.stdout)
        else:
            errors.append(
                f"virsh net-list failed: {netlist.stderr.strip() or netlist.error}"
            )
        for name in net_names:
            xml_res = run_command([virsh, "net-dumpxml", name], timeout=timeout)
            xml_text = xml_res.stdout if xml_res.ok else None
            if xml_res.ok:
                controller_state.setdefault("virsh net-dumpxml", {})[
                    name
                ] = xml_text.strip()
            else:
                errors.append(
                    f"virsh net-dumpxml {name} failed: {xml_res.stderr.strip() or xml_res.error}"
                )
            parsed = parse_libvirt_network_xml(xml_text) if xml_text else {}
            leases = _virsh_net_leases(virsh, name, timeout)
            networks.append(
                _libvirt_network_from_parsed(
                    parsed,
                    name=name,
                    controller=kind,
                    leases=leases,
                    source="virsh net-dumpxml",
                )
            )
    else:
        notes.append("virsh executable not found; checking on-disk libvirt state only")
        controller_accessible = None
    # on-disk libvirt settings (read verbatim, never written)
    settings: dict[str, Any] = {}
    qemu_net_dir = os.path.join(etc, "libvirt", "qemu", "networks")
    disk_networks = _read_libvirt_networks_dir(qemu_net_dir, controller=kind)
    for net in disk_networks:
        if not any(
            n.name == net.name and n.source == "virsh net-dumpxml" for n in networks
        ):
            networks.append(net)
    for conf in (
        os.path.join(etc, "libvirt", "libvirtd.conf"),
        os.path.join(etc, "libvirt", "qemu.conf"),
        os.path.join(etc, "libvirt", "libxl.conf"),
        os.path.join(etc, "libvirt", "lxc.conf"),
    ):
        text = _read_text(conf)
        if text is not None:
            settings[conf] = _parse_simple_conf(text)
    dnsmasq_dir = os.path.join(var_lib, "libvirt", "dnsmasq")
    if os.path.isdir(dnsmasq_dir):
        dnsmasq_settings: dict[str, Any] = {}
        try:
            for fname in sorted(os.listdir(dnsmasq_dir)):
                path = os.path.join(dnsmasq_dir, fname)
                if os.path.isfile(path):
                    content = _read_text(path)
                    if content is not None:
                        dnsmasq_settings[fname] = content
        except OSError:
            pass
        if dnsmasq_settings:
            settings[dnsmasq_dir] = dnsmasq_settings
    for sock in KNOWN_STATE_PATHS[kind]:
        if os.path.exists(sock):
            controller_state.setdefault("state_paths", []).append(sock)
    addresses: set[str] = set()
    for net in networks:
        addresses.update(net.addresses)
    for inst in instances:
        addresses.update(inst.addresses)
    addresses.update(_extract_ips_from_any(controller_state))
    detected = (
        executable_found
        or process_running
        or bool(controller_accessible)
        or bool(settings)
        or bool(networks)
    )
    return VirtualizationProvider(
        kind=kind,
        executables=executables,
        executable_found=executable_found,
        known_process_names=KNOWN_PROCESS_NAMES[kind],
        processes=processes,
        process_running=process_running,
        controller_state=controller_state,
        controller_accessible=controller_accessible,
        settings=settings,
        networks=tuple(networks),
        instances=tuple(instances),
        addresses=tuple(sorted(addresses)),
        detected=detected,
        notes=tuple(notes),
        errors=tuple(errors),
    )


def _parse_virsh_list(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("Id") or set(line) <= {"-", " "}:
            continue
        parts = line.split(None, 2)
        # rows look like ` 5   debian13   running` or ` -   win10   shut off`
        if len(parts) >= 2:
            names.append(parts[1])
    return names


def _parse_virsh_net_list(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("Name") or set(s) <= {"-", " "}:
            continue
        names.append(s.split(None, 1)[0])
    return names


def _virsh_domstate(virsh: str, name: str, timeout: float) -> str | None:
    r = run_command([virsh, "domstate", name], timeout=timeout)
    return r.stdout.strip() if r.ok else None


def _virsh_domifaddr(virsh: str, name: str, timeout: float) -> set[str]:
    addrs: set[str] = set()
    r = run_command([virsh, "domifaddr", name], timeout=timeout)
    if r.ok:
        addrs.update(_extract_ips_from_any(r.stdout))
    # also try agent source
    r2 = run_command([virsh, "domifaddr", name, "--source", "agent"], timeout=timeout)
    if r2.ok:
        addrs.update(_extract_ips_from_any(r2.stdout))
    return addrs


def _virsh_net_leases(virsh: str, name: str, timeout: float) -> list[dict[str, Any]]:
    r = run_command([virsh, "net-dhcp-leases", name], timeout=timeout)
    if not r.ok:
        return []
    leases: list[dict[str, Any]] = []
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 4 and not line.startswith("Expiry"):
            leases.append(
                {"raw": line, "addresses": sorted(_extract_ips_from_any(line))}
            )
    return leases


def parse_libvirt_network_xml(xml_text: str | None) -> dict[str, Any]:
    """Parse libvirt <network> XML -> normalized dict (pure; no daemon)."""
    out: dict[str, Any] = {}
    if not xml_text or not xml_text.strip():
        return out
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return {"error": f"invalid-xml:{exc}"}
    if root.tag != "network":
        return {"error": f"unexpected-root:{root.tag}"}
    out["name"] = (root.findtext("name") or "").strip() or None
    out["uuid"] = (root.findtext("uuid") or "").strip() or None
    forward = root.find("forward")
    if forward is not None:
        out["forward_mode"] = forward.get("mode")
        out["forward_dev"] = forward.get("dev")
        nat = forward.find("nat")
        if nat is not None:
            port = nat.find("port")
            if port is not None:
                out["nat_port_range"] = (port.get("start"), port.get("end"))
            addr = nat.find("address")
            if addr is not None:
                out["nat_address"] = {
                    "start": addr.get("start"),
                    "end": addr.get("end"),
                }
            ipv6 = nat.get("ipv6")
            out["nat_ipv6"] = _parse_bool(ipv6)
    bridge = root.find("bridge")
    if bridge is not None:
        out["bridge"] = dict(bridge.attrib)  # name, stp, delay, ...
    mac = root.find("mac")
    if mac is not None:
        out["mac"] = mac.get("address")
    mtu = root.find("mtu")
    if mtu is not None:
        out["mtu"] = _parse_int(mtu.get("size"))
    domain = root.find("domain")
    if domain is not None:
        out["domain"] = domain.get("name")
    ips: list[dict[str, Any]] = []
    for ip_el in root.findall("ip"):
        ip_info: dict[str, Any] = dict(
            ip_el.attrib
        )  # address, netmask, prefix, family, localPtr...
        dhcp = ip_el.find("dhcp")
        if dhcp is not None:
            ranges = [
                {"start": r.get("start"), "end": r.get("end")}
                for r in dhcp.findall("range")
            ]
            hosts = [dict(h.attrib) for h in dhcp.findall("host")]
            bootp = dhcp.find("bootp")
            ip_info["dhcp"] = {
                "ranges": ranges,
                "hosts": hosts,
                "bootp": dict(bootp.attrib) if bootp is not None else None,
            }
        tftp = ip_el.find("tftp")
        if tftp is not None:
            ip_info["tftp"] = dict(tftp.attrib)
        ips.append(ip_info)
    out["ip"] = ips
    return out


def _libvirt_network_from_parsed(
    parsed: Mapping[str, Any],
    *,
    name: str,
    controller: str,
    leases: Sequence[Mapping[str, Any]],
    source: str,
) -> VirtualizationNetwork:
    subnets: list[str] = []
    gateways: list[str] = []
    dhcp_ranges: list[str] = []
    addresses: set[str] = set()
    bridge_info = parsed.get("bridge") or {}
    forward_mode = parsed.get("forward_mode")
    for ip_info in parsed.get("ip") or []:
        address = ip_info.get("address")
        family = ip_info.get("family", "ipv4")
        if address:
            gateways.append(str(address))
            addresses.add(str(address))
        netmask = ip_info.get("netmask")
        prefix = ip_info.get("prefix")
        if address:
            if prefix is not None:
                subnet = f"{address}/{prefix}"
            elif netmask:
                plen = _netmask_to_prefix(str(netmask)) if family != "ipv6" else None
                subnet = f"{address}/{plen if plen is not None else netmask}"
            else:
                subnet = None
            if subnet:
                try:
                    net = ip_network(subnet, strict=False)
                    subnets.append(str(net))
                    addresses.add(str(net))
                except ValueError:
                    subnets.append(subnet)
                    addresses.add(subnet)
        dhcp = ip_info.get("dhcp") or {}
        for rng in dhcp.get("ranges") or []:
            start, end = rng.get("start"), rng.get("end")
            if start and end:
                dhcp_ranges.append(f"{start}-{end}")
                addresses.add(start)
                addresses.add(end)
        for host in dhcp.get("hosts") or []:
            ip = host.get("ip")
            if ip:
                addresses.add(ip)
    nat_port = parsed.get("nat_port_range")
    nat_address = parsed.get("nat_address") or {}
    if nat_address.get("start"):
        addresses.add(nat_address["start"])
    if nat_address.get("end"):
        addresses.add(nat_address["end"])
    for lease in leases:
        addresses.update(lease.get("addresses") or [])
    if forward_mode == "nat" or nat_port:
        forward_mode = "nat"
    return VirtualizationNetwork(
        controller=controller,
        name=name,
        bridge=(bridge_info.get("name") or None),
        driver=str(forward_mode) if forward_mode else None,
        forward_mode=str(forward_mode) if forward_mode else None,
        subnets=tuple(subnets),
        gateways=tuple(gateways),
        dhcp_ranges=tuple(dhcp_ranges),
        addresses=tuple(sorted(addresses)),
        source=source,
        raw={
            k: v
            for k, v in parsed.items()
            if isinstance(v, (str, int, float, bool, type(None)))
        },
    )


def _read_libvirt_networks_dir(
    networks_dir: str, controller: str
) -> list[VirtualizationNetwork]:
    networks: list[VirtualizationNetwork] = []
    if not os.path.isdir(networks_dir):
        return networks
    try:
        files = sorted(os.listdir(networks_dir))
    except OSError:
        return networks
    for fname in files:
        if not fname.endswith(".xml"):
            continue
        path = os.path.join(networks_dir, fname)
        text = _read_text(path)
        if not text:
            continue
        parsed = parse_libvirt_network_xml(text)
        name = parsed.get("name") or fname[:-4]
        networks.append(
            _libvirt_network_from_parsed(
                parsed, name=str(name), controller=controller, leases=[], source=path
            )
        )
    return networks


def _parse_simple_conf(text: str) -> dict[str, Any]:
    """Parse libvirt-style `key = value` config files (comments stripped)."""
    out: dict[str, Any] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"([A-Za-z0-9_.\-]+)\s*=\s*(.*)", line)
        if m:
            value = m.group(2).strip().strip('"').strip("'")
            out[m.group(1)] = value
    return out


def discover_lxc(
    *,
    proc_root: str = DEFAULT_PROC,
    timeout: float = 10.0,
    etc: str = "/etc",
    var_lib: str = "/var/lib",
    run: str = "/run",
) -> VirtualizationProvider:
    """Identify LXC containers: executable, processes, controller state, settings."""
    kind = "lxc"
    errors: list[str] = []
    notes: list[str] = []
    executables = _which_all(KNOWN_EXECUTABLES[kind])
    executable_found = any(executables.values())
    processes = tuple(_scan_processes(proc_root, KNOWN_PROCESS_NAMES[kind]))
    process_running = bool(processes)
    controller_state: dict[str, Any] = {}
    controller_accessible: bool | None = None
    instances: list[VirtualizationInstance] = []
    networks: list[VirtualizationNetwork] = []
    lxc_ls = _which("lxc-ls")
    if lxc_ls:
        r = run_command([lxc_ls, "-f"], timeout=timeout)
        controller_state["lxc-ls -f"] = {
            "ok": r.ok,
            "stdout": r.stdout.strip(),
            "stderr": r.stderr.strip(),
            "error": r.error,
        }
        controller_accessible = r.ok
        if r.ok:
            instances.extend(_parse_lxc_ls_fancy(r.stdout, controller=kind))
    else:
        notes.append("lxc-ls executable not found; checking on-disk LXC state only")
    # lxc-info -i per container for controller-maintained addresses.
    lxc_info = _which("lxc-info")
    if lxc_info:
        for inst in list(instances):
            r = run_command([lxc_info, "-n", inst.name, "-i"], timeout=timeout)
            if r.ok:
                addrs = _extract_ips_from_any(r.stdout)
                idx = next(
                    (k for k, x in enumerate(instances) if x.name == inst.name), None
                )
                if idx is not None:
                    instances[idx] = VirtualizationInstance(
                        controller=inst.controller,
                        name=inst.name,
                        id=inst.id,
                        state=inst.state,
                        addresses=tuple(sorted(set(inst.addresses) | addrs)),
                        raw=inst.raw,
                    )
    # machinectl (systemd) as an alternative controller front-end
    machinectl = _which("machinectl")
    if machinectl:
        r = run_command([machinectl, "list", "--no-legend"], timeout=timeout)
        controller_state["machinectl list"] = {
            "ok": r.ok,
            "stdout": r.stdout.strip(),
            "stderr": r.stderr.strip(),
            "error": r.error,
        }
    # on-disk container inventory /var/lib/lxc/<name>/config
    lxc_root = os.path.join(var_lib, "lxc")
    if os.path.isdir(lxc_root):
        try:
            names = sorted(os.listdir(lxc_root))
        except OSError:
            names = []
        for name in names:
            cdir = os.path.join(lxc_root, name)
            if not os.path.isdir(cdir):
                continue
            if not any(i.name == name for i in instances):
                instances.append(
                    VirtualizationInstance(
                        controller=kind, name=name, state=None, raw={"source": cdir}
                    )
                )
            cfg = _read_text(os.path.join(cdir, "config"))
            if cfg:
                parsed = _lxc_conf_to_kv(cfg)
                addrs = _extract_ips_from_any(cfg)
                networks.extend(
                    _lxc_networks_from_config(parsed, name, controller=kind)
                )
                if addrs:
                    # static IPs pinned in container config
                    existing = (
                        instances[-1]
                        if instances and instances[-1].name == name
                        else None
                    )
                    if existing is not None:
                        instances[-1] = VirtualizationInstance(
                            controller=kind,
                            name=existing.name,
                            id=existing.id,
                            state=existing.state,
                            addresses=tuple(sorted(set(existing.addresses) | addrs)),
                            raw=existing.raw,
                        )
    settings: dict[str, Any] = {}
    for conf in (
        os.path.join(etc, "lxc", "default.conf"),
        os.path.join(etc, "lxc", "lxc.conf"),
        os.path.join(etc, "lxc", "lxc-usernet"),
        os.path.join(etc, "lxc", "lxc.container.conf"),
    ):
        text = _read_text(conf)
        if text is not None:
            settings[conf] = _lxc_conf_to_kv(text)
    # LXC net settings also surface via `ip`-managed veths; addresses on
    # those devices are discovered by interface discovery, but controller
    # inventory here records configured container addresses.
    addresses: set[str] = set()
    for net in networks:
        addresses.update(net.addresses)
    for inst in instances:
        addresses.update(inst.addresses)
    for sock in KNOWN_STATE_PATHS[kind]:
        if os.path.exists(sock):
            controller_state.setdefault("state_paths", []).append(sock)
    detected = (
        executable_found
        or process_running
        or bool(controller_accessible)
        or bool(settings)
        or bool(instances)
    )
    return VirtualizationProvider(
        kind=kind,
        executables=executables,
        executable_found=executable_found,
        known_process_names=KNOWN_PROCESS_NAMES[kind],
        processes=processes,
        process_running=process_running,
        controller_state=controller_state,
        controller_accessible=controller_accessible,
        settings=settings,
        networks=tuple(networks),
        instances=tuple(instances),
        addresses=tuple(sorted(addresses)),
        detected=detected,
        notes=tuple(notes),
        errors=tuple(errors),
    )


def _lxc_conf_to_kv(text: str) -> dict[str, str]:
    """LXC config files use `key = value`; `#` comments; `key.subkey` keys."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip().strip('"').strip("'")
        else:
            out[line] = ""
    return out


def _lxc_networks_from_config(
    parsed: Mapping[str, str], container: str, controller: str
) -> list[VirtualizationNetwork]:
    """LXC `lxc.net.N.*` settings -> VirtualizationNetwork."""
    nets: dict[int, dict[str, str]] = {}
    for key, value in parsed.items():
        m = re.match(r"lxc\.net\.(\d+)\.(.*)", key)
        if m:
            nets.setdefault(int(m.group(1)), {})[m.group(2)] = value
    out: list[VirtualizationNetwork] = []
    for idx, attrs in sorted(nets.items()):
        ipv4 = attrs.get("ipv4.address") or attrs.get("ipv4")
        ipv6 = attrs.get("ipv6.address") or attrs.get("ipv6")
        addresses: list[str] = []
        subnets: list[str] = []
        gateways: list[str] = []
        for v in (ipv4, ipv6):
            if v:
                addresses.append(v)
                addresses.append(_bare_ip(v))
                try:
                    subnets.append(str(ip_network(v, strict=False)))
                except ValueError:
                    subnets.append(v)
        if attrs.get("ipv4.gateway"):
            gateways.append(attrs["ipv4.gateway"])
            addresses.append(attrs["ipv4.gateway"])
        if attrs.get("ipv6.gateway"):
            gateways.append(attrs["ipv6.gateway"])
            addresses.append(attrs["ipv6.gateway"])
        out.append(
            VirtualizationNetwork(
                controller=controller,
                name=f"{container}:net{idx}",
                bridge=attrs.get("link"),
                driver=attrs.get("type"),
                forward_mode=attrs.get("type"),
                subnets=tuple(subnets),
                gateways=tuple(gateways),
                addresses=tuple(sorted(set(addresses))),
                source="lxc container config",
                raw=dict(attrs),
            )
        )
    return out


def _parse_lxc_ls_fancy(text: str, controller: str) -> list[VirtualizationInstance]:
    """Parse `lxc-ls -f` table output."""
    instances: list[VirtualizationInstance] = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return instances
    header = lines[0].split()
    for line in lines[1:]:
        parts = line.split(None, len(header) - 1)
        if not parts:
            continue
        name = parts[0]
        state = parts[1] if len(parts) > 1 else None
        # IPV4/IPV6 columns when present
        addrs: set[str] = set()
        addrs.update(_extract_ips_from_any(line))
        raw = dict(zip(header, parts))
        instances.append(
            VirtualizationInstance(
                controller=controller,
                name=name,
                state=state,
                addresses=tuple(sorted(addrs)),
                raw=raw,
            )
        )
    return instances


def discover_lxd(
    *,
    proc_root: str = DEFAULT_PROC,
    timeout: float = 10.0,
    etc: str = "/etc",
    var_lib: str = "/var/lib",
    run: str = "/run",
) -> VirtualizationProvider:
    """Identify LXD (LXC containers via the LXD daemon).

    Known executable (``lxd`` daemon + ``lxc`` client), running
    ``lxd`` process, controller state (``lxc list``/``lxc network list``
    JSON), settings, and controller-maintained networks/addresses.
    Best-effort; absence of the LXD socket is reported, not guessed.
    """
    kind = "lxd"
    errors: list[str] = []
    notes: list[str] = []
    executables = _which_all(KNOWN_EXECUTABLES.get(kind, ("lxd", "lxc")))
    executable_found = any(executables.values())
    processes = tuple(
        _scan_processes(proc_root, KNOWN_PROCESS_NAMES.get(kind, ("lxd", "lxd-agent")))
    )
    process_running = bool(processes)
    controller_state: dict[str, Any] = {}
    controller_accessible: bool | None = None
    networks: list[VirtualizationNetwork] = []
    instances: list[VirtualizationInstance] = []
    lxc_client = _which("lxc")
    lxd_bin = _which("lxd")
    # `lxc` is LXD's client when LXD is installed; only query LXD state.
    if lxc_client and lxd_bin:
        r = run_command([lxc_client, "list", "--format", "json"], timeout=timeout)
        controller_state["lxc list"] = {
            "ok": r.ok,
            "stderr": r.stderr.strip(),
            "error": r.error,
        }
        controller_accessible = r.ok
        if r.ok and r.stdout.strip():
            try:
                for c in json.loads(r.stdout):
                    name = str(c.get("name") or "")
                    addrs: set[str] = set()
                    for dev in (c.get("state", {}).get("network") or {}).values():
                        for a in dev.get("addresses", []) or []:
                            if a.get("address"):
                                addrs.add(a["address"])
                    instances.append(
                        VirtualizationInstance(
                            controller=kind,
                            name=name,
                            id=None,
                            state=c.get("status"),
                            addresses=tuple(sorted(addrs)),
                            raw={"type": c.get("type")},
                        )
                    )
                controller_state["lxc list json"] = json.loads(r.stdout)
            except json.JSONDecodeError as exc:
                errors.append(f"lxc list json: {exc}")
        net = run_command(
            [lxc_client, "network", "list", "--format", "json"], timeout=timeout
        )
        if net.ok and net.stdout.strip():
            try:
                for n in json.loads(net.stdout):
                    name = str(n.get("name") or "")
                    show = run_command(
                        [lxc_client, "network", "show", name], timeout=timeout
                    )
                    info = _parse_simple_conf(show.stdout) if show.ok else {}
                    addresses: set[str] = set()
                    addresses.update(_extract_ips_from_any(info))
                    networks.append(
                        VirtualizationNetwork(
                            controller=kind,
                            name=name,
                            bridge=info.get("bridge.external_interfaces")
                            or (name if n.get("type") == "bridge" else None),
                            driver=n.get("type"),
                            forward_mode=info.get("ipv4.nat") and "nat" or None,
                            addresses=tuple(sorted(addresses)),
                            source="lxc network list/show",
                            raw=info,
                        )
                    )
            except json.JSONDecodeError as exc:
                errors.append(f"lxc network list json: {exc}")
    elif lxd_bin or lxc_client:
        notes.append(
            "LXD daemon/client present but controller not queried successfully"
        )
    settings: dict[str, Any] = {}
    for sock in KNOWN_STATE_PATHS.get(kind, ()):
        if os.path.exists(sock):
            controller_state.setdefault("state_paths", []).append(sock)
    addresses: set[str] = set()
    for net_ in networks:
        addresses.update(net_.addresses)
    for inst in instances:
        addresses.update(inst.addresses)
    detected = (
        executable_found
        or process_running
        or bool(controller_accessible)
        or bool(controller_state.get("state_paths"))
    )
    return VirtualizationProvider(
        kind=kind,
        executables=executables,
        executable_found=executable_found,
        known_process_names=KNOWN_PROCESS_NAMES.get(kind, ("lxd",)),
        processes=processes,
        process_running=process_running,
        controller_state=controller_state,
        controller_accessible=controller_accessible,
        settings=settings,
        networks=tuple(networks),
        instances=tuple(instances),
        addresses=tuple(sorted(addresses)),
        detected=detected,
        notes=tuple(notes),
        errors=tuple(errors),
    )


def discover_virtualization(
    *,
    proc_root: str = DEFAULT_PROC,
    timeout: float = 10.0,
    etc: str = "/etc",
    var_lib: str = "/var/lib",
    run: str = "/run",
    var_run: str = "/var/run",
) -> list[VirtualizationProvider]:
    """Identify LXC, Libvirt, and Docker (doc/SUBSYSTEM-Discovery.md)."""
    providers = [
        discover_docker(
            proc_root=proc_root, timeout=timeout, etc=etc, var_run=var_run, run=run
        ),
        discover_lxc(
            proc_root=proc_root, timeout=timeout, etc=etc, var_lib=var_lib, run=run
        ),
        discover_libvirt(
            proc_root=proc_root, timeout=timeout, etc=etc, var_lib=var_lib, run=run
        ),
    ]
    # LXD is an optional extra provider (kind="lxd"); the subsystem
    # contract names LXC/Libvirt/Docker. Emitted only when detected.
    lxd = discover_lxd(
        proc_root=proc_root, timeout=timeout, etc=etc, var_lib=var_lib, run=run
    )
    if lxd.detected:
        providers.append(lxd)
    return providers


# ---------------------------------------------------------------------------
# Co-existence detection: prior nftables settings
# ---------------------------------------------------------------------------


def _find_nft_binary(nft_binary: str | None = None) -> str | None:
    if nft_binary:
        return nft_binary if os.path.isfile(nft_binary) else _which(nft_binary)
    return find_executable(NFT_BINARY_CANDIDATES)


def _nft_version(nft: str, timeout: float) -> str | None:
    r = run_command([nft, "--version"], timeout=timeout)
    if not r.ok:
        return None
    out = (r.stdout or r.stderr).strip()
    m = re.search(r"nftables\s+v?([0-9][0-9A-Za-z.\-]*)", out)
    return m.group(1) if m else (out.splitlines() or [None])[0]


def _jump_target_controllers(rules: Sequence[Mapping[str, Any]]) -> set[str]:
    """Controllers named by jump/goto targets inside rules (e.g. `jump DOCKER-USER`)."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key in ("jump", "goto") and isinstance(value, Mapping):
                    target = value.get("target")
                    if isinstance(target, str):
                        found.update(attribute_controller(chain_name=target))
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    for rule in rules or []:
        walk(rule.get("expr") or [])
    return found


def parse_nft_ruleset_json(data: Any) -> ExistingNftables:
    """Parse `nft -j list ruleset` output -> ExistingNftables (pure).

    Accepts the canonical ``{"nftables": [...]}`` wrapper, a bare list,
    or a single-section object.  Unknown entry kinds are preserved in
    table/chain ``raw`` where applicable and otherwise ignored.
    """
    errors: list[str] = []
    if data is None:
        return ExistingNftables(errors=("no-ruleset-data",))
    entries: list[Any]
    if isinstance(data, Mapping) and isinstance(data.get("nftables"), list):
        entries = list(data["nftables"])
    elif isinstance(data, list):
        entries = list(data)
    else:
        entries = [data]
    tables: dict[tuple[str, str], dict[str, Any]] = {}
    chains: list[NftChain] = []
    # First pass: tables.
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        table = entry.get("table")
        if isinstance(table, Mapping):
            family = str(table.get("family", "inet"))
            name = str(table.get("name", ""))
            key = (family, name)
            controllers = set(
                attribute_controller(table_name=name, comment=table.get("comment"))
            )
            flags = table.get("flags") or []
            tables[key] = {
                "family": family,
                "name": name,
                "handle": table.get("handle"),
                "flags": (
                    tuple(str(f) for f in flags)
                    if isinstance(flags, list)
                    else (str(flags),)
                ),
                "controllers": controllers,
                "comment": table.get("comment"),
                "raw": dict(table),
                "chains": [],
            }
    # Second pass: chains + rules.
    rules_by_chain: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        rule = entry.get("rule")
        if isinstance(rule, Mapping):
            family = str(rule.get("family", "inet"))
            table = str(rule.get("table", ""))
            chain = str(rule.get("chain", ""))
            rules_by_chain.setdefault((family, table, chain), []).append(dict(rule))
    uses_xt_by_table_chain: dict[tuple[str, str, str], bool] = {}
    for (family, table, chain), rules in rules_by_chain.items():
        for rule in rules:
            for expr in rule.get("expr") or []:
                if _contains_xt(expr):
                    uses_xt_by_table_chain[(family, table, chain)] = True
    nat_by_chain: dict[tuple[str, str, str], list[NatUsage]] = {}
    chain_controllers: dict[tuple[str, str, str], set[str]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        chain = entry.get("chain")
        if not isinstance(chain, Mapping):
            continue
        family = str(chain.get("family", "inet"))
        table_name = str(chain.get("table", ""))
        chain_name = str(chain.get("name", ""))
        ckey = (family, table_name, chain_name)
        hook = chain.get("hook")
        chain_type = chain.get("type")
        prio_raw = chain.get("prio", chain.get("priority"))
        prio_number = _parse_prio_number(prio_raw)
        base = hook is not None or chain_type is not None
        raw_rules = tuple(rules_by_chain.get(ckey, []))
        controllers = set(
            attribute_controller(
                table_name=table_name,
                chain_name=chain_name,
                comment=chain.get("comment"),
                uses_xt=uses_xt_by_table_chain.get(ckey, False),
            )
        )
        # jump/goto targets naming well-known controller chains are evidence.
        controllers.update(_jump_target_controllers(raw_rules))
        chain_controllers[ckey] = controllers
        nats: list[NatUsage] = []
        for rule in raw_rules:
            exprs = rule.get("expr") or []
            for nat in detect_nat_usage(exprs):
                nats.append(
                    NatUsage(
                        kind=nat["kind"],
                        mechanism=nat["mechanism"],
                        family=family,
                        table=table_name,
                        chain=chain_name,
                        chain_type=(str(chain_type) if chain_type else None),
                        hook=(str(hook) if hook else None),
                        priority_raw=prio_raw,
                        priority_name=priority_number_to_name(prio_number)
                        or (
                            str(prio_raw)
                            if isinstance(prio_raw, str)
                            and priority_name_to_number(prio_raw) is not None
                            else None
                        ),
                        priority_number=prio_number,
                        rule_handle=_parse_int(rule.get("handle")),
                        rule_raw=rule,
                        detail=nat.get("detail"),
                        controllers=tuple(sorted(controllers)),
                    )
                )
        nat_by_chain[ckey] = nats
        nft_chain = NftChain(
            family=family,
            table=table_name,
            name=chain_name,
            handle=_parse_int(chain.get("handle")),
            base_chain=bool(base),
            type=(str(chain_type) if chain_type else None),
            hook=(str(hook) if hook else None),
            priority_raw=prio_raw,
            priority_name=(
                priority_number_to_name(prio_number)
                or (
                    str(prio_raw)
                    if isinstance(prio_raw, str)
                    and priority_name_to_number(prio_raw) is not None
                    else None
                )
            ),
            priority_number=prio_number,
            policy=(str(chain["policy"]) if chain.get("policy") is not None else None),
            dev=(str(chain["dev"]) if chain.get("dev") else None),
            rules=raw_rules,
            rule_count=len(raw_rules),
            nat_usages=tuple(nats),
            controllers=tuple(sorted(controllers)),
            comment=chain.get("comment"),
            raw=dict(chain),
        )
        chains.append(nft_chain)
        key = (family, table_name)
        tables.setdefault(
            key,
            {
                "family": family,
                "name": table_name,
                "handle": None,
                "flags": (),
                "controllers": set(),
                "comment": None,
                "raw": {},
                "chains": [],
            },
        )
    # attach chains to tables
    for chain in chains:
        key = (chain.family, chain.table)
        if key in tables:
            tables[key]["chains"].append(chain)
            tables[key]["controllers"].update(chain.controllers)
    nft_tables = tuple(
        NftTable(
            family=t["family"],
            name=t["name"],
            handle=_parse_int(t["handle"]),
            flags=tuple(t["flags"]),
            controllers=tuple(sorted(t["controllers"])),
            chains=tuple(sorted(t["chains"], key=lambda c: (c.name, c.hook or ""))),
            comment=t["comment"],
            raw=t["raw"],
        )
        for t in sorted(tables.values(), key=lambda t: (t["family"], t["name"]))
    )
    base_chains = tuple(c for c in chains if c.base_chain)
    nat_usages: list[NatUsage] = []
    for nats in nat_by_chain.values():
        nat_usages.extend(nats)
    nat_usages.sort(
        key=lambda n: (
            n.family or "",
            n.table or "",
            n.chain or "",
            n.rule_handle or 0,
            n.kind,
        )
    )
    priorities: dict[str, list[int]] = {}
    for chain in base_chains:
        if chain.priority_number is None or not chain.hook or not chain.type:
            continue
        key = f"{chain.family}/{chain.type}/{chain.hook}"
        priorities.setdefault(key, []).append(chain.priority_number)
    priorities_by_hook = {
        k: tuple(sorted(set(v))) for k, v in sorted(priorities.items())
    }
    controllers: set[str] = set()
    for t in nft_tables:
        controllers.update(t.controllers)
    return ExistingNftables(
        tables=nft_tables,
        controllers=tuple(sorted(controllers)),
        base_chains=base_chains,
        nat_usages=tuple(nat_usages),
        priorities_by_hook=priorities_by_hook,
        errors=tuple(errors),
        raw=data,
    )


def _contains_xt(node: Any) -> bool:
    if isinstance(node, Mapping):
        if "xt" in node:
            return True
        return any(_contains_xt(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_contains_xt(v) for v in node)
    return False


def _parse_prio_number(prio_raw: Any) -> int | None:
    if prio_raw is None:
        return None
    if isinstance(prio_raw, bool):
        return None
    if isinstance(prio_raw, (int, float)):
        return int(prio_raw)
    # nftables >= 1.0 can emit priority as {"base": ..., "offset": N}
    # (`priority filter - 1` / `priority dstnat + 10`).
    if isinstance(prio_raw, Mapping):
        base = _parse_prio_number(prio_raw.get("base", prio_raw.get("prio")))
        if base is None:
            return None
        try:
            offset = int(prio_raw.get("offset", 0) or 0)
        except (ValueError, TypeError):
            offset = 0
        return base + offset
    s = str(prio_raw).strip()
    # nft may render e.g. `filter - 1` / `filter + 1`; evaluate simple
    # `name [+-] N` forms against the standard table.
    m = re.match(r"^([A-Za-z0-9_\-]+)\s*([+\-])\s*(\d+)$", s)
    if m:
        base = priority_name_to_number(m.group(1))
        if base is not None:
            delta = int(m.group(3))
            return base + delta if m.group(2) == "+" else base - delta
    return priority_name_to_number(s)


def discover_existing_nftables(
    *,
    nft_binary: str | None = None,
    timeout: float = 10.0,
) -> ExistingNftables:
    """Co-existence detection: identify any prior nftables settings.

    Uses ``nft -j list ruleset`` (read-only).  If the `nft` binary is
    absent, or the kernel ruleset cannot be read (no permission, no
    nf_tables, ...), returns an honest ``available``/``can_list_ruleset``
    report with captured errors rather than pretending there are no
    existing tables.
    """
    nft = _find_nft_binary(nft_binary)
    if not nft:
        return ExistingNftables(available=False, errors=("nft binary not found",))
    version = _nft_version(nft, timeout=timeout)
    errors: list[str] = []
    # JSON listing first; capture stderr for diagnostics.
    result = run_command([nft, "-j", "list", "ruleset"], timeout=timeout)
    data: Any = None
    can_list = False
    if result.ok and result.stdout.strip():
        try:
            data = json.loads(result.stdout)
            can_list = True
        except json.JSONDecodeError as exc:
            errors.append(f"nft -j list ruleset: invalid json: {exc}")
            data = None
    if not can_list:
        err = result.stderr.strip() or result.error or f"exit {result.returncode}"
        errors.append(f"nft -j list ruleset failed: {err}")
        # Fall back to non-JSON listing; we still cannot fully parse it,
        # but we can at least report raw text honestly.
        text_result = run_command([nft, "list", "ruleset"], timeout=timeout)
        if text_result.ok:
            errors.append(
                "non-JSON nft list ruleset succeeded but was not parsed; raw text preserved"
            )
            return ExistingNftables(
                available=True,
                nft_binary=nft,
                nft_version=version,
                can_list_ruleset=True,
                errors=tuple(errors),
                raw=text_result.stdout,
            )
        errors.append(
            f"nft list ruleset failed: {text_result.stderr.strip() or text_result.error}"
        )
        return ExistingNftables(
            available=True,
            nft_binary=nft,
            nft_version=version,
            can_list_ruleset=False,
            errors=tuple(errors),
        )
    parsed = parse_nft_ruleset_json(data)
    return ExistingNftables(
        available=True,
        nft_binary=nft,
        nft_version=version,
        can_list_ruleset=True,
        tables=parsed.tables,
        controllers=parsed.controllers,
        base_chains=parsed.base_chains,
        nat_usages=parsed.nat_usages,
        priorities_by_hook=parsed.priorities_by_hook,
        errors=tuple(errors) + parsed.errors,
        raw=data,
    )


# ---------------------------------------------------------------------------
# Top-level discovery
# ---------------------------------------------------------------------------


def discover(
    *,
    ip_binary: str | None = None,
    nft_binary: str | None = None,
    sys_class_net: str = DEFAULT_SYS_CLASS_NET,
    proc_root: str = DEFAULT_PROC,
    etc: str = "/etc",
    var_lib: str = "/var/lib",
    run: str = "/run",
    var_run: str = "/var/run",
    timeout: float = 10.0,
    discover_virtualization_flag: bool = True,
    discover_nftables_flag: bool = True,
) -> DiscoveryReport:
    """Run every Discovery collector and return a JSON-serializable report.

    Read-only.  Failures in any single collector are captured in
    ``errors``; one failing source never aborts the rest.
    """
    errors: list[str] = []
    sources: list[str] = []
    notes: list[str] = []
    interfaces: list[Interface] = []
    try:
        interfaces = discover_interfaces(
            ip_binary=ip_binary,
            sys_class_net=sys_class_net,
            timeout=timeout,
            with_addresses=True,
        )
        sources.append("interfaces+addresses")
    except Exception as exc:  # noqa: BLE001 - discovery must not crash callers
        errors.append(f"discover_interfaces failed: {exc!r}")
    routes: list[Route] = []
    routing_rules: list[RoutingRule] = []
    try:
        routes, routing_rules = discover_routes(ip_binary=ip_binary, timeout=timeout)
        sources.append("routes")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"discover_routes failed: {exc!r}")
    bridges: list[Bridge] = []
    try:
        bridges = discover_bridges(
            interfaces=interfaces,
            ip_binary=ip_binary,
            sys_class_net=sys_class_net,
            timeout=timeout,
        )
        sources.append("bridges")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"discover_bridges failed: {exc!r}")
    providers: list[VirtualizationProvider] = []
    if discover_virtualization_flag:
        try:
            providers = discover_virtualization(
                proc_root=proc_root,
                timeout=timeout,
                etc=etc,
                var_lib=var_lib,
                run=run,
                var_run=var_run,
            )
            sources.append("virtualization")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"discover_virtualization failed: {exc!r}")
    existing = ExistingNftables()
    if discover_nftables_flag:
        try:
            existing = discover_existing_nftables(
                nft_binary=nft_binary, timeout=timeout
            )
            sources.append("nftables-coexistence")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"discover_existing_nftables failed: {exc!r}")
    host = {
        "hostname": socket.gethostname(),
        "nodename": os.uname().nodename if hasattr(os, "uname") else None,
        "sys_class_net": sys_class_net,
        "proc_root": proc_root,
        "uid": os.getuid() if hasattr(os, "getuid") else None,
        "read_only": True,
    }
    return DiscoveryReport(
        generated_at_unix=time.time(),
        host=host,
        interfaces=tuple(interfaces),
        device_tree=build_device_tree(interfaces),
        routes=tuple(routes),
        routing_rules=tuple(routing_rules),
        bridges=tuple(bridges),
        virtualization=tuple(providers),
        existing_nftables=existing,
        sources=tuple(sources),
        errors=tuple(errors),
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="discovery",
        description="Read-only Discovery subsystem; prints a JSON report. Changes nothing.",
    )
    parser.add_argument("--pretty", action="store_true", help="pretty-print JSON")
    parser.add_argument(
        "--no-virtualization",
        action="store_true",
        help="skip LXC/Libvirt/Docker discovery",
    )
    parser.add_argument(
        "--no-nftables",
        action="store_true",
        help="skip nftables co-existence detection",
    )
    parser.add_argument(
        "--timeout", type=float, default=10.0, help="per-command timeout seconds"
    )
    parser.add_argument(
        "--section",
        choices=[
            "interfaces",
            "routes",
            "bridges",
            "virtualization",
            "nftables",
            "all",
        ],
        default="all",
        help="emit only one section",
    )
    args = parser.parse_args(argv)
    if args.section == "all":
        report = discover(
            timeout=args.timeout,
            discover_virtualization_flag=not args.no_virtualization,
            discover_nftables_flag=not args.no_nftables,
        )
        payload: Any = report.to_dict()
    else:
        if args.section == "interfaces":
            payload = [
                _jsonable(asdict(i)) for i in discover_interfaces(timeout=args.timeout)
            ]
        elif args.section == "routes":
            routes, rules = discover_routes(timeout=args.timeout)
            payload = {
                "routes": [_jsonable(asdict(r)) for r in routes],
                "routing_rules": [_jsonable(asdict(r)) for r in rules],
            }
        elif args.section == "bridges":
            payload = [
                _jsonable(asdict(b)) for b in discover_bridges(timeout=args.timeout)
            ]
        elif args.section == "virtualization":
            payload = [
                _jsonable(asdict(p))
                for p in discover_virtualization(timeout=args.timeout)
            ]
        else:
            payload = _jsonable(
                asdict(discover_existing_nftables(timeout=args.timeout))
            )
    json.dump(payload, sys.stdout, indent=2 if args.pretty else None, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
