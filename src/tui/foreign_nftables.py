#!/usr/bin/env python3
"""Foreign nftables co-existence checker for mensa-nftables.

Implements doc/DESIGN-foreign-nftables.md.

Axiom
-----
mensa-nftables shall not modify foreign SW components' nftables.

This module is deliberately read-only: it never adds, inserts, replaces,
deletes, flushes, or otherwise mutates any nftables/iptables object on
any host, and it never rewrites any foreign component's configuration.
Foreign tables are inspection-only resources.

Primary goal
------------
Avoidance of overlapping table names and auto-generating new table/chain
names for mensa-nftables.

Steps (doc/DESIGN-foreign-nftables.md)
------------------------------------------
Inputs:
  1. Identification of all existing table/chains using `nft list ruleset`.
  2. Using a list of known/installed/active foreign SW components:
       - identify their foreign table/chain names, if possible
       - using foreign SW components' controller or configuration file(s),
         obtain their nftables/iptables ruleset, if any.
  3. Read in any currently-defined mensa-nftables JSON configuration
     settings for its own table/chain naming.

After identifying all the foreign SW components' nftables:
  - Report any conflict before going any further.

`check_foreign_nftables()` runs steps in order: collect inputs -> build
foreign inventory -> read mensa naming config -> DETECT CONFLICTS ->
(only if no conflicts) auto-generate non-overlapping mensa table/chain
names.  Conflicts are reported in a `ForeignNftablesReport` with
`ok=False`, `conflict_count > 0`, and per-conflict evidence; nothing is
applied.  `main()` exits non-zero when any conflict is found
("before going any further").

Foreign components (known/installed/active)
-------------------------------------------
Docker, LXC, LXD, Libvirt, firewalld, UFW, Fail2ban, Kubernetes
kube-proxy, Calico, Podman/Netavark, Tailscale, Incus, iptables-nft,
iptables-legacy, systemd-networkd, OpenVPN, WireGuard/wg-quick, ... .
For each, this module records which vectors match: known executable,
running process, controller socket, known tables/chains, and ruleset
obtained from controller or configuration file.  Reuses
`src/discovery.py` for read-only system discovery.

Reuses `src/discovery.py`.  Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field, asdict
from typing import Any, Iterable, Mapping, Sequence

# Reuse the read-only Discovery subsystem (src/discovery.py).
_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

try:
    import discovery  # type: ignore
except Exception:  # pragma: no cover - discovery is a sibling module
    discovery = None  # type: ignore


SCHEMA_VERSION = 1

#: ownership axiom (DESIGN-foreign-nftables.md).
AXIOM = "mensa-nftables shall not modify foreign SW components' nftables"
#: primary goal.
GOAL = (
    "avoidance of overlapping table names and auto-generating new "
    "table/chain names for mensa-nftables"
)

#: prefix/namespace for auto-generated mensa-nftables table/chain names.
MENSA_NAMESPACE = "mensa"
MENSA_TABLE_PREFIX = "mensa_"
MENSA_CHAIN_PREFIX = "mensa_"

# nftables address families.
NFT_FAMILIES = ("ip", "ip6", "inet", "arp", "bridge", "netdev")

# nftables object name grammar (family-agnostic; conservative subset).
_NFT_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,255}$")


# ---------------------------------------------------------------------------
# Known foreign software components
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ForeignComponent:
    """A known independent software component that may use Netfilter."""

    name: str
    classification: (
        str  # dedicated_table_owner | shared_ruleset_consumer | indirect_netfilter_user
    )
    executables: tuple[str, ...] = ()
    process_names: tuple[str, ...] = ()
    known_tables: tuple[str, ...] = ()  # table names (family not assumed)
    known_chains: tuple[str, ...] = ()
    table_name_patterns: tuple[str, ...] = ()
    chain_name_patterns: tuple[str, ...] = ()
    controller_commands: tuple[tuple[str, ...], ...] = ()  # read-only dumps
    ruleset_commands: tuple[tuple[str, ...], ...] = ()  # read-only ruleset dumps
    config_paths: tuple[str, ...] = ()
    notes: str = ""


DEDICATED_TABLE_OWNER = "dedicated_table_owner"
SHARED_RULESET_CONSUMER = "shared_ruleset_consumer"
INDIRECT_NETFILTER_USER = "indirect_netfilter_user"


#: baseline list of known foreign SW components (docs + observed world).
KNOWN_FOREIGN_COMPONENTS: tuple[ForeignComponent, ...] = (
    ForeignComponent(
        name="docker",
        classification=DEDICATED_TABLE_OWNER,
        executables=("docker", "dockerd", "containerd", "podman-docker"),
        process_names=(
            "dockerd",
            "docker",
            "containerd",
            "containerd-shim",
            "containerd-shim-runc-v2",
            "docker-proxy",
        ),
        known_tables=("docker", "docker-bridges"),
        known_chains=(
            "DOCKER",
            "DOCKER-USER",
            "DOCKER-FORWARD",
            "DOCKER-ISOLATION-STAGE-1",
            "DOCKER-ISOLATION-STAGE-2",
            "DOCKER-ISOLATION",
            "DOCKER-CT",
            "DOCKER-BRIDGE",
            "DOCKER-INTERNAL",
            "DOCKER-INGRESS",
            "DOCKER-NAT-INPUT",
            "DOCKER-SWARM",
            "DOCKER-SERVICE",
        ),
        chain_name_patterns=(r"^DOCKER(?:[-_].*)?$", r"^docker(?:[-_].*)?$"),
        controller_commands=(
            ("docker", "info"),
            ("docker", "network", "inspect", "bridge"),
        ),
        config_paths=("/etc/docker/daemon.json",),
        notes="Docker native nftables (inet docker / docker-bridges) or "
        "iptables-nft/iptables-legacy backend (ip/ip6 tables).",
    ),
    ForeignComponent(
        name="libvirt",
        classification=DEDICATED_TABLE_OWNER,
        executables=(
            "virsh",
            "libvirtd",
            "virtqemud",
            "virtnetworkd",
            "virtnwfilterd",
            "qemu-kvm",
            "qemu-system-x86_64",
        ),
        process_names=(
            "libvirtd",
            "virtqemud",
            "virtnetworkd",
            "virtnwfilterd",
            "virtlogd",
            "qemu-kvm",
            "qemu-system-x86_64",
            "dnsmasq",
        ),
        known_tables=(
            "libvirt",
            "libvirt_network",
            "libvirt_network_ip6",
            "nwfilter",
            "libvirt-nwfilter",
        ),
        known_chains=(
            "guest_input",
            "guest_output",
            "guest_cross",
            "guest_nat",
            "guest_forward",
            "LIBVIRT_INP",
            "LIBVIRT_OUT",
            "LIBVIRT_FWI",
            "LIBVIRT_FWO",
            "LIBVIRT_FWX",
            "LIBVIRT_FWD",
            "LIBVIRT_PRT",
            "LIBVIRT_PSI",
            "LIBVIRT_PSO",
        ),
        table_name_patterns=(r"^libvirt(?:[-_].*)?$",),
        chain_name_patterns=(r"^guest_", r"^LIBVIRT_", r"^libvirt_"),
        controller_commands=(
            ("virsh", "net-list", "--all"),
            ("virsh", "nwfilter-list"),
        ),
        config_paths=(
            "/etc/libvirt/libvirtd.conf",
            "/etc/libvirt/qemu.conf",
            "/etc/libvirt/qemu/networks",
            "/etc/libvirt/nwfilter",
            "/etc/nftables/nft-libvirt.nft",
        ),
        notes="libvirt network + nwfilter; reserved names in "
        "nft-libvirt; iptables or nftables backend.",
    ),
    ForeignComponent(
        name="lxc",
        classification=DEDICATED_TABLE_OWNER,
        executables=("lxc-ls", "lxc-info", "lxc-start", "lxc", "lxc-attach"),
        process_names=("lxc-start", "lxc-monitor", "lxc-user-nic", "lxc-net"),
        known_tables=("lxc",),
        known_chains=(
            "lxc-input",
            "lxc-forward",
            "lxc-output",
            "lxc-postrouting",
            "lxc-nat",
            "lxc-OUTPUT",
        ),
        chain_name_patterns=(r"^lxc-", r"^LXC-"),
        controller_commands=(("lxc-ls", "-f"),),
        config_paths=("/etc/lxc/default.conf", "/etc/lxc/lxc.conf", "/var/lib/lxc"),
        notes="LXC containers.",
    ),
    ForeignComponent(
        name="lxd",
        classification=DEDICATED_TABLE_OWNER,
        executables=("lxd", "lxc"),
        process_names=("lxd", "lxd-agent"),
        known_tables=("lxd",),
        chain_name_patterns=(r"^fwd\.", r"^pstrt\.", r"^inp\.", r"^out\.", r"^nat\."),
        controller_commands=(("lxc", "network", "list", "--format", "json"),),
        config_paths=("/var/lib/lxd", "/var/snap/lxd/common/lxd"),
        notes="LXD managed bridge firewalling (inet lxd).",
    ),
    ForeignComponent(
        name="incus",
        classification=DEDICATED_TABLE_OWNER,
        executables=("incus",),
        known_tables=("incus",),
        notes="Incus managed bridge firewalling.",
    ),
    ForeignComponent(
        name="firewalld",
        classification=DEDICATED_TABLE_OWNER,
        executables=("firewall-cmd", "firewalld"),
        process_names=("firewalld",),
        known_tables=("firewalld",),
        chain_name_patterns=(r"^filter_", r"^nat_", r"^mangle_", r"^raw_"),
        controller_commands=(("firewall-cmd", "--list-all"),),
        config_paths=("/etc/firewalld",),
        notes="firewalld native nftables backend (inet firewalld).",
    ),
    ForeignComponent(
        name="ufw",
        classification=SHARED_RULESET_CONSUMER,
        executables=("ufw",),
        known_chains=(
            "ufw",
            "ufw-before-input",
            "ufw-after-input",
            "ufw-before-forward",
            "ufw-after-forward",
            "ufw-before-output",
            "ufw-after-output",
            "ufw-user-input",
            "ufw-user-forward",
            "ufw-user-output",
        ),
        chain_name_patterns=(r"^ufw",),
        controller_commands=(("ufw", "status", "verbose"),),
        config_paths=("/etc/ufw",),
        notes="UFW via iptables-nft/iptables; ufw-* chains.",
    ),
    ForeignComponent(
        name="fail2ban",
        classification=SHARED_RULESET_CONSUMER,
        executables=("fail2ban-client", "fail2ban-server"),
        process_names=("fail2ban-server",),
        table_name_patterns=(r"^f2b", r"^fail2ban"),
        chain_name_patterns=(r"^f2b", r"^fail2ban"),
        controller_commands=(("fail2ban-client", "status"),),
        notes="May insert rules into tables managed by another component.",
    ),
    ForeignComponent(
        name="kubernetes-kube-proxy",
        classification=DEDICATED_TABLE_OWNER,
        executables=("kube-proxy",),
        process_names=("kube-proxy",),
        known_tables=("kube-proxy",),
        notes="kube-proxy nftables mode.",
    ),
    ForeignComponent(
        name="calico",
        classification=DEDICATED_TABLE_OWNER,
        executables=("calico-node",),
        table_name_patterns=(r"^cali",),
        chain_name_patterns=(r"^cali",),
        notes="Calico dataplane.",
    ),
    ForeignComponent(
        name="podman-netavark",
        classification=DEDICATED_TABLE_OWNER,
        executables=("podman", "netavark"),
        known_tables=("netavark",),
        notes="Podman Netavark backend.",
    ),
    ForeignComponent(
        name="tailscale",
        classification=DEDICATED_TABLE_OWNER,
        executables=("tailscale", "tailscaled"),
        process_names=("tailscaled",),
        known_tables=("tailscale",),
        table_name_patterns=(r"^tailscale", r"^ts"),
        chain_name_patterns=(r"^ts-", r"^tailscale"),
        notes="Tailscale Netfilter modes.",
    ),
    # iptables compatibility frontends
    ForeignComponent(
        name="iptables-nft",
        classification=INDIRECT_NETFILTER_USER,
        executables=(
            "iptables-nft",
            "ip6tables-nft",
            "iptables-nft-save",
            "ip6tables-nft-save",
            "iptables",
            "ip6tables",
            "iptables-save",
            "ip6tables-save",
        ),
        ruleset_commands=(("iptables-nft-save",), ("ip6tables-nft-save",)),
        notes="iptables frontend on nftables kernel backend; rules appear "
        "in conventional ip/ip6/arp/bridge tables.",
    ),
    ForeignComponent(
        name="iptables-legacy",
        classification=INDIRECT_NETFILTER_USER,
        executables=(
            "iptables-legacy",
            "ip6tables-legacy",
            "iptables-legacy-save",
            "ip6tables-legacy-save",
        ),
        ruleset_commands=(("iptables-legacy-save",), ("ip6tables-legacy-save",)),
        notes="legacy iptables kernel backend.",
    ),
    ForeignComponent(
        name="systemd-networkd",
        classification=INDIRECT_NETFILTER_USER,
        executables=("networkctl", "systemd-networkd"),
        process_names=("systemd-networkd",),
        notes="NFTSet= can populate pre-existing nftables sets.",
    ),
    ForeignComponent(
        name="openvpn",
        classification=INDIRECT_NETFILTER_USER,
        executables=("openvpn",),
        process_names=("openvpn",),
        notes="may run admin scripts installing firewall rules.",
    ),
    ForeignComponent(
        name="wireguard-wg-quick",
        classification=INDIRECT_NETFILTER_USER,
        executables=("wg-quick", "wg", "wireguard"),
        notes="wg-quick PostUp/PostDown hooks may install rules.",
    ),
    ForeignComponent(
        name="nftables",
        classification=INDIRECT_NETFILTER_USER,
        executables=("nft",),
        config_paths=(
            "/etc/nftables.conf",
            "/etc/nftables.d",
            "/etc/nftables",
            "/etc/sysconfig/nftables.conf",
            "/usr/lib/systemd/scripts/nftables.conf",
            "/etc/iptables",
            "/etc/iptables.up.rules",
            "/etc/iptables.rules",
        ),
        notes="hand-written / distro nftables + iptables-restore files.",
    ),
)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ForeignTable:
    family: str
    name: str
    chains: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    controllers: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.family}/{self.name}".lower()


@dataclass(frozen=True)
class ForeignRuleset:
    """A ruleset obtained from a foreign controller or configuration file."""

    source: str  # command or file path
    source_kind: str  # controller | config-file | kernel-nftables | iptables-save
    controller: str | None
    format: str  # nft-json | nft-text | iptables-save
    family: str | None = None
    tables: tuple[str, ...] = ()
    chains: tuple[str, ...] = ()  # "family/table/chain" triples
    table_chains: tuple[tuple[str, str, str], ...] = ()  # (family, table, chain)
    raw: str | None = None
    parsed: Any = None
    ok: bool = True
    error: str | None = None


@dataclass(frozen=True)
class Conflict:
    kind: str  # table_name_overlap | chain_name_overlap | reserved_name | mensa_internal_duplicate | ...
    severity: str  # error | warning
    name: str
    mensa_name: str | None = None
    mensa_family: str | None = None
    mensa_table: str | None = None
    foreign_name: str | None = None
    foreign_family: str | None = None
    foreign_table: str | None = None
    foreign_software: str | None = None
    source: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class MensaNames:
    """mensa-nftables' own table/chain naming (from JSON configuration)."""

    tables: tuple[tuple[str, str], ...] = ()  # (family, name)
    chains: tuple[tuple[str, str, str], ...] = ()  # (family, table, name)
    table_names: tuple[str, ...] = ()
    chain_names: tuple[str, ...] = ()
    raw_sources: tuple[str, ...] = ()
    raw_configuration: Any = None


