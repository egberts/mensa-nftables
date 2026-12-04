#!/usr/bin/env python3
"""Interface topology discovery — stacked network interfaces.

Implements doc/DESIGN-interfaces.md.

Runs AFTER src/discovery.py has enumerated network interfaces and collected
basic attributes. Augments the interface inventory with position/role in
the Linux network-device hierarchy. The three attributes are INDEPENDENT,
not mutually exclusive. Read-only; creates nothing; modifies nothing.

Attributes
----------
- **stackable**: interface capable of serving as a LOWER device for another
  network device. e.g. `eth0` can serve as lower of a VLAN interface even
  when no VLAN interfaces currently exist. (topology projection/prediction)
- **stacked**: interface that currently has an UPPER device. e.g. `eth0`,
  `eth1` are lower devices of `bond0`.
- **upper device**: interface that currently has one or more LOWER devices.
  e.g. `bond0` is the upper device of `eth0` and `eth1`.

Relationship discovery (kernel topology, not naming conventions)
----------------------------------------------------------------
- `/sys/class/net/<interface>/lower_*` — interfaces for which THIS iface is
  the upper device (its lower devices).
- `/sys/class/net/<interface>/upper_*` — interfaces for which THIS iface is
  the lower device (its upper devices).
- `ip -d link show` — detailed link attributes + interface type.
- **Relationships recorded as references to interface inventory entries,
  preferably interface indices (ifindex), not just names.**

Annotation (consistent with src/tui/first_stage.py + 2nd-stage)
---------------------------------------------------------------
`NAME (status=…, foreign=…, type=…, upper=…, lower=…)` — `upper`/`lower`
added inside the parentheses **if applicable** (empty `-` otherwise).

Output / recreate: `python3 src/tui/interfaces.py [--json]`. Augments
`src/discovery.py`; supports later zone assignment, interface grouping,
and projection of potential network-device relationships.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field, asdict
from typing import Any, Mapping, Sequence

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

try:
    import discovery  # type: ignore
except Exception:  # pragma: no cover
    discovery = None  # type: ignore

SYS_CLASS_NET = "/sys/class/net"


@dataclass
class DeviceRef:
    """Reference to an interface inventory entry; prefer ifindex."""

    name: str
    ifindex: int | None = None


@dataclass
class InterfaceTopology:
    """Interface + stacked-hierarchy attributes (all independent)."""

    name: str
    ifindex: int | None = None
    kind: str | None = None
    link_type: str | None = None
    operstate: str | None = None
    master: str | None = None
    # attributes
    stackable: bool = False
    stacked: bool = False  # currently has an upper device
    is_upper_device: bool = False  # currently has >=1 lower device
    # relationships (references; prefer ifindex)
    upper_devices: tuple[DeviceRef, ...] = ()  # upper_* (this is lower)
    lower_devices: tuple[DeviceRef, ...] = ()  # lower_* (this is upper)
    # ---- topology relationship + packet traversal semantics ----
    topology: str | None = None
    traversal: str | None = None
    topology_relationship: str | None = None
    traversal_direction: str | None = None
    # raw extras
    raw: Mapping[str, Any] = field(default_factory=dict)

    # convenience aliases
    @property
    def upper(self) -> bool:
        return self.is_upper_device

    @property
    def lower(self) -> bool:
        return self.stacked

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["upper"] = self.is_upper_device
        d["lower"] = self.stacked
        return d


# ---------------------------------------------------------------------------
# stackable classification
# ---------------------------------------------------------------------------

# kernel kinds/link types that cannot serve as a lower device.
_NON_STACKABLE = {"loopback", "noop", "dummy-no"}


def is_stackable(name: str, kind: str | None, link_type: str | None, flags=()) -> bool:
    """Capable of serving as a lower device for another network device."""
    if name == "lo":
        return False
    if (kind or "") in _NON_STACKABLE or (link_type or "") in _NON_STACKABLE:
        return False
    if (link_type or "") == "loopback" or "LOOPBACK" in flags:
        return False
    return True


# ---------------------------------------------------------------------------
# sysfs relationship discovery
# ---------------------------------------------------------------------------


def _sysfs_links(
    ifname: str, prefix: str, sys_class_net: str = SYS_CLASS_NET
) -> list[DeviceRef]:
    """Read /sys/class/net/<iface>/<prefix>* symlinks -> DeviceRef list."""
    base = os.path.join(sys_class_net, ifname)
    out: list[DeviceRef] = []
    try:
        entries = os.listdir(base)
    except OSError:
        return out
    for entry in entries:
        if not entry.startswith(prefix):
            continue
        link_path = os.path.join(base, entry)
        try:
            target = os.path.basename(os.readlink(link_path))
        except OSError:
            # not a symlink; derive name from suffix
            target = entry[len(prefix) :]
        if not target:
            continue
        ifindex = None
        idx_text = None
        try:
            with open(os.path.join(sys_class_net, target, "ifindex")) as f:
                idx_text = f.read().strip()
        except OSError:
            idx_text = None
        if idx_text:
            try:
                ifindex = int(idx_text)
            except ValueError:
                ifindex = None
        out.append(DeviceRef(name=target, ifindex=ifindex))
    return sorted(
        out, key=lambda r: (r.ifindex if r.ifindex is not None else 1 << 30, r.name)
    )


def lower_devices(ifname: str, sys_class_net: str = SYS_CLASS_NET) -> list[DeviceRef]:
    """/sys/class/net/<iface>/lower_* — interfaces for which iface is upper."""
    return _sysfs_links(ifname, "lower_", sys_class_net)


def upper_devices(ifname: str, sys_class_net: str = SYS_CLASS_NET) -> list[DeviceRef]:
    """/sys/class/net/<iface>/upper_* — interfaces for which iface is lower."""
    return _sysfs_links(ifname, "upper_", sys_class_net)


# ---------------------------------------------------------------------------
# discovery + augmentation
# ---------------------------------------------------------------------------


def _from_discovery(timeout: float) -> list[Any]:
    if discovery is None:
        return []
    return discovery.discover_interfaces(with_addresses=False, timeout=timeout)


def _ip_link_show_detailed(timeout: float) -> list[dict]:
    """`ip -d link show` JSON (detailed link attributes + interface type)."""
    ip = shutil.which("ip") or next(
        (
            p
            for p in ("/sbin/ip", "/usr/sbin/ip", "/bin/ip", "/usr/bin/ip")
            if os.path.isfile(p) and os.access(p, os.X_OK)
        ),
        "ip",
    )
    try:
        proc = subprocess.run(
            [ip, "-j", "-d", "link", "show"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            return [e for e in data if isinstance(e, dict)]
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        pass
    return []


def discover_interface_topology(
    *,
    timeout: float = 5.0,
    sys_class_net: str = SYS_CLASS_NET,
    override: Sequence[str] | None = None,
) -> list[InterfaceTopology]:
    """Enumerate interfaces (src/discovery.py + `ip -d link show`) and augment
    each with stackable/stacked/upper/lower + relationships (ifindex refs)."""
    raw_by_name: dict[str, dict] = {
        e.get("ifname"): e for e in _ip_link_show_detailed(timeout) if e.get("ifname")
    }

    names: list[str]
    kind_by_name: dict[str, str | None] = {}
    linktype_by_name: dict[str, str | None] = {}
    operstate_by_name: dict[str, str | None] = {}
    master_by_name: dict[str, str | None] = {}
    ifindex_by_name: dict[str, int | None] = {}
    flags_by_name: dict[str, tuple] = {}

    if override is not None:
        names = list(override)
    else:
        discovered = _from_discovery(timeout)
        names = [i.ifname for i in discovered]
        for i in discovered:
            kind_by_name[i.ifname] = i.kind
            linktype_by_name[i.ifname] = i.link_type
            operstate_by_name[i.ifname] = i.operstate
            master_by_name[i.ifname] = i.master
            ifindex_by_name[i.ifname] = i.ifindex
            flags_by_name[i.ifname] = tuple(getattr(i, "flags", ()) or ())
        # merge `ip -d link show`
        for nm, e in raw_by_name.items():
            names.append(nm) if nm not in names else None
            kind_by_name[nm] = (e.get("linkinfo") or {}).get(
                "info_kind"
            ) or kind_by_name.get(nm)
            linktype_by_name[nm] = e.get("link_type") or linktype_by_name.get(nm)
            operstate_by_name[nm] = e.get("operstate") or operstate_by_name.get(nm)
            master_by_name[nm] = e.get("master") or master_by_name.get(nm)
            try:
                ifindex_by_name[nm] = (
                    int(e.get("ifindex"))
                    if e.get("ifindex") is not None
                    else ifindex_by_name.get(nm)
                )
            except (ValueError, TypeError):
                pass
            flags_by_name[nm] = tuple(e.get("flags") or flags_by_name.get(nm, ()))
        # de-dup, preserve order
        seen = set()
        ordered = []
        for n in names:
            if n and n not in seen:
                seen.add(n)
                ordered.append(n)
        names = ordered
        # sysfs fallback names
        if not names:
            try:
                names = sorted(os.listdir(sys_class_net))
            except OSError:
                names = []

    # resolve ifindex for refs
    def ifindex_of(nm: str) -> int | None:
        if nm in ifindex_by_name and ifindex_by_name[nm] is not None:
            return ifindex_by_name[nm]
        try:
            with open(os.path.join(sys_class_net, nm, "ifindex")) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return None

    result: list[InterfaceTopology] = []
    for nm in names:
        lowers = lower_devices(nm, sys_class_net)
        uppers = upper_devices(nm, sys_class_net)
        # fill missing names into inventory
        kind = kind_by_name.get(nm)
        lt = linktype_by_name.get(nm)
        flags = flags_by_name.get(nm, ())
        idx = ifindex_of(nm)
        stacked = bool(uppers)
        is_upper = bool(lowers)
        # bond/bridge masters count as upper too (kernel always makes upper_* but be safe)
        result.append(
            InterfaceTopology(
                name=nm,
                topology=_topology_of(kind, raw_by_name.get(nm, {}))[0],
                traversal=_topology_of(kind, raw_by_name.get(nm, {}))[1],
                topology_relationship=_topology_of(kind, raw_by_name.get(nm, {}))[2],
                traversal_direction=_topology_of(kind, raw_by_name.get(nm, {}))[3],
                ifindex=idx,
                kind=kind,
                link_type=lt,
                operstate=operstate_by_name.get(nm),
                master=master_by_name.get(nm),
                stackable=is_stackable(nm, kind, lt, flags),
                stacked=stacked,
                is_upper_device=is_upper,
                upper_devices=tuple(uppers),
                lower_devices=tuple(lowers),
                raw=raw_by_name.get(nm, {}),
            )
        )
    result.sort(key=lambda t: (t.ifindex if t.ifindex is not None else 1 << 30, t.name))
    return result


# ---------------------------------------------------------------------------
# annotation (upper/lower added inside parentheses if applicable)
# ---------------------------------------------------------------------------


def _fmt_refs(refs: Sequence[DeviceRef]) -> str:
    if not refs:
        return "-"
    parts = []
    for r in refs:
        parts.append(f"{r.name}#{r.ifindex}" if r.ifindex is not None else r.name)
    return "|".join(parts)


def _topology_of(kind, raw):
    info = ((raw or {}).get("linkinfo") or {}).get("info_data") or {}
    try:
        if discovery is not None and hasattr(discovery, "interface_topology_traversal"):
            return discovery.interface_topology_traversal(kind, info)
    except Exception:
        pass
    return (None, None, None, None)


def annotate(
    topo: InterfaceTopology,
    *,
    extra: str = "",
    order: str = "status-foreign-type",
    keys: bool = True,
) -> str:
    """`NAME (status, foreign, type, upper=…, lower=…)`. upper/lower if applicable.

    order: 'status-foreign-type' (1st-stage pulldown) or 'status-type-foreign'
    (2nd-stage Topology col-1; DESIGN-TUI-2nd-stage.md).
    keys=False (2nd-stage col-1): bare values, NO `key=`, just value text.
    """
    status = (topo.operstate or "unknown").lower()
    typ = topo.kind or topo.link_type or ("loopback" if topo.name == "lo" else "ether")
    # foreign association (reuse first_stage if available)
    foreign = "-"
    try:
        import first_stage as _fs  # type: ignore

        foreign = "|".join(_fs.foreign_associations(topo.name)) or "none"
    except Exception:  # noqa: BLE001
        pass
    if keys:
        if order == "status-type-foreign":
            parts = [f"status={status}", f"type={typ}", f"foreign={foreign}"]
        else:
            parts = [f"status={status}", f"foreign={foreign}", f"type={typ}"]
    else:
        if order == "status-type-foreign":
            parts = [status, typ, foreign]
        else:
            parts = [status, foreign, typ]
    if topo.stackable:
        parts.append("stackable")
    else:
        parts.append("non-stackable")
    if topo.is_upper_device:
        u = _fmt_refs(topo.lower_devices)
        parts.append(f"upper={u}" if keys else u)  # has lower devices
    if topo.stacked:
        lo = _fmt_refs(topo.upper_devices)
        parts.append(f"lower={lo}" if keys else lo)  # is a lower device (has upper)
    if extra:
        parts.append(extra)
    return f"{topo.name} ({', '.join(parts)})"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="interfaces", description="Stacked network-interface topology (read-only)."
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    topo = discover_interface_topology(timeout=args.timeout)
    if args.json:
        json.dump([t.to_dict() for t in topo], sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        for t in topo:
            print(annotate(t))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
