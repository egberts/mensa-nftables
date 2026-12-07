#!/usr/bin/env python3
"""Interface identification + stackability for second-stage topology.

Reuses src/discovery.py. Computes `upper`/`lower`/`stackable` and, key
requirement, **compatibility**: pare down the list of available devices for
a *device-based topology*. A device already grouped under another topology
device is not offered under a different one.

Observed example (real kernel topology):
    virbr0 (upper of vnet6)   vnet6 (lower; upper=virbr0)
    virbr1 (upper of vnet7)   vnet7 (lower; upper=virbr1)
    virbr2 (upper of vnet8)   vnet8 (lower; upper=virbr2)
`vnet6`/`vnet7`/`vnet8` are only stackable-with `virbr0`/`virbr1`/`virbr2`
respectively, not with every bridge.

doc/DESIGN-TUI-2nd-stage.md §3.1/§3.2. Read-only. Implementation may live in
`discovery.py` or `identify.py`; here `identify.py` augments discovery.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Iterable, Mapping, Sequence

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

try:
    import discovery  # type: ignore
except Exception:  # pragma: no cover
    discovery = None  # type: ignore


# ---------------------------------------------------------------------------
# normalize relationships (prefer ifindex; accept discovery Interface or dict)
# ---------------------------------------------------------------------------


def _name(x: Any) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, Mapping):
        return str(x.get("name") or x.get("ifname") or "")
    return str(getattr(x, "name", None) or getattr(x, "ifname", "") or "")


def _ifindex(x: Any) -> int | None:
    if isinstance(x, Mapping):
        v = x.get("ifindex")
    else:
        v = getattr(x, "ifindex", None)
    try:
        return int(v) if v is not None else None
    except (ValueError, TypeError):
        return None


def _refs(value: Any) -> list[tuple[str, int | None]]:
    """Normalize upper/lower refs: list of (name,ifindex) | names | DeviceRef."""
    out: list[tuple[str, int | None]] = []
    if not value or isinstance(value, bool):
        return out
    if isinstance(value, (str, Mapping)) or hasattr(value, "name"):
        value = [value]
    for item in value:
        if isinstance(item, str):
            out.append((item, None))
        elif isinstance(item, Mapping):
            out.append((_name(item), _ifindex(item)))
        elif isinstance(item, (tuple, list)) and item:
            out.append(
                (
                    str(item[0]),
                    item[1] if len(item) > 1 and isinstance(item[1], int) else None,
                )
            )
        else:
            n = _name(item)
            if n:
                out.append((n, _ifindex(item)))
    return out


def upper_refs(dev: Any) -> list[tuple[str, int | None]]:
    """`upper_*` / master: interfaces for which `dev` is the lower device."""
    refs = _refs(_get(dev, "upper_devices")) + _refs(_get(dev, "upper"))
    master = _get(dev, "master")
    if master:
        refs.append((str(master), None))
    # de-dup
    seen = set()
    out = []
    for r in refs:
        if r[0] and r[0] not in seen:
            seen.add(r[0])
            out.append(r)
    return out


def lower_refs(dev: Any) -> list[tuple[str, int | None]]:
    """`lower_*` / slaves: interfaces for which `dev` is the upper device."""
    refs = (
        _refs(_get(dev, "lower_devices"))
        + _refs(_get(dev, "lower"))
        + _refs(_get(dev, "slaves"))
    )
    seen = set()
    out = []
    for r in refs:
        if r[0] and r[0] not in seen:
            seen.add(r[0])
            out.append(r)
    return out


def _get(dev: Any, key: str) -> Any:
    if isinstance(dev, Mapping):
        return dev.get(key)
    if isinstance(dev, str):
        return None
    return getattr(dev, key, None)


def name_of(dev: Any) -> str:
    return _name(dev)


def ifindex_of(dev: Any) -> int | None:
    return _ifindex(dev)


def is_stackable(dev: Any) -> bool:
    """Capable of serving as a lower device for another NETWORK INTERFACE DEVICE.

    `stackable` refers ONLY to network interface devices, NOT zones. Zones
    may have sub-topology and are inherently nestable, but that is not what
    we call `stackable`. (See topology assignment in src/tui/second_stage.py.)
    """
    nm = name_of(dev)
    if _get(dev, "kind") == "zone" or nm.startswith("zone:") or _get(dev, "topology_kind") == "zone":
        return False                         # `stackable` is for interfaces, not zones
    if _get(dev, "stackable") is not None:
        return bool(_get(dev, "stackable"))
    nm = name_of(dev)
    if nm == "lo":
        return False
    if discovery is not None and hasattr(discovery, "_is_stackable"):
        return discovery._is_stackable(
            nm, _get(dev, "kind"), _get(dev, "link_type"), _get(dev, "flags") or ()
        )
    return (str(_get(dev, "kind") or "") != "loopback") and (
        str(_get(dev, "link_type") or "") != "loopback"
    )


# ---------------------------------------------------------------------------
# compatibility: stackable WITH a given topology device
# ---------------------------------------------------------------------------


def _same(a_name: str, a_idx: int | None, b_name: str, b_idx: int | None) -> bool:
    if a_idx is not None and b_idx is not None:
        return a_idx == b_idx
    return a_name == b_name


def stackable_with(candidate: Any, topology_device: Any | None) -> bool:
    """Can `candidate` be stacked with `topology_device`? (pare-down filter)

    Revised DESIGN-TUI-2nd-stage + corrections:

    - candidate `stackable`; candidate != topology device; topology `stackable`;
    - **focus on actual `lower` -> available `upper`**: if `candidate` already
      has an `upper`, that upper must BE the topology device. e.g.
      `vnet7` (upper=virbr1) appears only under `virbr1`; `virbr1` is NOT
      stackable-with `virbr0`/`virbr2`. Which `vnetN` maps to which `virbrN`
      is read from actual kernel `lower_*`/`upper_*`, not name conventions.
    - **empty topology device**: when the topology device has no known ports,
      non-eliminated candidates may still be offered (same foreign/kind
      checks below), even if they are currently stacked elsewhere. This lets
      an as-yet-empty bridge accept an available `vnetN`.
    - **not stackable with same `kind`** (a bridge isn't stacked on a bridge):
      `virbr1` not with `virbr0`/`virbr2`; `docker0` not with `br-*`.
    - **same foreign SW component** when both known (`docker`->`docker`,
      `libvirt`->`libvirt`).
    """
    if not is_stackable(candidate):
        return False
    if topology_device is None:
        return True
    if _same(
        name_of(candidate),
        ifindex_of(candidate),
        name_of(topology_device),
        ifindex_of(topology_device),
    ):
        return False
    if not is_stackable(topology_device):
        return False
    # not stackable two devices of the same kind (bridge-on-bridge etc.)
    ck = str(_get(candidate, "kind") or _get(candidate, "link_type") or "").lower()
    tk = str(
        _get(topology_device, "kind") or _get(topology_device, "link_type") or ""
    ).lower()
    # actual lower/port list is authoritative when the topology device has
    # one (e.g. `eth0` must be a port of `br0`).
    lowers = lower_refs(topology_device)
    # `br-*`/`docker0`/`virbr*`... same-kind exclusion applies to containers/bridges
    # already-grouped under another upper -> only its actual upper
    uppers = upper_refs(candidate)
    if uppers:
        tname = name_of(topology_device)
        tidx = ifindex_of(topology_device)
        if any(_same(u_name, u_idx, tname, tidx) for u_name, u_idx in uppers):
            return True
        # A stacked candidate normally belongs only to its current upper.
        # Keep an empty topology device (no known ports) usable, so an
        # available same-foreign `vnetN` is not hidden from a new bridge.
        if lowers:
            return False
    if lowers:
        cname = name_of(candidate)
        cidx = ifindex_of(candidate)
        return any(_same(cname, cidx, l_name, l_idx) for l_name, l_idx in lowers)
    # same foreign SW component when both known
    if not _same_foreign(candidate, topology_device):
        return False
    # not stackable with same kind when ungrouped
    if ck and tk and ck == tk:
        return False
    # `docker0` NOT `br-ffffffffffff`-style; `br-*` are separate communication
    # streams (kind/foreign already excluded above). return final.
    return True


def foreign_associations(dev: Any) -> list[str]:
    """Possible foreign SW component(s) for this interface."""
    try:
        import first_stage as _fs  # type: ignore

        return _fs.foreign_associations(name_of(dev))
    except Exception:  # noqa: BLE001
        nm = name_of(dev).lower()
        if nm.startswith("virbr") or nm.startswith("vnet"):
            return ["libvirt"]
        if nm == "docker0" or nm.startswith("br-"):
            return ["docker"]
        if nm.startswith("lxdbr"):
            return ["lxd"]
        if nm.startswith("lxcbr"):
            return ["lxc"]
        return []


def _same_foreign(a: Any, b: Any) -> bool:
    """same foreign SW component when both known (`docker`->`docker`,`libvirt`->`libvirt`)."""
    fa = set(foreign_associations(a))
    fb = set(foreign_associations(b))
    if fa and fb:
        return bool(fa & fb)
    if fa or fb:
        return False  # one known foreign, other not -> incompatible
    return True


def _is_docker_bridge(dev: Any) -> bool:
    """`br-<id>` Docker-created bridge (e.g. `br-ffffffffffff`)."""
    nm = name_of(dev).lower()
    if not nm.startswith("br-"):
        return False
    # docker network bridges; `br0` (no dash) is not this style
    # known Docker/foreign association when available
    return True


def related_interfaces(topology_device: Any | None) -> list[str]:
    """Lower/upper interfaces related to a topology device (deduped)."""
    if topology_device is None:
        return []
    out: list[str] = []
    for name, _idx in lower_refs(topology_device) + upper_refs(topology_device):
        if name and name not in out:
            out.append(name)
    return out


def remaining_with_related(
    remaining: Iterable[Any],
    topology_device: Any | None,
    *,
    eliminated: Iterable[str] = (),
) -> list[str]:
    """`remaining` plus related non-eliminated interfaces (order preserved)."""
    elim = {e for e in eliminated}
    out: list[str] = []
    seen: set[str] = set()
    for item in remaining:
        nm = _name(item)
        if nm and nm not in seen:
            seen.add(nm)
            out.append(nm)
    for nm in related_interfaces(topology_device):
        if nm not in seen and nm not in elim:
            seen.add(nm)
            out.append(nm)
    return out


def eligible_devices(
    remaining: Iterable[Any],
    topology_device: Any | None,
    *,
    eliminated: Iterable[str] = (),
    iface_map: Mapping[str, Any] | None = None,
) -> list[str]:
    """Parse down available devices for a device-based topology.

    `remaining` ∩ `stackable_with(candidate, topology_device)` minus
    `eliminated`. Order preserved. Empty if topology device not stackable.
    """
    elim = {e for e in eliminated}
    out: list[str] = []
    for item in remaining:
        nm = _name(item)
        if not nm or nm in elim:
            continue
        cand = item
        if iface_map is not None and nm in iface_map:
            cand = iface_map[nm]
        if stackable_with(cand, topology_device):
            out.append(nm)
    return out