@dataclass(frozen=True)
class ForeignComponentStatus:
    name: str
    classification: str
    installed: bool = False
    active: bool = False
    known_tables: tuple[str, ...] = ()
    known_chains: tuple[str, ...] = ()
    executables_found: tuple[str, ...] = ()
    processes_running: tuple[str, ...] = ()
    ruleset_sources: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class ForeignNftablesReport:
    schema_version: int = SCHEMA_VERSION
    axiom: str = AXIOM
    goal: str = GOAL
    ok: bool = True
    conflict_count: int = 0
    conflicts: tuple[Conflict, ...] = ()
    # inputs
    existing_tables: tuple[ForeignTable, ...] = ()  # from `nft list ruleset`
    nft_list_ruleset_ok: bool = False
    nft_list_ruleset_errors: tuple[str, ...] = ()
    known_foreign_components: tuple[str, ...] = ()
    installed_foreign_components: tuple[str, ...] = ()
    active_foreign_components: tuple[str, ...] = ()
    foreign_components: tuple[ForeignComponentStatus, ...] = ()
    foreign_rulesets: tuple[ForeignRuleset, ...] = ()
    mensa_configuration: MensaNames = field(default_factory=MensaNames)
    # union of everything foreign
    foreign_table_names: tuple[str, ...] = ()
    foreign_chain_names: tuple[str, ...] = ()
    foreign_tables: tuple[ForeignTable, ...] = ()
    # primary goal outputs
    mensa_owned_tables_ok: tuple[tuple[str, str], ...] = ()
    generated_table_names: tuple[tuple[str, str], ...] = ()  # (family, generated)
    generated_chain_names: tuple[str, ...] = ()
    suggested_mensa_table: tuple[str, str] | None = None
    errors: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))

    def to_json(self, pretty: bool = True) -> str:
        return json.dumps(self.to_dict(), indent=2 if pretty else None, sort_keys=True)


class ConflictError(RuntimeError):
    """Raised when a conflict is found; reporting happens before going further."""

    def __init__(self, report: ForeignNftablesReport):
        self.report = report
        super().__init__(
            f"{report.conflict_count} conflict(s) found; refusing to go any further"
        )


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


# ---------------------------------------------------------------------------
# read-only command helpers
# ---------------------------------------------------------------------------


def _which(name: str) -> str | None:
    if discovery is not None and hasattr(discovery, "_which"):
        return discovery._which(name)
    return shutil.which(name)


def _run(
    cmd: Sequence[str], timeout: float = 15.0
) -> tuple[bool, str, str, int | None]:
    """Read-only subprocess; never raises. (ok, stdout, stderr, returncode)."""
    if not cmd or _which(cmd[0]) is None and not os.path.isfile(cmd[0]):
        return False, "", "not-found", None
    try:
        proc = subprocess.run(
            [(_which(cmd[0]) or cmd[0]), *[str(c) for c in cmd[1:]]],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C", "LANG": "C"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", repr(exc), None
    ok = proc.returncode == 0
    return ok, proc.stdout or "", proc.stderr or "", proc.returncode


# ---------------------------------------------------------------------------
# Input 1: all existing table/chains via `nft list ruleset`
# ---------------------------------------------------------------------------


def list_existing_nftables(
    *, nft_binary: str | None = None, timeout: float = 15.0
) -> tuple[tuple[ForeignTable, ...], bool, tuple[str, ...]]:
    """Identify all existing table/chains using `nft list ruleset`.

    Prefer JSON (`nft -j list ruleset`); fall back to `nft list ruleset`
    text scanning for table/chain names.  Read-only.  Honest when `nft`
    is absent or the kernel ruleset cannot be read (no permission).
    """
    errors: list[str] = []
    # Reuse Discovery if available.
    if discovery is not None and nft_binary is None:
        try:
            existing = discovery.discover_existing_nftables(timeout=timeout)
            tables = tuple(
                ForeignTable(
                    family=t.family,
                    name=t.name,
                    chains=tuple(c.name for c in t.chains),
                    sources=("nft list ruleset",),
                    controllers=t.controllers,
                )
                for t in existing.tables
            )
            if existing.can_list_ruleset:
                return tables, True, tuple(existing.errors)
            errors.extend(existing.errors)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"discovery.discover_existing_nftables failed: {exc!r}")
    nft = nft_binary or _which("nft")
    if not nft:
        errors.append("nft executable not found")
        return (), False, tuple(errors)
    ok, out, err, rc = _run([nft, "-j", "list", "ruleset"], timeout=timeout)
    if ok and out.strip():
        try:
            parsed = json.loads(out)
            return _tables_from_nft_json(parsed), True, tuple(errors)
        except json.JSONDecodeError as exc:
            errors.append(f"nft -j list ruleset invalid json: {exc}")
    else:
        errors.append(f"nft -j list ruleset failed: {(err or '').strip() or rc}")
    # text fallback for names
    ok2, out2, err2, rc2 = _run([nft, "list", "ruleset"], timeout=timeout)
    if ok2 and out2.strip():
        fam_table_chain = scan_nftables_text_names(out2)
        return (
            _tables_from_triples(fam_table_chain, source="nft list ruleset"),
            True,
            tuple(errors),
        )
    errors.append(f"nft list ruleset failed: {(err2 or '').strip() or rc2}")
    return (), False, tuple(errors)


def _tables_from_nft_json(doc: Any) -> tuple[ForeignTable, ...]:
    if discovery is not None:
        try:
            parsed = discovery.parse_nft_ruleset_json(doc)
            return tuple(
                ForeignTable(
                    family=t.family,
                    name=t.name,
                    chains=tuple(c.name for c in t.chains),
                    sources=("nft -j list ruleset",),
                    controllers=t.controllers,
                )
                for t in parsed.tables
            )
        except Exception:  # noqa: BLE001
            pass
    # minimal independent parser
    tables: dict[tuple[str, str], set[str]] = {}
    entries = (
        doc.get("nftables", [])
        if isinstance(doc, Mapping)
        else (doc if isinstance(doc, list) else [])
    )
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        t = entry.get("table")
        if isinstance(t, Mapping) and t.get("name") and t.get("family"):
            tables.setdefault((str(t["family"]), str(t["name"])), set())
        c = entry.get("chain")
        if isinstance(c, Mapping) and c.get("name"):
            key = (str(c.get("family", "inet")), str(c.get("table", "")))
            tables.setdefault(key, set()).add(str(c["name"]))
    return tuple(
        ForeignTable(
            family=fam,
            name=name,
            chains=tuple(sorted(chains)),
            sources=("nft -j list ruleset",),
        )
        for (fam, name), chains in sorted(tables.items())
    )


def _tables_from_triples(
    triples: Sequence[tuple[str, str, str | None]], source: str
) -> tuple[ForeignTable, ...]:
    tables: dict[tuple[str, str], set[str]] = {}
    for fam, name, chain in triples:
        key = (fam or "inet", name)
        tables.setdefault(key, set())
        if chain:
            tables[key].add(chain)
    return tuple(
        ForeignTable(
            family=fam, name=name, chains=tuple(sorted(chains)), sources=(source,)
        )
        for (fam, name), chains in sorted(tables.items())
    )


# ---------------------------------------------------------------------------
# nftables text scanner (names only; includes followed read-only)
# ---------------------------------------------------------------------------

_ADD_TABLE_RE = re.compile(
    r"(?m)^\s*add\s+table\s+(ip|ip6|inet|arp|bridge|netdev)\s+("
    + r'"?[\w.\-]+"?'
    + r")\s*$"
)
_INCLUDE_RE = re.compile(r'(?m)^\s*include\s+"([^"]+)"')


def _unquote(s: str) -> str:
    return s.strip().strip('"')


_TABLE_OPEN_RE = re.compile(
    r"\btable\s+(ip|ip6|inet|arp|bridge|netdev)\s+(" + r'"?[\w.\-]+"?' + r")\s*\{"
)
_CHAIN_OPEN_RE = re.compile(r"\bchain\s+(" + r'"?[\w.\-]+"?' + r")\s*\{")
_ADD_CHAIN_FULL_RE = re.compile(
    r"(?m)^\s*add\s+chain\s+(ip|ip6|inet|arp|bridge|netdev)\s+("
    + r'"?[\w.\-]+"?'
    + r")\s+("
    + r'"?[\w.\-]+"?'
    + r")\s*(?:\{|$)"
)


def _strip_nft_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        if "#" in line:
            line = line.split("#", 1)[0]
        out.append(line)
    return "\n".join(out)


def _matching_brace(text: str, open_idx: int) -> int:
    """Index of `}` matching `{` at open_idx, or len(text)."""
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def scan_nftables_text_names(text: str) -> list[tuple[str, str, str | None]]:
    """Extract (family, table, chain) triples from nftables text.

    Nesting-aware: `chain NAME { ... }` inside a `table FAMILY NAME { ... }`
    body is attributed to the enclosing table.  `add table` / `add chain`
    forms and `add chain FAMILY TABLE NAME` are handled.  Best effort;
    names only.
    """
    triples: list[tuple[str, str, str | None]] = []
    cleaned = _strip_nft_comments(text)
    tables: list[tuple[str, str]] = []

    # `add table FAMILY NAME` (no body)
    for m in _ADD_TABLE_RE.finditer(cleaned):
        key = (m.group(1), _unquote(m.group(2)))
        if key not in tables:
            tables.append(key)
            triples.append((key[0], key[1], None))

    # `table FAMILY NAME { body }`
    for m in _TABLE_OPEN_RE.finditer(cleaned):
        fam = m.group(1)
        name = _unquote(m.group(2))
        tables.append((fam, name))
        triples.append((fam, name, None))
        open_brace = cleaned.index("{", m.start())
        close = _matching_brace(cleaned, open_brace)
        body = cleaned[open_brace + 1 : close]
        for cm in _CHAIN_OPEN_RE.finditer(body):
            triples.append((fam, name, _unquote(cm.group(1))))
        for am in re.finditer(
            r"(?m)^\s*add\s+chain\s+(?:(?:ip|ip6|inet|arp|bridge|netdev)\s+"
            + r'"?[\w.\-]+"?'
            + r"\s+)?("
            + r'"?[\w.\-]+"?'
            + r")\s*(?:\{|$)",
            body,
        ):
            triples.append((fam, name, _unquote(am.group(1))))

    # top-level `add chain FAMILY TABLE NAME`
    for m in _ADD_CHAIN_FULL_RE.finditer(cleaned):
        triples.append((m.group(1), _unquote(m.group(2)), _unquote(m.group(3))))
    return triples


def scan_nftables_config(
    path: str, *, _visited: set[str] | None = None, _depth: int = 0
) -> list[tuple[str, str, str | None]]:
    """Scan an nftables config file + follow `include`s read-only (glob ok)."""
    if _visited is None:
        _visited = set()
    if _depth > 16:
        return []
    ap = os.path.abspath(path)
    if ap in _visited or not os.path.isfile(ap):
        return []
    _visited.add(ap)
    text = ""
    try:
        with open(ap, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    triples = scan_nftables_text_names(text)
    # follow includes
    base = os.path.dirname(ap)
    for m in _INCLUDE_RE.finditer(text):
        inc = m.group(1)
        candidates: list[str] = []
        if os.path.isabs(inc):
            candidates.append(inc)
        else:
            candidates.append(os.path.join(base, inc))
            candidates.append(os.path.join("/", inc.lstrip("./")))
        for cand in candidates:
            if any(ch in cand for ch in "*?["):
                import glob as _glob

                for match in _glob.glob(cand):
                    triples.extend(
                        scan_nftables_config(
                            match, _visited=_visited, _depth=_depth + 1
                        )
                    )
            elif os.path.isdir(cand):
                for root, _dirs, files in os.walk(cand):
                    for fn in sorted(files):
                        if fn.endswith(".nft") or fn.endswith(".conf"):
                            triples.extend(
                                scan_nftables_config(
                                    os.path.join(root, fn),
                                    _visited=_visited,
                                    _depth=_depth + 1,
                                )
                            )
            else:
                triples.extend(
                    scan_nftables_config(cand, _visited=_visited, _depth=_depth + 1)
                )
    return triples


# ---------------------------------------------------------------------------
# iptables-save parser (names; format used by iptables-restore)
# ---------------------------------------------------------------------------


def parse_iptables_save(
    text: str, family: str = "ip"
) -> list[tuple[str, str, str | None]]:
    """Parse iptables-save output -> (family, table, chain) triples.

    iptables tables don't map 1:1 to nftables families; we tag family as
    `iptables:<table-or-'*'>`-ish via `family` arg (ip/ip6). We keep the
    table name verbatim. Chain names from `:CHAIN POLICY`, `-N`, `-A/-I`.
    """
    triples: list[tuple[str, str, str | None]] = []
    current_table: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line == "COMMIT":
            current_table = None
            continue
        if line.startswith("*"):
            current_table = line[1:].strip()
            if current_table:
                triples.append((family, current_table, None))
            continue
        if line.startswith(":"):
            # :CHAIN POLICY [counters]
            name = line[1:].split(None, 1)[0].strip()
            if current_table and name:
                triples.append((family, current_table, name))
            continue
        m = re.match(r"-(N|A|I|R|P)\s+([^\s]+)", line)
        if m and current_table:
            chain = m.group(2).strip()
            if m.group(1) == "N":
                triples.append((family, current_table, chain))
            else:
                triples.append((family, current_table, chain))
    return triples


def _iptables_family_for(binary: str) -> str:
    return "ip6" if binary.startswith("ip6") else "ip"


# ---------------------------------------------------------------------------
# Input 2: known/installed/active foreign components + their rulesets
# ---------------------------------------------------------------------------


def _component_installed(c: ForeignComponent) -> tuple[bool, tuple[str, ...]]:
    found = tuple(sorted({p for e in c.executables if (p := _which(e))}))
    # `which` returns path; record executable name for readability
    names = tuple(sorted({e for e in c.executables if _which(e)}))
    return bool(names or found), names


def _component_active(
    c: ForeignComponent, proc_root: str = "/proc"
) -> tuple[bool, tuple[str, ...]]:
    """Running processes (scan /proc; no ps needed)."""
    wanted = {n.lower() for n in c.process_names}
    running: list[str] = []
    if not wanted:
        return False, ()
    try:
        pids = [p for p in os.listdir(proc_root) if p.isdigit()]
    except OSError:
        pids = []
    for pid in pids:
        try:
            comm = open(os.path.join(proc_root, pid, "comm")).read().strip().lower()
        except OSError:
            continue
        if comm in wanted or any(comm.startswith(w) for w in wanted if len(w) >= 4):
            running.append(comm)
    return bool(running), tuple(sorted(set(running)))


def _config_paths_exist(c: ForeignComponent, etc: str = "/etc") -> tuple[str, ...]:
    found: list[str] = []
    for p in c.config_paths:
        if os.path.exists(p):
            found.append(p)
    return tuple(found)


def discover_foreign_components(
    *,
    proc_root: str = "/proc",
    etc: str = "/etc",
    timeout: float = 15.0,
    registry: Sequence[ForeignComponent] = KNOWN_FOREIGN_COMPONENTS,
) -> tuple[ForeignComponentStatus, ...]:
    """Known/installed/active foreign SW components + any ruleset sources."""
    statuses: list[ForeignComponentStatus] = []
    # Cross-check with the read-only Discovery subsystem (src/discovery.py).
    virt_by_kind: dict[str, Any] = {}
    if discovery is not None:
        try:
            for p in discovery.discover_virtualization(
                timeout=timeout, proc_root=proc_root, etc=etc
            ):
                virt_by_kind[p.kind] = p
        except Exception:  # noqa: BLE001
            virt_by_kind = {}
    for c in registry:
        installed, exes = _component_installed(c)
        active, procs = _component_active(c, proc_root=proc_root)
        cfg_found = _config_paths_exist(c, etc=etc)
        installed = installed or bool(cfg_found)
        sources: list[str] = []
        # controller read-only dumps (best effort)
        for cmd in c.controller_commands:
            if _which(cmd[0]):
                ok, out, err, _ = _run(cmd, timeout=timeout)
                if ok and out.strip():
                    sources.append("controller:" + " ".join(cmd))
        for p in cfg_found:
            sources.append("config-file:" + p)
        # merge Discovery's virtualization detection (docker/lxc/lxd/libvirt)
        vkey = {
            "docker": "docker",
            "lxc": "lxc",
            "lxd": "lxd",
            "libvirt": "libvirt",
        }.get(c.name)
        if vkey and vkey in virt_by_kind:
            vp = virt_by_kind[vkey]
            installed = installed or bool(vp.detected or vp.executable_found)
            active = active or bool(vp.process_running or vp.controller_accessible)
        statuses.append(
            ForeignComponentStatus(
                name=c.name,
                classification=c.classification,
                installed=installed,
                active=active,
                known_tables=c.known_tables,
                known_chains=c.known_chains,
                executables_found=exes,
                processes_running=procs,
                ruleset_sources=tuple(sources),
                notes=c.notes,
            )
        )
    return tuple(statuses)


# ---------------------------------------------------------------------------
# Input 2b: obtain foreign nftables/iptables ruleset via controller or config
# ---------------------------------------------------------------------------


def obtain_foreign_rulesets(
    *,
    components: Sequence[ForeignComponent] = KNOWN_FOREIGN_COMPONENTS,
    nft_binary: str | None = None,
    timeout: float = 15.0,
    include_kernel_nftables: bool = True,
    include_iptables_save: bool = True,
    etc: str = "/etc",
) -> tuple[ForeignRuleset, ...]:
    """Obtain any foreign nftables/iptables ruleset, if any.

    Via controller (read-only dumps) or configuration file.  Never mutates.
    """
    rulesets: list[ForeignRuleset] = []

    # kernel nftables (`nft list ruleset`) is obtained in list_existing_nftables;
    # here we additionally capture iptables-compatible saves + config files.

    nft = nft_binary or _which("nft")

    # iptables-compatible saves (nftables backend or legacy)
    if include_iptables_save:
        for binary in (
            "iptables-save",
            "iptables-nft-save",
            "iptables-legacy-save",
            "ip6tables-save",
            "ip6tables-nft-save",
            "ip6tables-legacy-save",
        ):
            path = _which(binary)
            if not path:
                continue
            ok, out, err, _ = _run([path], timeout=timeout)
            if out.strip() and "COMMIT" in out or out.strip().startswith("*"):
                triples = parse_iptables_save(out, family=_iptables_family_for(binary))
                tables = tuple(sorted({t for _, t, _ in triples}))
                chains = tuple(sorted({c for _, _, c in triples if c}))
                rulesets.append(
                    ForeignRuleset(
                        source=binary,
                        source_kind="iptables-save",
                        controller=binary,
                        format="iptables-save",
                        family=_iptables_family_for(binary),
                        tables=tables,
                        chains=chains,
                        table_chains=tuple(triples),
                        raw=out,
                        ok=ok,
                        error=(err.strip() or None) if not ok else None,
                    )
                )
            elif not ok and err.strip():
                rulesets.append(
                    ForeignRuleset(
                        source=binary,
                        source_kind="iptables-save",
                        controller=binary,
                        format="iptables-save",
                        ok=False,
                        error=err.strip() or "no ruleset",
                    )
                )

    # nftables configuration files (read-only scan, includes followed)
    nft_config_candidates = [
        "/etc/nftables.conf",
        "/etc/nftables.d",
        "/etc/nftables",
        "/etc/sysconfig/nftables.conf",
        "/usr/lib/systemd/scripts/nftables.conf",
        "/etc/nftables/nftables.nft",
    ]
    seen_files: set[str] = set()
    for cand in nft_config_candidates:
        if os.path.isdir(cand):
            roots = [cand]
        elif os.path.isfile(cand):
            roots = [cand]
        else:
            continue
        for root in roots:
            files: list[str] = []
            if os.path.isfile(root):
                files = [root]
            else:
                for dirpath, _dirs, fnames in os.walk(root):
                    for fn in fnames:
                        if fn.endswith(".nft") or fn.endswith(".conf"):
                            files.append(os.path.join(dirpath, fn))
            for f in sorted(files):
                ap = os.path.abspath(f)
                if ap in seen_files:
                    continue
                seen_files.add(ap)
                triples = scan_nftables_config(f)
                if not triples:
                    continue
                tables = tuple(sorted({t for _, t, _ in triples}))
                chains = tuple(sorted({c for _, _, c in triples if c}))
                rulesets.append(
                    ForeignRuleset(
                        source=f,
                        source_kind="config-file",
                        controller="nftables",
                        format="nft-text",
                        tables=tables,
                        chains=chains,
                        table_chains=tuple(triples),
                        raw=None,
                        ok=True,
                    )
                )

    # iptables-restore configuration files
    for conf in (
        "/etc/iptables/rules.v4",
        "/etc/iptables/rules.v6",
        "/etc/iptables/rules",
        "/etc/iptables-rules",
        "/etc/iptables.rules",
        "/etc/iptables.conf",
        "/etc/iptables.up.rules",
        "/etc/iptables.down.rules",
        "/var/lib/iptables/rules-save",
    ):
        if not os.path.isfile(conf):
            continue
        try:
            with open(conf, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if "COMMIT" not in text and not text.lstrip().startswith("*"):
            continue
        family = (
            "ip6" if conf.endswith("v6") or "ip6" in os.path.basename(conf) else "ip"
        )
        triples = parse_iptables_save(text, family=family)
        rulesets.append(
            ForeignRuleset(
                source=conf,
                source_kind="config-file",
                controller="iptables",
                format="iptables-save",
                family=family,
                tables=tuple(sorted({t for _, t, _ in triples})),
                chains=tuple(sorted({c for _, _, c in triples if c})),
                table_chains=tuple(triples),
                raw=text,
                ok=True,
            )
        )

    # per-component controller ruleset dumps + per-component config files.
    for comp in components:
        # controller read-only ruleset dumps
        for cmd in comp.ruleset_commands:
            if not _which(cmd[0]):
                continue
            ok, out, err, _ = _run(cmd, timeout=timeout)
            if not out.strip():
                continue
            triples = _parse_ruleset_output(out, controller=comp.name)
            if triples or ok:
                rulesets.append(
                    ForeignRuleset(
                        source=" ".join(cmd),
                        source_kind="controller",
                        controller=comp.name,
                        format=_ruleset_format(out),
                        tables=tuple(sorted({t for _, t, _ in triples})),
                        chains=tuple(sorted({c for _, _, c in triples if c})),
                        table_chains=tuple(triples),
                        raw=out,
                        ok=ok,
                        error=(err.strip() or None) if not ok else None,
                    )
                )
        # per-component known configuration files (nftables / iptables-restore)
        for p in comp.config_paths:
            files: list[str] = []
            if os.path.isfile(p):
                files = [p]
            elif os.path.isdir(p):
                for dirpath, _dirs, fnames in os.walk(p):
                    for fn in fnames:
                        if (
                            fn.endswith(".nft")
                            or fn.endswith(".conf")
                            or fn.endswith(".xml")
                        ):
                            files.append(os.path.join(dirpath, fn))
            for f in sorted(files):
                try:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                if f.endswith(".nft") or (
                    "table" in text and ("chain" in text or "add table" in text)
                ):
                    triples = scan_nftables_config(f)
                    if triples:
                        rulesets.append(
                            ForeignRuleset(
                                source=f,
                                source_kind="config-file",
                                controller=comp.name,
                                format="nft-text",
                                tables=tuple(sorted({t for _, t, _ in triples})),
                                chains=tuple(sorted({c for _, _, c in triples if c})),
                                table_chains=tuple(triples),
                                ok=True,
                            )
                        )
                elif "COMMIT" in text or text.lstrip().startswith("*"):
                    triples = parse_iptables_save(text, family="ip")
                    rulesets.append(
                        ForeignRuleset(
                            source=f,
                            source_kind="config-file",
                            controller=comp.name,
                            format="iptables-save",
                            tables=tuple(sorted({t for _, t, _ in triples})),
                            chains=tuple(sorted({c for _, _, c in triples if c})),
                            table_chains=tuple(triples),
                            ok=True,
                        )
                    )

    # kernel nftables `nft list ruleset` (input 1) is authoritative;
    # controller dumps + config files are best-effort complements.
    return tuple(rulesets)


def _ruleset_format(out: str) -> str:
    s = out.lstrip()
    if s.startswith("{") or s.startswith("["):
        return "nft-json"
    if s.startswith("*") or "COMMIT" in out:
        return "iptables-save"
    return "nft-text"


def _parse_ruleset_output(
    out: str, controller: str
) -> list[tuple[str, str, str | None]]:
    """Extract (family, table, chain) triples from a controller dump."""
    s = out.lstrip()
    if s.startswith("{") or s.startswith("["):
        try:
            doc = json.loads(out)
            tables = _tables_from_nft_json(doc)
            triples: list[tuple[str, str, str | None]] = []
            for t in tables:
                triples.append((t.family, t.name, None))
                for c in t.chains:
                    triples.append((t.family, t.name, c))
            return triples
        except (json.JSONDecodeError, ValueError):
            return scan_nftables_text_names(out)
    if s.startswith("*") or "COMMIT" in out:
        return parse_iptables_save(out, family="ip")
    return scan_nftables_text_names(out)


# ---------------------------------------------------------------------------
# Input 3: currently-defined mensa-nftables JSON configuration (own naming)
# ---------------------------------------------------------------------------

# keys whose string value is a table name.
_TABLE_NAME_KEYS = ("table", "table_name", "own_table", "mensa_table", "tables_name")
# keys whose string value is a chain name.
_CHAIN_NAME_KEYS = (
    "chain",
    "chain_name",
    "own_chain",
    "mensa_chain",
    "base_chain",
    "chains_name",
)
# structural keys that are NOT object names.
_STRUCTURAL_KEYS = {
    "family",
    "address_family",
    "nft_family",
    "af",
    "type",
    "hook",
    "policy",
    "prio",
    "priority",
    "handle",
    "chains",
    "tables",
    "flags",
    "comment",
    "rules",
    "dev",
    "base",
    "offset",
    "name",
    "table",
    "chain",
    "table_name",
    "chain_name",
    "nftables",
    "configuration",
    "version",
    "own_table",
    "own_chain",
    "mensa_table",
    "mensa_chain",
    "base_chain",
    "base_chains",
    "table_prefix",
    "chain_prefix",
    "tables_name",
    "chains_name",
    "nftable",
    "nftables_config",
    "naming",
    "kind",
    "classification",
    "schema_version",
}


def _name(v: Any) -> str | None:
    if isinstance(v, str) and _NFT_NAME_RE.match(v.strip()):
        return v.strip()
    return None


def extract_mensa_names(config: Any, source: str = "") -> MensaNames:
    """Tolerant, noise-free extraction of mensa-nftables own naming."""
    tables: list[tuple[str, str]] = []
    chains: list[tuple[str, str, str]] = []
    table_names: list[str] = []
    chain_names: list[str] = []
    raw_sources: list[str] = [source] if source else []

    def add_table(fam: str, name: str | None) -> None:
        if name:
            tables.append((fam, name))
            table_names.append(name)

    def add_chain(fam: str, tbl: str, name: str | None) -> None:
        if name:
            chains.append((fam, tbl, name))
            chain_names.append(name)

    def scan_tables(node: Any, family: str) -> None:
        """`tables` value: list[obj|str] | map[name->obj]."""
        if isinstance(node, (list, tuple)):
            for v in node:
                if isinstance(v, str):
                    add_table(family, _name(v))
                elif isinstance(v, Mapping):
                    fam = (
                        _name(v.get("family"))
                        or _name(v.get("address_family"))
                        or family
                    )
                    nm = (
                        _name(v.get("name"))
                        or _name(v.get("table_name"))
                        or _name(v.get("table"))
                    )
                    add_table(fam, nm)
                    scan_chains(v.get("chains"), fam, nm or "")
        elif isinstance(node, Mapping):
            # map form {"name": {...}}; ignore structural keys
            for key, val in node.items():
                if key in _STRUCTURAL_KEYS:
                    continue
                fam = family
                nm = _name(key)
                if isinstance(val, Mapping):
                    fam = (
                        _name(val.get("family"))
                        or _name(val.get("address_family"))
                        or family
                    )
                    nm = _name(val.get("name")) or _name(val.get("table_name")) or nm
                    add_table(fam, nm)
                    scan_chains(val.get("chains"), fam, nm or "")
                else:
                    add_table(fam, nm)

    def scan_chains(node: Any, family: str, table: str) -> None:
        """`chains` value: list[obj|str] | map[name->obj]."""
        if isinstance(node, (list, tuple)):
            for v in node:
                if isinstance(v, str):
                    add_chain(family, table, _name(v))
                elif isinstance(v, Mapping):
                    nm = (
                        _name(v.get("name"))
                        or _name(v.get("chain_name"))
                        or _name(v.get("chain"))
                    )
                    add_chain(family, table, nm)
        elif isinstance(node, Mapping):
            for key, val in node.items():
                if key in _STRUCTURAL_KEYS:
                    continue
                nm = _name(key)
                if isinstance(val, Mapping):
                    nm = _name(val.get("name")) or _name(val.get("chain_name")) or nm
                add_chain(family, table, nm)

    def scan(node: Any, family: str = "inet", table: str | None = None) -> None:
        if isinstance(node, Mapping):
            fam = (
                _name(node.get("family")) or _name(node.get("address_family")) or family
            )
            cur_table = table
            # explicit table name keys
            for k in _TABLE_NAME_KEYS:
                if k == "tables":
                    continue
                nm = _name(node.get(k))
                if nm:
                    add_table(fam, nm)
                    cur_table = nm
            # `tables` container
            if isinstance(node.get("tables"), (list, Mapping, tuple)):
                scan_tables(node["tables"], fam)
            # explicit chain name keys
            for k in _CHAIN_NAME_KEYS:
                if k == "chains":
                    continue
                nm = _name(node.get(k))
                if nm:
                    add_chain(
                        fam,
                        cur_table
                        or _name(node.get("table"))
                        or _name(node.get("table_name"))
                        or table
                        or "",
                        nm,
                    )
            # `chains` container
            if isinstance(node.get("chains"), (list, Mapping, tuple)):
                scan_chains(node["chains"], fam, cur_table or table or "")
            # prefixes
            if isinstance(node.get("table_prefix"), str):
                table_names.append(node["table_prefix"])
            if isinstance(node.get("chain_prefix"), str):
                chain_names.append(node["chain_prefix"])
            # recurse (but not into containers we already consumed)
            for key, val in node.items():
                if key in ("tables", "chains"):
                    continue
                scan(val, fam, cur_table or table)
        elif isinstance(node, (list, tuple)):
            for v in node:
                scan(v, family, table)

    scan(config)

    def dedup(seq):
        seen = set()
        out = []
        for x in seq:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    return MensaNames(
        tables=tuple(dedup(tables)),
        chains=tuple(dedup(chains)),
        table_names=tuple(dedup(table_names)),
        chain_names=tuple(dedup(chain_names)),
        raw_sources=tuple(raw_sources),
        raw_configuration=config,
    )


def default_mensa_configuration_search_paths(
    *, cwd: str | None = None, etc: str = "/etc"
) -> list[str]:
    """Where currently-defined mensa-nftables JSON configuration might live."""
    cwd = cwd or os.getcwd()
    names = [
        "mensa-nftables.json",
        "mensa.json",
        "mensa-nftables-config.json",
        "nftables.json",
        "config.json",
        "nftables-config.json",
        "mensa-nftables.conf.json",
        "nft-common.json",
    ]
    dirs = [
        cwd,
        os.path.join(cwd, "src"),
        os.path.join(cwd, "src", "tui"),
        os.path.join(cwd, "config"),
        os.path.join(cwd, "build"),
        os.path.join(cwd, ".mensa-nftables"),
        os.path.join(etc, "mensa-nftables"),
        os.path.join(etc, "mensa"),
        "/etc/mensa-nftables",
        "/etc/mensa",
    ]
    out: list[str] = []
    for d in dirs:
        for n in names:
            out.append(os.path.join(d, n))
    # also any *mensa*.json under src/ and etc
    for base in (cwd, os.path.join(cwd, "src"), etc):
        if os.path.isdir(base):
            for dirpath, _dirs, files in os.walk(base):
                if any(
                    skip in dirpath
                    for skip in (".git", ".venv", "__pycache__", "node_modules")
                ):
                    continue
                for fn in files:
                    if fn.endswith(".json") and (
                        "mensa" in fn.lower() or "nftables" in fn.lower()
                    ):
                        out.append(os.path.join(dirpath, fn))
    return out


def load_mensa_configuration(
    paths: Sequence[str] | None = None,
    *,
    cwd: str | None = None,
    etc: str = "/etc",
) -> MensaNames:
    """Read currently-defined mensa-nftables JSON configuration settings
    for its own table/chain naming (tolerant; read-only)."""
    raw_sources: list[str] = []
    merged_tables: list[tuple[str, str]] = []
    merged_chains: list[tuple[str, str, str]] = []
    merged_table_names: list[str] = []
    merged_chain_names: list[str] = []
    raw_objects: list[Any] = []
    candidates = (
        list(paths)
        if paths
        else default_mensa_configuration_search_paths(cwd=cwd, etc=etc)
    )
    seen: set[str] = set()
    for path in candidates:
        ap = os.path.abspath(path)
        if ap in seen or not os.path.isfile(ap):
            continue
        seen.add(ap)
        try:
            with open(ap, encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        # only consider mensa-nftables-looking configs
        names = extract_mensa_names(data, source=ap)
        if not (names.tables or names.chains or names.table_names or names.chain_names):
            continue
        raw_sources.append(ap)
        raw_objects.append(data)
        merged_tables.extend(names.tables)
        merged_chains.extend(names.chains)
        merged_table_names.extend(names.table_names)
        merged_chain_names.extend(names.chain_names)

    def dedup(seq):
        seen = set()
        out = []
        for x in seq:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    return MensaNames(
        tables=tuple(dedup(merged_tables)),
        chains=tuple(dedup(merged_chains)),
        table_names=tuple(dedup(merged_table_names)),
        chain_names=tuple(dedup(merged_chain_names)),
        raw_sources=tuple(dedup(raw_sources)),
        raw_configuration=raw_objects or None,
    )


# ---------------------------------------------------------------------------
# Conflict detection (report before going any further)
# ---------------------------------------------------------------------------


def _norm(name: str | None) -> str:
    return (name or "").strip().lower()


def _is_reserved_foreign_name(
    name: str, registry: Sequence[ForeignComponent]
) -> tuple[bool, str | None]:
    n = _norm(name)
    for c in registry:
        if n in {_norm(x) for x in c.known_tables} or n in {
            _norm(x) for x in c.known_chains
        }:
            return True, c.name
        for pat in c.table_name_patterns + c.chain_name_patterns:
            try:
                if re.search(pat, name):
                    return True, c.name
            except re.error:
                continue
    # discovery controller attribution as extra evidence
    if discovery is not None:
        try:
            if discovery.attribute_controller(table_name=name, chain_name=name):
                who = next(
                    iter(
                        discovery.attribute_controller(table_name=name, chain_name=name)
                    ),
                    None,
                )
                return True, who
        except Exception:  # noqa: BLE001
            pass
    return False, None


def detect_conflicts(
    *,
    mensa: MensaNames,
    foreign_tables: Sequence[ForeignTable],
    foreign_rulesets: Sequence[ForeignRuleset],
    known_components: Sequence[ForeignComponent] = KNOWN_FOREIGN_COMPONENTS,
) -> tuple[Conflict, ...]:
    """Report any conflict: overlapping table names + chain names + reserved."""
    conflicts: list[Conflict] = []

    # Build foreign name index.
    foreign_table_keys = {
        (_norm(t.family), _norm(t.name)) for t in foreign_tables
    }  # (family, table) lower
    foreign_table_names = {_norm(t.name) for t in foreign_tables}
    foreign_chain_names_global = {_norm(c) for t in foreign_tables for c in t.chains}
    foreign_table_chain: set[tuple[str, str, str]] = (
        set()
    )  # (family, table, chain) lower
    foreign_source: dict[str, str] = {}
    for t in foreign_tables:
        for c in t.chains:
            foreign_table_chain.add((_norm(t.family), _norm(t.name), _norm(c)))
        for s in t.sources:
            foreign_source.setdefault(_norm(t.name), s)
    for rs in foreign_rulesets:
        for fam, tbl, chain in rs.table_chains:
            foreign_table_names.add(_norm(tbl))
            foreign_table_keys.add((_norm(fam), _norm(tbl)))
            if chain:
                foreign_chain_names_global.add(_norm(chain))
                foreign_table_chain.add((_norm(fam), _norm(tbl), _norm(chain)))
                foreign_source.setdefault(_norm(tbl), rs.source)
        for t in rs.tables:
            foreign_table_names.add(_norm(t))
        for c in rs.chains:
            foreign_chain_names_global.add(_norm(c))

    # Known-but-not-observed foreign names also reserve names.
    reserved_table_names = set(foreign_table_names)
    reserved_chain_names = set(foreign_chain_names_global)
    for comp in known_components:
        reserved_table_names.update(_norm(t) for t in comp.known_tables)
        reserved_chain_names.update(_norm(c) for c in comp.known_chains)

    # ---- mensa tables ----
    mensa_table_keys = {(_norm(f), _norm(n)) for f, n in mensa.tables}
    mensa_table_names = {_norm(n) for _, n in mensa.tables} | {
        _norm(n) for n in mensa.table_names
    }
    # internal duplicates within mensa config
    seen_keys: set[tuple[str, str]] = set()
    for fam, name in sorted(mensa.tables):
        key = (_norm(fam), _norm(name))
        if key in seen_keys:
            conflicts.append(
                Conflict(
                    kind="mensa_internal_duplicate",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    detail="duplicate mensa table in own configuration",
                )
            )
        seen_keys.add(key)

    for fam, name in sorted(mensa.tables):
        key = (_norm(fam), _norm(name))
        name_l = _norm(name)
        # overlapping table name (same family+name, or name anywhere foreign)
        if key in foreign_table_keys or name_l in reserved_table_names:
            conflicts.append(
                Conflict(
                    kind="table_name_overlap",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    foreign_name=name,
                    foreign_family=fam if key in foreign_table_keys else None,
                    source=foreign_source.get(name_l),
                    detail=f"mensa table '{fam}/{name}' overlaps a foreign table name",
                )
            )
        # reserved well-known foreign name
        reserved, who = _is_reserved_foreign_name(name, known_components)
        if reserved:
            conflicts.append(
                Conflict(
                    kind="reserved_name",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    foreign_software=who,
                    detail=f"mensa table name '{name}' is a well-known foreign component name",
                )
            )

    # ---- mensa chains ----
    seen_chains: set[tuple[str, str, str]] = set()
    for fam, tbl, name in sorted(mensa.chains):
        key = (_norm(fam), _norm(tbl), _norm(name))
        if key in seen_chains:
            conflicts.append(
                Conflict(
                    kind="mensa_internal_duplicate",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    mensa_table=tbl,
                    detail="duplicate mensa chain in own configuration",
                )
            )
        seen_chains.add(key)
        name_l = _norm(name)
        tbl_l = _norm(tbl)
        fam_l = _norm(fam)
        # chain name overlapping a foreign chain in the SAME table -> hard
        if (fam_l, tbl_l, name_l) in foreign_table_chain:
            conflicts.append(
                Conflict(
                    kind="chain_name_overlap",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    mensa_table=tbl,
                    foreign_name=name,
                    foreign_family=fam,
                    foreign_table=tbl,
                    source=foreign_source.get(tbl_l),
                    detail=f"mensa chain '{fam}/{tbl}/{name}' overlaps foreign chain in same table",
                )
            )
        # chain name in mensa table that equals a foreign chain name elsewhere
        elif name_l in reserved_chain_names:
            conflicts.append(
                Conflict(
                    kind="chain_name_overlap",
                    severity="warning",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    mensa_table=tbl,
                    foreign_name=name,
                    detail=f"mensa chain name '{name}' equals a known foreign chain name "
                    f"(nftables chains are table-scoped; verify intent)",
                )
            )
        # mensa chain placed inside a foreign table -> hard
        if (fam_l, tbl_l) in foreign_table_keys:
            conflicts.append(
                Conflict(
                    kind="mensa_chain_in_foreign_table",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    mensa_table=tbl,
                    foreign_table=tbl,
                    foreign_family=fam,
                    detail="mensa would add a chain inside a foreign table; "
                    "mensa must not modify foreign nftables",
                )
            )
        # reserved well-known chain name
        reserved, who = _is_reserved_foreign_name(name, known_components)
        if reserved:
            conflicts.append(
                Conflict(
                    kind="reserved_name",
                    severity="warning",
                    name=name,
                    mensa_name=name,
                    mensa_family=fam,
                    mensa_table=tbl,
                    foreign_software=who,
                    detail=f"mensa chain name '{name}' is a well-known foreign chain name",
                )
            )

    # ---- table_names-only entries (no family/table obj) still reserve ----
    mensa_tables_names_set = {_norm(n) for _, n in mensa.tables}
    for name in sorted(mensa_table_names - mensa_tables_names_set):
        if name in reserved_table_names:
            conflicts.append(
                Conflict(
                    kind="table_name_overlap",
                    severity="error",
                    name=name,
                    mensa_name=name,
                    detail=f"mensa table name '{name}' overlaps a known/foreign table name",
                )
            )
    # de-dup identical conflicts
    uniq: list[Conflict] = []
    seen_c = set()
    for c in conflicts:
        sig = (
            c.kind,
            c.name,
            c.mensa_name,
            c.mensa_table,
            c.foreign_name,
            c.foreign_table,
            c.source,
            c.severity,
        )
        if sig in seen_c:
            continue
        seen_c.add(sig)
        uniq.append(c)
    return tuple(uniq)


# ---------------------------------------------------------------------------
# Primary goal: auto-generate non-overlapping mensa table/chain names
# ---------------------------------------------------------------------------


def _sanitize(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.\-]", "_", name.strip())
    s = s.strip("._-") or "x"
    return s[:255]


def generate_mensa_name(
    base: str,
    *,
    taken: set[str],
    prefix: str = MENSA_TABLE_PREFIX,
    family: str | None = None,
    _kind: str = "table",
) -> str:
    """Auto-generate a mensa name guaranteed not to overlap `taken`.

    nftables-name-safe, namespaced with `mensa`, numeric suffix on
    collision.  Names are compared case-insensitively.
    """
    prefix = prefix or MENSA_NAMESPACE
    taken_l = {t.lower() for t in taken}
    root = _sanitize(base)
    # strip any existing prefix to avoid mensa_mensa_...
    if root.lower().startswith(prefix.lower()):
        root = root[len(prefix) :].lstrip("_-.") or "x"
    candidate = (
        f"{prefix}{root}" if not root.lower().startswith(prefix.lower()) else root
    )
    candidate = _sanitize(candidate)
    base_candidate = candidate
    n = 1
    while candidate.lower() in taken_l or candidate.lower() in {
        x.lower() for x in taken
    }:
        n += 1
        candidate = _sanitize(f"{base_candidate}_{n}")
    return candidate


def generate_mensa_names(
    *,
    foreign_table_names: set[str],
    foreign_chain_names: set[str],
    mensa_tables: Sequence[tuple[str, str]] = (),
    mensa_chains: Sequence[tuple[str, str, str]] = (),
    chain_names_wanted: Sequence[str] = (),
    families: Sequence[str] = ("inet",),
    namespace: str = MENSA_NAMESPACE,
    table_prefix: str = MENSA_TABLE_PREFIX,
    chain_prefix: str = MENSA_CHAIN_PREFIX,
) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...], tuple[str, str] | None]:
    """Generate non-overlapping mensa table/chain names.

    Returns (generated_tables [(family,name)], generated_chains, suggested).
    Generated names never collide with foreign or mensa-existing names.
    """
    taken_tables = {t.lower() for t in foreign_table_names}
    taken_tables |= {_norm(n) for _, n in mensa_tables}
    taken_chains = {c.lower() for c in foreign_chain_names}
    taken_chains |= {_norm(n) for _, _, n in mensa_chains}
    generated_tables: list[tuple[str, str]] = []
    for fam in families:
        # reuse mensa-named tables if already non-conflicting; else generate
        existing = next((n for f, n in mensa_tables if _norm(f) == _norm(fam)), None)
        if existing and _norm(existing) not in taken_tables - {_norm(existing)}:
            generated_tables.append((fam, existing))
            taken_tables.add(_norm(existing))
        else:
            name = generate_mensa_name(
                namespace,
                taken=taken_tables,
                prefix=table_prefix,
                family=fam,
                _kind="table",
            )
            generated_tables.append((fam, name))
            taken_tables.add(name.lower())
    generated_chains: list[str] = []
    wanted = list(chain_names_wanted) or [
        "input",
        "forward",
        "output",
        "prerouting",
        "postrouting",
    ]
    for chain in wanted:
        name = generate_mensa_name(
            chain, taken=taken_chains, prefix=chain_prefix, _kind="chain"
        )
        generated_chains.append(name)
        taken_chains.add(name.lower())
    suggested = generated_tables[0] if generated_tables else None
    return tuple(generated_tables), tuple(generated_chains), suggested


# ---------------------------------------------------------------------------
# Top-level check
# ---------------------------------------------------------------------------


def check_foreign_nftables(
    *,
    mensa_config_paths: Sequence[str] | None = None,
    mensa_configuration: Any = None,
    nft_binary: str | None = None,
    timeout: float = 15.0,
    proc_root: str = "/proc",
    etc: str = "/etc",
    cwd: str | None = None,
    families: Sequence[str] = ("inet",),
    chain_names_wanted: Sequence[str] = ("input", "forward", "output"),
    fail_on_conflict: bool = False,
    registry: Sequence[ForeignComponent] = KNOWN_FOREIGN_COMPONENTS,
) -> ForeignNftablesReport:
    """Run the full DESIGN-foreign-nftables.md pipeline. Read-only.

    Order: collect inputs -> foreign inventory -> mensa naming ->
    CONFLICTS first -> (no conflicts) generate safe mensa names.
    """
    errors: list[str] = []
    notes: list[str] = []

    # ---- Input 1: all existing table/chains via `nft list ruleset` ----
    existing_tables, nft_ok, nft_errors = list_existing_nftables(
        nft_binary=nft_binary, timeout=timeout
    )
    errors.extend(nft_errors)
    if not nft_ok:
        notes.append(
            "kernel `nft list ruleset` not readable; foreign inventory "
            "is built from known components + configuration files"
        )

    # ---- Input 2: known/installed/active foreign components + rulesets ----
    component_status = discover_foreign_components(
        proc_root=proc_root, etc=etc, timeout=timeout, registry=registry
    )
    installed = tuple(c.name for c in component_status if c.installed)
    active = tuple(c.name for c in component_status if c.active)
    known = tuple(c.name for c in registry)
    foreign_rulesets = obtain_foreign_rulesets(
        components=registry,
        nft_binary=nft_binary,
        timeout=timeout,
        etc=etc,
    )

    # ---- Input 3: mensa-nftables own table/chain naming (JSON) ----
    if mensa_configuration is not None:
        mensa = extract_mensa_names(mensa_configuration, source="<provided>")
    else:
        mensa = load_mensa_configuration(mensa_config_paths, cwd=cwd, etc=etc)

    # ---- union foreign inventory ----
    foreign_tables_map: dict[tuple[str, str], ForeignTable] = {
        (t.family.lower(), t.name.lower()): t for t in existing_tables
    }
    # foreign table names (name-level, family-agnostic) for conflict checks:
    foreign_table_names = {t.name.lower() for t in existing_tables}
    foreign_chain_names = {c.lower() for t in existing_tables for c in t.chains}
    for rs in foreign_rulesets:
        foreign_table_names.update(t.lower() for t in rs.tables)
        foreign_chain_names.update(c.lower() for c in rs.chains)
    for comp in registry:
        foreign_table_names.update(t.lower() for t in comp.known_tables)
        foreign_chain_names.update(c.lower() for c in comp.known_chains)
    if discovery is not None:
        foreign_table_names.update(
            k.lower() for k in getattr(discovery, "WELL_KNOWN_TABLE_NAMES", {}).keys()
        )

    # ---- conflicts FIRST (before going any further) ----
    conflicts = detect_conflicts(
        mensa=mensa,
        foreign_tables=existing_tables,
        foreign_rulesets=foreign_rulesets,
        known_components=registry,
    )
    # "Report any conflict before going any further."
    ok = len(conflicts) == 0

    # ---- primary goal: auto-generate non-overlapping mensa names ----
    generated_tables: tuple[tuple[str, str], ...] = ()
    generated_chains: tuple[str, ...] = ()
    suggested: tuple[str, str] | None = None
    mensa_owned_ok: tuple[tuple[str, str], ...] = ()
    if not conflicts:
        generated_tables, generated_chains, suggested = generate_mensa_names(
            foreign_table_names=foreign_table_names,
            foreign_chain_names=foreign_chain_names,
            mensa_tables=mensa.tables,
            mensa_chains=mensa.chains,
            chain_names_wanted=chain_names_wanted,
            families=families,
        )
        # mensa's own non-conflicting tables are acceptable to keep
        mensa_owned_ok = tuple(sorted(mensa.tables)) if ok else ()

    report = ForeignNftablesReport(
        ok=ok,
        conflict_count=len(conflicts),
        conflicts=conflicts,
        existing_tables=existing_tables,
        nft_list_ruleset_ok=nft_ok,
        nft_list_ruleset_errors=tuple(nft_errors),
        known_foreign_components=known,
        installed_foreign_components=installed,
        active_foreign_components=active,
        foreign_components=component_status,
        foreign_rulesets=foreign_rulesets,
        mensa_configuration=mensa,
        foreign_table_names=tuple(sorted(foreign_table_names)),
        foreign_chain_names=tuple(sorted(foreign_chain_names)),
        foreign_tables=tuple(foreign_tables_map.values()),
        mensa_owned_tables_ok=mensa_owned_ok,
        generated_table_names=generated_tables,
        generated_chain_names=generated_chains,
        suggested_mensa_table=suggested,
        errors=tuple(errors),
        notes=tuple(notes),
    )
    if fail_on_conflict and not ok:
        raise ConflictError(report)
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="foreign-nftables",
        description=(
            "Read-only foreign nftables co-existence checker. "
            f"AXIOM: {AXIOM}. GOAL: {GOAL}. "
            "Reports any conflict before going any further."
        ),
    )
    parser.add_argument(
        "--mensa-config",
        action="append",
        default=None,
        help="path to mensa-nftables JSON config (own table/chain naming); repeatable",
    )
    parser.add_argument("--nft-binary", default=None, help="path to nft")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument(
        "--family",
        action="append",
        default=None,
        help="nftables family for generated tables (default inet)",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    parser.add_argument(
        "--allow-conflicts",
        action="store_true",
        help="do not exit non-zero on conflict (still reports)",
    )
    args = parser.parse_args(argv)
    report = check_foreign_nftables(
        mensa_config_paths=args.mensa_config,
        nft_binary=args.nft_binary,
        timeout=args.timeout,
        families=tuple(args.family) if args.family else ("inet",),
        fail_on_conflict=False,
    )
    if args.json:
        print(report.to_json(pretty=True))
    else:
        _print_human(report)
    return 0 if (report.ok or args.allow_conflicts) else 1


def _print_human(report: ForeignNftablesReport) -> None:
    print("Foreign nftables co-existence check")
    print("=" * 72)
    print(f"AXIOM: {report.axiom}")
    print(f"GOAL:  {report.goal}")
    print()
    print(f"nft list ruleset readable: {report.nft_list_ruleset_ok}")
    print(
        f"existing tables: {len(report.existing_tables)}  "
        f"(chains: {sum(len(t.chains) for t in report.existing_tables)})"
    )
    for t in report.existing_tables:
        print(f"  {t.family}/{t.name} chains={len(t.chains)}")
    print()
    print(f"known foreign components:   {len(report.known_foreign_components)}")
    print(f"installed foreign components: {list(report.installed_foreign_components)}")
    print(f"active foreign components:    {list(report.active_foreign_components)}")
    print(f"foreign rulesets obtained:  {len(report.foreign_rulesets)}")
    print(f"mensa config sources:       {list(report.mensa_configuration.raw_sources)}")
    print(f"mensa own tables:           {list(report.mensa_configuration.tables)}")
    print(f"mensa own chains:           {list(report.mensa_configuration.chains)}")
    print()
    if report.conflicts:
        print(f"CONFLICTS ({report.conflict_count}) — before going any further:")
        for c in report.conflicts:
            print(f"  [{c.severity}] {c.kind}: {c.detail or c.name}")
            if c.source:
                print(f"      source: {c.source}")
    else:
        print("No conflicts.")
    print()
    print(f"ok={report.ok}")
    if not report.conflicts:
        print(f"suggested mensa table: {report.suggested_mensa_table}")
        print(f"generated mensa tables: {list(report.generated_table_names)}")
        print(f"generated mensa chains: {list(report.generated_chain_names)}")
    if report.errors:
        print("\nnotes/errors:")
        for e in list(report.errors) + list(report.notes):
            print(f"  - {e}")


if __name__ == "__main__":
    raise SystemExit(main())
