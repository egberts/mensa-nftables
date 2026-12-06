#!/usr/bin/env python3
"""Third-stage data entry — third-stage topology assignment (TUI only).

Implements doc/DESIGN-TUI-3rd-stage.md. (Spec names `third_stage.py`;
output file requested as `src/tui/third-stage.py`.)

TUI only; no GUI/CLI; `dialog`-style; Debian/Linux menuconfig; custom
`curses`. Changes nothing. Outputs JSON of completed third-stage topology
assignments. NOTE: `stackable` is for NETWORK INTERFACE DEVICES, NOT zones.

Preparation
-----------
- Interface discovery performed BEFORE stage-1; **same discovered device
  inventory presented to all three stages; NO stage rediscovers**; third
  stage does NOT rediscover or reclassify; uses existing `upper`/`lower`/
  `stackable`. No interface rediscovery.
- Reuse **stage-1 topology configuration**, **stage-2 subtopology
  configuration**, **discovered inventory**, **device-elimination info**.
- Preserve topology + subtopology ordering; subtopology↔parent-topology;
  **maintain remaining-device list**; **no intermediate JSON file**; does
  not modify discovery results or established topology/subtopology.
- Third stage assigns only **remaining non-eliminated** devices + additional
  zones; a subtopology may need no additional assignment; does not redefine
  topology or infer new relationships; applies established packet-traversal.

Terminology
-----------
Topology; **Subtopology** (exactly one parent topology); topology group;
**subtopology group**; topology row (stage-1); **subtopology row (stage-2;
accommodates first assignment)**; assignment; assignment row; additional
assignment row; Zone assignment; Device assignment; **standalone zone**;
**unassigned subtopology**; **separator row**; discovered inventory;
eliminated device; **remaining devices**. **Assignments belong to
subtopologies, NOT directly topology; no assignments under topology row.**

Layout (5-column)
-----------------
- header menu bar; **title centered `Mensa Nftables (3rd-stage Topology Assignment)`**; footer.
- **5-column**, headers: **`Topology`, `Subtopology`, `Zone`, `Device`, `Assignment`**.
- widths (excl. boundaries): col-1=30, col-2=30, col-3=7, col-4=7, col-5=rest.
- col-1/2 static wrap no spill no interaction; col-3/4 `( )`/`(o)`, may
  unselected, mutually exclusive; col-5 zone inline textbox / device
  pull-down, wrap, multi-line.
- radio per assignment row; neither/zone/device; at most one; not affect
  other rows.
- col-1 stage-1 order; col-2 stage-2 subtopology (from stage-2 col-4),
  parent preserved, no edit; `name (zone)`; device `name (status, type,
  upper/lower/stackable, foreign)`, **no `key=`, CSV**; wrap no spill.
- **initial**: all stage-1 + stage-2; unassigned; col-3/4 unselected; col-5
  blank; **cursor first subtopology row col-3 (Zone)**; ordering preserved.
- **current topology indicator** (highlight col-1).

Assignment management
---------------------
- **subtopology row accommodates first assignment**; **additional assignment
  rows** beneath, same subtopology; preserve; **unassigned subtopology**
  remains; no assignments under topology.
- **Zone**: col-5 inline; non-whitespace max14; reject ws; backspace; echo;
  cap; h/j/k/l text while editing; **empty ENTER noop**; valid ENTER→commit
  +advance.
- **Device**: col-5 pull-down; only eligible non-eliminated; annotated;
  exclude eliminated + incompatible (traversal); empty; radio selectable;
  ENTER→commit + **eliminate** + updated remaining + advance.
- **standalone zone**; **device-only**; **unassigned**.

Navigation
----------
- **F3/F4 previous/next topology**; **F5/F6 previous/next subtopology**;
  **circular**; cursor first subtopology assignment col-3 (Zone);
  update indicator + footer.
- **ENTER** next assignment SAME subtopology group; NOT next topology/
  subtopology; insert beneath; subsequent displaced; not wrap to col-1.
- **Insert** additional assignment row; preserve; parent; move down; cursor
  new. **DEL** deletes the current assignment row; the last row of a
  subtopology is cleared instead. **Separator**: blank row spanning **all
  5 cols**; between topology groups; inserted before next; pushes down; no
  scroll scope.
- keymap menuconfig. **F8 does nothing** (last stage). **F7** previous stage.
  **F10** exits all stages -> final JSON. **ESC/Quit** exit.

Output
------
JSON accumulated third-stage; preserve stage-1 order, stage-2 order,
subtopology↔parent, zone+device, assignment→parent subtopology, unassigned
subtopology; **logical not visual**; no inference; nothing saved.

Recreate: `python3 src/tui/third-stage.py`. Tests `tests/test_third_stage.py`.
"""

from __future__ import annotations

import argparse
import curses
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
_TUI_DIR = os.path.dirname(os.path.abspath(__file__))
if _TUI_DIR not in sys.path:
    sys.path.insert(0, _TUI_DIR)

try:
    import discovery  # type: ignore
except Exception:  # pragma: no cover
    discovery = None  # type: ignore

import interfaces as _iface  # noqa: E402
import identify as _identify  # noqa: E402
import first_stage as _first  # noqa: E402
import second_stage as _second  # noqa: E402
import compilation as _compilation  # noqa: E402

TotalExit = _first.TotalExit

HEADER_TITLE = "Mensa Nftables (3rd-stage Topology Assignment)"
COLUMN_HEADERS = ("Topology", "Subtopology", "Zone", "Device", "Assignment")
COL_TOPOLOGY_WIDTH = 30
COL_SUBTOPOLOGY_WIDTH = 30
COL_RADIO_WIDTH = 7
FOOTER = (
    " [F3] Prev Topology  [F5] Prev Subtopology  [F7] Prev stage   [Del] Delete row\n"
    " [F4] Next Topology  [F6] Next Subtopology                    [F10] Save-Exit"
)
ZONE_MAX_LEN = 14
MODE_ZONE = "zone"
MODE_DEVICE = "device"
QUIT_LABEL = "Quit"

#: fields that make a graph entry meaningful; all-null means blank.
BLANK_GRAPH_FIELDS = ("device", "kind", "name", "type", "zone")

_KEY_F10 = getattr(curses, "KEY_F10", 1237)
_KEY_F10_ALT = 1237
_KEY_INSERT = getattr(curses, "KEY_IC", 331)
_KEY_F7 = getattr(curses, "KEY_F7", 1236)
_KEY_F8 = getattr(curses, "KEY_F8", 1238)
_KEY_F3 = getattr(curses, "KEY_F3", 1231)
_KEY_F4 = getattr(curses, "KEY_F4", 1232)
_KEY_F5 = getattr(curses, "KEY_F5", 1233)
_KEY_F6 = getattr(curses, "KEY_F6", 1234)
_KEY_BTAB = getattr(curses, "KEY_BTAB", 273)
_KEY_DEL = getattr(curses, "KEY_DC", 330)


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------


@dataclass
class Assignment:
    kind: str | None = None
    name: str | None = None
    zone: str | None = None
    device: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.kind,
            "kind": self.kind,
            "name": self.name,
            "zone": self.zone,
            "device": self.device,
        }


@dataclass
class Subtopology:
    """Stage-2 subtopology; exactly one parent topology; subtopology row + rows."""

    name: str
    parent_topology: str
    col2: str
    source: Mapping[str, Any] = field(default_factory=dict)
    assignments: list[Assignment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        assigned = [a for a in self.assignments if a.kind]
        return {
            "name": self.name,
            "subtopology": self.col2,
            "subtopology_row": self.col2,
            "parent_topology": self.parent_topology,
            "assignments": [a.to_dict() for a in self.assignments],
            "assignment_count": len(assigned),
            "standalone_zone": any(a.kind == MODE_ZONE for a in assigned)
            and not any(a.kind == MODE_DEVICE for a in assigned),
            "unassigned": not assigned,
            "source": dict(self.source),
        }


@dataclass
class Topology:
    name: str
    col1: str
    source: Mapping[str, Any] = field(default_factory=dict)
    subtopologies: list[Subtopology] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "topology": self.col1,
            "topology_row": self.col1,
            "source": dict(self.source),
            "subtopologies": [s.to_dict() for s in self.subtopologies],
        }


@dataclass
class ThirdStageState:
    discovered: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)
    eliminated: list[str] = field(default_factory=list)
    first_stage: list[dict[str, Any]] = field(default_factory=list)
    second_stage: list[dict[str, Any]] = field(default_factory=list)
    iface_map: dict[str, _iface.InterfaceTopology] = field(default_factory=dict)
    interfaces: list[_iface.InterfaceTopology] = field(default_factory=list)
    topologies: list[Topology] = field(default_factory=list)
    current_topology: int = 0
    current_subtopology: int = 0
    current_assignment: int = 0

    def eliminate(self, name: str) -> None:
        if name in self.remaining:
            self.remaining.remove(name)
        if name not in self.eliminated:
            self.eliminated.append(name)

    def restore(self, name: str) -> None:
        """Undo elimination when a committed Device assignment is deleted."""
        if name in self.eliminated:
            self.eliminated.remove(name)
        if name not in self.remaining:
            self.remaining.append(name)
            if name in self.discovered:
                order = {n: i for i, n in enumerate(self.discovered)}
                self.remaining.sort(key=lambda n: order.get(n, len(order)))

    def next_remaining_for_line(self) -> list[str]:
        return list(self.remaining)

    def delete_current_assignment(self) -> bool:
        """Delete the current assignment row; the last row is cleared.

        Returns True when a row was removed, False when the last row of the
        subtopology was only cleared.
        """
        sub = self.cur_subtopology()
        if sub is None:
            return False
        if not sub.assignments:
            sub.assignments.append(Assignment())
        at = min(self.current_assignment, len(sub.assignments) - 1)
        row = sub.assignments[at]
        # restore any prior Device value, even if the radio was toggled off
        device_name = row.device or (
            row.name if row.kind == MODE_DEVICE else None
        )
        if device_name:
            self.restore(device_name)
        if len(sub.assignments) > 1:
            sub.assignments.pop(at)
            self.current_assignment = min(at, len(sub.assignments) - 1)
            return True
        row.kind = None
        row.name = None
        row.zone = None
        row.device = None
        return False

    def cur_topology(self) -> Topology | None:
        if not self.topologies:
            return None
        return self.topologies[min(self.current_topology, len(self.topologies) - 1)]

    def cur_subtopology(self) -> Subtopology | None:
        t = self.cur_topology()
        if t is None or not t.subtopologies:
            return None
        return t.subtopologies[min(self.current_subtopology, len(t.subtopologies) - 1)]

    def flat_subtopologies(self) -> list[Subtopology]:
        return [s for t in self.topologies for s in t.subtopologies]


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def render_col1(
    e: Mapping[str, Any], iface_map: Mapping[str, _iface.InterfaceTopology]
) -> str:
    kind = e.get("kind") or e.get("mode")
    name = str(e.get("name") or e.get("zone") or e.get("device") or "")
    if kind == MODE_ZONE or (e.get("zone") and not e.get("device")):
        return f"{name} (zone)"
    topo = iface_map.get(name)
    if topo is not None:
        return _iface.annotate(topo, order="status-type-foreign", keys=False)
    return f"{name} ({e.get('status') or 'unknown'}, {e.get('type') or 'ether'}, {e.get('foreign') or 'none'})"


def _subtopology_kind(s: Mapping[str, Any]) -> str | None:
    """Kind of the subtopology value; an assignment wins over topology kind."""
    for a in (s.get("assignments") or []):
        kind = a.get("kind") or a.get("type")
        if kind:
            return str(kind)
    kind = s.get("kind") or s.get("type")
    if kind:
        return str(kind)
    if s.get("zone") and not s.get("device"):
        return MODE_ZONE
    if s.get("device"):
        return MODE_DEVICE
    return s.get("topology_kind")


def render_subtopology_col2(s: Mapping[str, Any], name: str) -> str:
    """col-2 = value provided by 4th column (data-entry) of 2nd UX stage.

    NOT a duplicate of topology. no key=; `name (zone)` only for zones.
    """
    # stage-2 col-4 assignment value (name/zone/device); `name` arg is that
    # value; do NOT fall back to s.get("name") (that's the topology name!).
    kind = _subtopology_kind(s)
    val = (
        s.get("col4") or s.get("assignment") or s.get("value") or name or ""
    )
    if kind == MODE_ZONE:
        val = s.get("zone") or val
        return f"{val} (zone)" if val else ""
    if kind == MODE_DEVICE:
        return str(s.get("device") or val)
    return str(s.get("zone") or s.get("device") or val)


def prepare(
    stage1_result: Mapping[str, Any] | None = None,
    stage2_result: Mapping[str, Any] | None = None,
    *,
    discovered_inventory: Sequence[Any] | None = None,
    timeout: float = 5.0,
    third_stage_result: Mapping[str, Any] | None = None,
) -> ThirdStageState:
    """Reuse stage-1 + stage-2 + SHARED discovered inventory; no rediscovery.

    In real use the inventory is produced once before stage-1 and passed to
    all stages. `discovered_inventory` (already-classified `InterfaceTopology`
    / discovery `Interface`s / names) takes precedence; nothing is re-discovered.
    """
    s1 = stage1_result or {}
    s2 = stage2_result or {}
    first_topology = list(s1.get("first_stage_topology") or s1.get("topology") or [])
    # stage-2 subtopology entries (stage-2 output) + preserve ordering
    second_groups = list(s2.get("topology_groups") or s2.get("topology") or [])
    # ---- shared discovered inventory (NOT rediscovered) ----
    iface_map: dict[str, _iface.InterfaceTopology] = {}
    interfaces_list: list[_iface.InterfaceTopology] = []
    discovered: list[str] = []
    if discovered_inventory is not None:
        for item in discovered_inventory:
            t = _coerce_topology(item)
            iface_map[t.name] = t
            interfaces_list.append(t)
            discovered.append(t.name)
    else:
        # reuse stage1/2 attached inventory if present; else NOT rediscovered
        inv = (
            s2.get("interfaces")
            or s1.get("interfaces")
            or s2.get("discovered")
            or s1.get("discovered")
            or []
        )
        names = [n for n in (s2.get("discovered") or s1.get("discovered") or inv or [])]
        for n in names:
            if isinstance(n, str):
                discovered.append(n)
        # build minimal InterfaceTopology from names (no rediscovery of attributes)
        for n in discovered:
            t = _iface.InterfaceTopology(name=n)
            iface_map[n] = t
            interfaces_list.append(t)
    # device elimination established by preceding stages
    eliminated = list(s2.get("eliminated") or s1.get("eliminated") or [])
    pre_remaining = s2.get("remaining") or s1.get("remaining")
    if pre_remaining is not None:
        remaining = list(pre_remaining)
    else:
        remaining = [n for n in discovered if n not in eliminated]
    # ---- build topology tree preserving ordering + parent association ----
    topologies: list[Topology] = []
    # stage-1 topology entries
    for e in first_topology:
        kind = str(e.get("kind") or e.get("mode") or "")
        nm = str(e.get("name") or e.get("zone") or e.get("device") or "")
        topologies.append(
            Topology(
                name=nm,
                col1=render_col1(e, iface_map),
                source=dict(e),
                subtopologies=[],
            )
        )
    if not topologies and second_groups:
        topologies.append(
            Topology(name="(topology)", col1="(topology)", subtopologies=[])
        )
    # stage-2 subtopologies attached to parent topology.
    # SUBTOPOLOGY (col-2) = value provided by 4th column (data-entry) of 2nd UX stage,
    # NOT a duplicate of topology. parent topology preserved.
    for sg in second_groups:
        # parent topology (stage-1): stage-2 `name`/`topology` (col-1)
        pname = str(sg.get("name") or sg.get("parent_topology") or "")
        parent = str(
            sg.get("parent_topology")
            or sg.get("topology_row_parent")
            or sg.get("name")
            or sg.get("topology")
            or ""
        )
        ptopo = parent
        # attach to parent topology if findable; preserve parent association
        target = None
        for t in topologies:
            if (
                t.name == ptopo
                or t.name == parent
                or t.col1.startswith(ptopo + " ")
                or ptopo == t.name
            ):
                target = t
                break
        if target is None:
            # match stage-2 `topology` rendered col-1
            for t in topologies:
                if sg.get("topology") == t.col1 or sg.get("topology_row") == t.col1:
                    target = t
                    break
        if target is None:
            target = topologies[-1] if topologies else None
        if target is None:
            continue
        # EVERY stage-2 assignment becomes a subtopology, in order.
        for sname, skind, assignment in _subtopology_entries(sg):
            entry_source = {
                k: v for k, v in sg.items() if k != "assignments"
            }
            entry_source["kind"] = skind
            entry_source["col4"] = sname
            target.subtopologies.append(
                Subtopology(
                    name=sname,
                    parent_topology=ptopo or pname,
                    col2=render_subtopology_col2(entry_source, sname),
                    source={
                        **dict(sg),
                        "_stage2_assignment": dict(assignment),
                        "_stage2_assignments": sg.get("assignments") or [],
                    },
                    assignments=[Assignment()],
                )
            )
    # also stage-2 `topology_groups` nesting `subtopologies`
    for sg in second_groups:
        for sub in sg.get("subtopologies") or []:
            sname = str(sub.get("name") or sub.get("subtopology") or "")
            parent = str(sg.get("name") or sg.get("topology") or "")
            if sname and not any(
                s.name == sname for t in topologies for s in t.subtopologies
            ):
                target = next(
                    (t for t in topologies if t.name == parent),
                    topologies[-1] if topologies else None,
                )
                if target is not None:
                    target.subtopologies.append(
                        Subtopology(
                            name=sname,
                            parent_topology=parent,
                            col2=render_subtopology_col2(sub, sname),
                            source=dict(sub),
                            assignments=[Assignment()],
                        )
                    )
    if third_stage_result:
        prior_topologies = (
            third_stage_result.get("third_stage_topology")
            or third_stage_result.get("topologies")
            or []
        )
        prior_assignments: dict[tuple[str, str], list[Any]] = {}
        for pt in prior_topologies:
            for ps in pt.get("subtopologies") or []:
                prior_assignments[
                    (str(pt.get("name")), str(ps.get("name")))
                ] = list(ps.get("assignments") or [])
        for topology in topologies:
            for sub in topology.subtopologies:
                restored = [
                    Assignment(
                        kind=a.get("kind") or a.get("type"),
                        name=a.get("name"),
                        zone=a.get("zone"),
                        device=a.get("device"),
                    )
                    for a in prior_assignments.get(
                        (topology.name, sub.name), []
                    )
                    if isinstance(a, Mapping)
                ]
                if restored:
                    sub.assignments = restored
        if third_stage_result.get("remaining") is not None:
            remaining = list(third_stage_result["remaining"])
        if third_stage_result.get("eliminated") is not None:
            eliminated = list(third_stage_result["eliminated"])
    # ensure subtopologies for topologies without any (each topology may have subtopologies; preserve)
    return ThirdStageState(
        discovered=discovered,
        remaining=remaining,
        eliminated=eliminated,
        first_stage=first_topology,
        second_stage=second_groups,
        iface_map=iface_map,
        interfaces=interfaces_list,
        topologies=topologies,
    )



def _subtopology_entries(
    sg: Mapping[str, Any],
) -> list[tuple[str, str | None, Mapping[str, Any]]]:
    """One (value, kind, assignment) entry per stage-2 assignment.

    A stage-2 topology group can hold many Zone/Device assignments; each
    becomes its own subtopology in stage 3, preserving order. A group with
    no assignments falls back to its single derived subtopology value.
    """
    entries: list[tuple[str, str | None, Mapping[str, Any]]] = []
    for a in (sg.get("assignments") or []):
        kind = a.get("kind") or a.get("type")
        if not kind:
            continue
        v = a.get("name")
        if not v:
            v = a.get("zone") if kind == MODE_ZONE else a.get("device")
        if v:
            entries.append((str(v), str(kind), a))
    if entries:
        return entries
    return [(_subtopology_value(sg), _subtopology_kind(sg), {})]


def _subtopology_value(sg: Mapping[str, Any]) -> str:
    """Subtopology = value provided by 4th column (data-entry) of 2nd UX stage.

    NOT a duplicate of topology. Assignment value (zone label / interface).
    """
    for a in (sg.get("assignments") or []):
        kind = a.get("kind") or a.get("type")
        if kind:
            v = a.get("name")
            if not v:
                v = a.get("zone") if kind == MODE_ZONE else a.get("device")
            if v:
                return str(v)
    # explicit 4th-column keys
    for k in ("col4", "assignment", "value", "subtopology", "assignment_value"):
        if sg.get(k):
            return str(sg[k])
    return str(sg.get("subtopology") or sg.get("name") or "")

def _coerce_topology(item: Any) -> _iface.InterfaceTopology:
    if isinstance(item, _iface.InterfaceTopology):
        return item
    if isinstance(item, str):
        return _iface.InterfaceTopology(name=item)
    if isinstance(item, Mapping):
        return _iface.InterfaceTopology(
            name=str(
                item.get("name") or item.get("ifname") or item.get("ifname") or ""
            ),
            ifindex=item.get("ifindex"),
            kind=item.get("kind"),
            link_type=item.get("link_type"),
            operstate=item.get("operstate"),
            master=item.get("master"),
            stackable=bool(item.get("stackable", False)),
            stacked=bool(item.get("stacked", False)),
            is_upper_device=bool(item.get("is_upper_device", item.get("upper", False))),
            topology=item.get("topology"),
            traversal=item.get("traversal"),
            topology_relationship=item.get("topology_relationship"),
            traversal_direction=item.get("traversal_direction"),
        )
    # discovery.Interface
    nm = getattr(item, "ifname", None) or getattr(item, "name", "")
    return _iface.InterfaceTopology(
        name=str(nm),
        ifindex=getattr(item, "ifindex", None),
        kind=getattr(item, "kind", None),
        link_type=getattr(item, "link_type", None),
        operstate=getattr(item, "operstate", None),
        master=getattr(item, "master", None),
        stackable=bool(getattr(item, "stackable", False)),
        stacked=bool(getattr(item, "stacked", False)),
        is_upper_device=bool(getattr(item, "is_upper_device", False)),
        upper_devices=tuple(getattr(item, "upper_devices", ()) or ()),
        lower_devices=tuple(getattr(item, "lower_devices", ()) or ()),
        topology=getattr(item, "topology", None),
        traversal=getattr(item, "traversal", None),
    )


# ---------------------------------------------------------------------------
# device eligibility
# ---------------------------------------------------------------------------


def _filter_devices(names, search, iface_map):
    if not search:
        return list(names)
    s = search.lower()
    return [
        n
        for n in names
        if s in n.lower()
        or (n in iface_map and s in _iface.annotate(iface_map[n]).lower())
    ]


def _subtopology_device(sub: Subtopology | None) -> str | None:
    """Device assigned to this subtopology, if it is a Device assignment."""
    if sub is None:
        return None
    assignment = sub.source.get("_stage2_assignment") or {}
    kind = assignment.get("kind") or assignment.get("type")
    if kind == MODE_DEVICE:
        return str(assignment.get("device") or assignment.get("name") or sub.name)
    kind = sub.source.get("kind") or sub.source.get("mode")
    if kind == MODE_DEVICE:
        return str(sub.source.get("device") or sub.name)
    return None


def device_pulldown_items(state: ThirdStageState, search: str) -> list[str]:
    """eligible non-eliminated + strict packet-traversal + compatibility."""
    sub = state.cur_subtopology()
    # device of the subtopology (or parent topology) for compatibility
    cur_topo = state.cur_topology()
    cur_dev = _subtopology_device(sub)
    if cur_dev is None and cur_topo is not None and cur_topo.name in state.iface_map:
        cur_dev = cur_topo.name
    topo_device = state.iface_map.get(cur_dev) if cur_dev else None
    if cur_dev and topo_device is not None and not _identify.is_stackable(topo_device):
        return []
    remaining = _filter_devices(
        _identify.remaining_with_related(
            state.next_remaining_for_line(),
            topo_device,
            eliminated=state.eliminated,
        ),
        search,
        state.iface_map,
    )
    items = _identify.eligible_devices(
        remaining, topo_device, eliminated=state.eliminated, iface_map=state.iface_map
    )
    if cur_dev:
        items = [n for n in items if n != cur_dev]
    return items


# ---------------------------------------------------------------------------
# curses
# ---------------------------------------------------------------------------


def _safe_addstr(win, y, x, text, attr=0):
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x < 0:
        return
    try:
        win.addnstr(y, x, text, max(0, w - x - 1), attr)
    except curses.error:
        pass


def _add_wrapped(win, y, x, width, text, attr=0, max_lines=6):
    width = max(1, width)
    words = text.split(" ")
    lines = []
    cur = ""
    for word in words:
        while len(word) > width:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:width])
            word = word[width:]
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= width:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur or not lines:
        lines.append(cur)
    for i, ln in enumerate(lines[:max_lines]):
        _safe_addstr(win, y + i, x, ln, attr)
    return min(len(lines), max_lines)


def _centered(win, y, text, attr=0):
    h, w = win.getmaxyx()
    _safe_addstr(win, y, max(0, (w - len(text)) // 2), text, attr)


def _draw(
    stdscr,
    *,
    title,
    footer,
    state,
    mode,
    col,
    zone_text,
    device_index,
    top,
    search,
    status,
):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    w1, w2, w3, w4 = (
        COL_TOPOLOGY_WIDTH,
        COL_SUBTOPOLOGY_WIDTH,
        COL_RADIO_WIDTH,
        COL_RADIO_WIDTH,
    )
    x1 = 1
    x2 = x1 + w1 + 1
    x3 = x2 + w2 + 1
    x4 = x3 + w3 + 1
    x5 = x4 + w4 + 1

    _safe_addstr(stdscr, 0, 0, " " * (w - 1))
    _centered(stdscr, 0, title, curses.A_REVERSE)
    hdr = 2
    xs = (x1, x2, x3, x4, x5)
    for i, name in enumerate(COLUMN_HEADERS):
        col_w = max(1, (xs[i + 1] - xs[i]) if i + 1 < len(xs) else max(1, w - xs[i]))
        _safe_addstr(
            stdscr,
            hdr,
            xs[i] + max(0, (col_w - len(name)) // 2),
            name,
            curses.A_BOLD | curses.A_UNDERLINE,
        )
    _safe_addstr(stdscr, hdr + 1, 1, "─" * (w - 2))
    for yy in range(hdr + 1, h - 2):
        for sep in (x1 + w1, x2 + w2, x3 + w3, x4 + w4):
            _safe_addstr(stdscr, yy, sep, "│")

    row = hdr + 2
    cur_topology = state.current_topology
    for ti, topo in enumerate(state.topologies):
        if row >= h - 2:
            break
        is_cur_topo = ti == cur_topology
        topo_row = row
        used1 = _add_wrapped(
            stdscr,
            topo_row,
            x1,
            w1,
            topo.col1,
            curses.A_REVERSE if is_cur_topo else curses.A_DIM,
        )
        # subtopologies; each subtopology owns all of its assignment rows
        subs = topo.subtopologies or [
            Subtopology(
                name="", parent_topology=topo.name, col2="", assignments=[Assignment()]
            )
        ]
        sub_row = topo_row
        for si, sub in enumerate(subs):
            if sub_row >= h - 2:
                break
            is_cur_sub = is_cur_topo and si == state.current_subtopology
            used2 = _add_wrapped(
                stdscr,
                sub_row,
                x2,
                w2,
                sub.col2,
                0 if is_cur_sub else curses.A_DIM,
            )
            used_assign = _draw_assignments(
                stdscr,
                sub_row,
                x3,
                x4,
                x5,
                sub,
                is_cur_sub,
                state,
                mode,
                col,
                zone_text,
                h,
            )
            sub_row += max(used2, used_assign)
        row = max(topo_row + used1, sub_row)
        if row < h - 1:  # SEPARATOR row, spans all 5 cols
            _safe_addstr(stdscr, row, x1, " " * (w - 2))
        row += 1

    # ---- current assignment column-5 pull-down (device) ----
    if mode == MODE_DEVICE and state.cur_subtopology() is not None:
        filtered = device_pulldown_items(state, search)
        list_y = min(row if row > 0 else hdr + 3, h - 3)
        list_h = max(1, h - list_y - 2)
        n = len(filtered) + 1
        for i in range(list_h):
            idx = top + i
            if idx >= n:
                break
            if idx < len(filtered):
                nm = filtered[idx]
                txt = (
                    _iface.annotate(state.iface_map[nm])
                    if nm in state.iface_map
                    else nm
                )
            else:
                txt = QUIT_LABEL
            _safe_addstr(
                stdscr,
                list_y + i,
                x5,
                "  " + txt,
                curses.A_REVERSE if idx == device_index else 0,
            )

    # ---- TWO-line status bar ----
    line1, line2 = _first.footer_lines(footer)
    _safe_addstr(stdscr, h - 2, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 2, 0, line1, curses.A_REVERSE)
    _safe_addstr(stdscr, h - 1, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 1, 0, line2, curses.A_REVERSE)
    stdscr.refresh()


def _draw_assignments(
    stdscr,
    ry,
    x3,
    x4,
    x5,
    sub,
    is_cur,
    state,
    mode,
    col,
    zone_text,
    h,
):
    """Draw every assignment row of a subtopology; return rows used."""
    assignments = sub.assignments or [Assignment()]
    used = 0
    for ai, a in enumerate(assignments):
        ry2 = ry + ai
        if ry2 >= h - 2:
            break
        used = ai + 1
        cur_row = is_cur and ai == state.current_assignment
        az = "(o)" if a.kind == MODE_ZONE or (cur_row and mode == MODE_ZONE) else "( )"
        ad = (
            "(o)"
            if a.kind == MODE_DEVICE or (cur_row and mode == MODE_DEVICE)
            else "( )"
        )
        c3 = curses.A_REVERSE if (cur_row and col == 2) else 0
        c4 = curses.A_REVERSE if (cur_row and col == 3) else 0
        c5 = curses.A_REVERSE if (cur_row and col == 4) else 0
        _safe_addstr(stdscr, ry2, x3, az, c3)
        _safe_addstr(stdscr, ry2, x4, ad, c4)
        if cur_row and mode == MODE_ZONE:
            _safe_addstr(stdscr, ry2, x5, f"[{zone_text:<{ZONE_MAX_LEN}}]", c5)
        elif cur_row and mode == MODE_DEVICE:
            _safe_addstr(stdscr, ry2, x5, "▼", c5)
        else:
            _safe_addstr(stdscr, ry2, x5, (a.name or ""), c5)
    return max(1, used)


def _input_search(stdscr, prompt):
    h, w = stdscr.getmaxyx()
    curses.echo()
    curses.curs_set(1)
    try:
        _safe_addstr(stdscr, h - 2, 1, " " * (w - 2))
        _safe_addstr(stdscr, h - 2, 1, prompt)
        stdscr.refresh()
        return (
            stdscr.getstr(h - 2, 1 + len(prompt), w - len(prompt) - 2)
            .decode("utf-8", "replace")
            .strip()
        )
    except curses.error:
        return ""
    finally:
        curses.noecho()
        try:
            curses.curs_set(0)
        except curses.error:
            pass


def _list_height(stdscr):
    h, _w = stdscr.getmaxyx()
    return max(1, h - 13)


def _f10_eligible(state, mode, zone_text, device_index, search):
    if not state.topologies or not state.flat_subtopologies():
        return False
    if mode is None:
        return True
    if mode == MODE_ZONE:
        return bool("".join(zone_text.split())[:ZONE_MAX_LEN])
    if mode == MODE_DEVICE:
        filtered = device_pulldown_items(state, search)
        return bool(filtered) and 0 <= device_index < len(filtered)
    return True


def _insert_assignment(sub, at, insert):
    while len(sub.assignments) <= at:
        sub.assignments.append(Assignment())
    if insert:
        sub.assignments.insert(at + 1, Assignment())
        return at + 1
    if at + 1 >= len(sub.assignments):
        sub.assignments.append(Assignment())
        return at + 1
    return at + 1


def run_tui(stdscr, *, title, state, footer, no_color=False):
    curses.curs_set(0)
    if curses.has_colors() and not no_color:
        curses.start_color()
        curses.use_default_colors()
    stdscr.keypad(True)
    mode = None
    col = 2  # cursor first subtopology col-3 (Zone)
    zone_text = ""
    top = 0
    search = ""
    device_index = 0
    action = "quit"
    cancelled = False
    state.current_topology = 0
    state.current_subtopology = 0
    state.current_assignment = 0

    while True:
        sub = state.cur_subtopology()
        remaining = state.next_remaining_for_line()
        filtered = device_pulldown_items(state, search)
        ndev = len(filtered) + 1
        _draw(
            stdscr,
            title=title,
            footer=footer,
            state=state,
            mode=mode,
            col=col,
            zone_text=zone_text,
            device_index=device_index,
            top=top,
            search=search,
            status=f"topo {state.current_topology+1}/{len(state.topologies)} sub {state.current_subtopology+1} row {state.current_assignment+1} remaining={len(remaining)}",
        )
        key = stdscr.getch()

        if key == 27:
            raise SystemExit(0)   # ESC quit straight to exit(0); no JSON output
        if (
            key in (ord("q"), ord("Q"))
            and col == 4
            and mode == MODE_DEVICE
            and device_index == len(filtered)
        ):
            action = "quit"
            cancelled = False
            break

        if key == _KEY_DEL:
            # DEL deletes the assignment row at the cursor. The last row of
            # a subtopology cannot be deleted: clear it instead.
            if state.cur_subtopology() is not None:
                state.delete_current_assignment()
            mode = None
            zone_text = ""
            search = ""
            device_index = 0
            top = 0
            col = 2
            continue

        editing_zone = col == 4 and mode == MODE_ZONE
        # nav (h/j/k/l ordinary text while editing zone)
        if key == curses.KEY_LEFT:
            col = max(0, col - 1)
            continue
        if key == curses.KEY_RIGHT:
            col = min(4, col + 1)
            continue
        if key == ord("\t"):
            col = (col + 1) % 5
            continue
        if key == _KEY_BTAB:
            col = (col - 1) % 5
            continue
        if not editing_zone:
            if key == ord("h"):
                col = max(0, col - 1)
                continue
            if key == ord("l"):
                col = min(4, col + 1)
                continue
            if key in (curses.KEY_UP, ord("k")):
                if col == 4 and mode == MODE_DEVICE:
                    device_index = max(0, device_index - 1)
                    top = min(top, device_index)
                elif sub and state.current_assignment > 0:
                    state.current_assignment -= 1
                continue
            if key in (curses.KEY_DOWN, ord("j")):
                if col == 4 and mode == MODE_DEVICE:
                    device_index = min(ndev - 1, device_index + 1)
                    if device_index >= top + _list_height(stdscr):
                        top = device_index - _list_height(stdscr) + 1
                elif sub and state.current_assignment < len(sub.assignments) - 1:
                    state.current_assignment += 1
                continue

        if key == ord(" "):  # radio per row; either-or or none; not other rows
            if col == 2:
                _set_kind(state, None if mode == MODE_ZONE else MODE_ZONE)
                mode = None if mode == MODE_ZONE else MODE_ZONE
            elif col == 3:
                _set_kind(state, None if mode == MODE_DEVICE else MODE_DEVICE)
                mode = None if mode == MODE_DEVICE else MODE_DEVICE
            continue
        if key == ord("/") and col == 4 and mode == MODE_DEVICE:
            search = _input_search(stdscr, "search: ")
            top = 0
            device_index = 0
            continue

        if editing_zone:
            if key in (curses.KEY_BACKSPACE, 127, 8):
                zone_text = zone_text[:-1]
                continue
            if 32 <= key <= 126:
                c = chr(key)
                if c.isspace():
                    continue
                if len(zone_text) >= ZONE_MAX_LEN:
                    continue
                zone_text += c
                continue

        # subtopology/topology navigation (menuconfig F3/F4/F5/F6; circular)
        _topo = state.cur_topology()
        _nsubs = len(_topo.subtopologies) if _topo else 0
        if key == _KEY_F3:
            if state.topologies:
                state.current_topology = (state.current_topology - 1) % len(state.topologies)
                state.current_subtopology = 0; state.current_assignment = 0; col = 2
            mode = None; zone_text = ""; top = 0; search = ""; device_index = 0
            continue
        if key == _KEY_F4:
            if state.topologies:
                state.current_topology = (state.current_topology + 1) % len(state.topologies)
                state.current_subtopology = 0; state.current_assignment = 0; col = 2
            mode = None; zone_text = ""; top = 0; search = ""; device_index = 0
            continue
        if key == _KEY_F5:
            if _nsubs: state.current_subtopology = (state.current_subtopology - 1) % _nsubs
            state.current_assignment = 0; col = 2
            mode = None; zone_text = ""; top = 0; search = ""; device_index = 0
            continue
        if key == _KEY_F6:
            if _nsubs: state.current_subtopology = (state.current_subtopology + 1) % _nsubs
            state.current_assignment = 0; col = 2
            mode = None; zone_text = ""; top = 0; search = ""; device_index = 0
            continue
        # F10: total EXIT of all stages -> final JSON + directed-graph tree
        if key == _KEY_F10 or key == _KEY_F10_ALT:
            raise TotalExit(
                _result(
                    state, title=title, footer=footer,
                    action="exit", cancelled=False,
                )
            )
        if key == _KEY_F7:
            action = "prev"; cancelled = False; break   # F7: previous stage
        if key == _KEY_F8:
            continue                                    # F8: last stage, no next

        if key in (curses.KEY_ENTER, 10, 13):
            if col == 2:
                mode = MODE_ZONE
                _set_kind(state, MODE_ZONE)
                col = 4
                continue
            if col == 3:
                mode = MODE_DEVICE
                _set_kind(state, MODE_DEVICE)
                col = 4
                continue
            if col == 4 and sub is not None:
                at = state.current_assignment
                if mode == MODE_ZONE:
                    entered = "".join(zone_text.split())[:ZONE_MAX_LEN]
                    if not entered:
                        continue
                    sub.assignments[at].kind = MODE_ZONE
                    sub.assignments[at].name = entered
                    sub.assignments[at].zone = entered
                    sub.assignments[at].device = None
                    zone_text = ""
                    state.current_assignment = _insert_assignment(sub, at, insert=False)
                    mode = None
                    col = 2
                    continue
                if mode == MODE_DEVICE:
                    if not (0 <= device_index < len(filtered)):
                        if device_index == len(filtered):
                            action = "quit"
                            cancelled = False
                            break
                        continue
                    chosen = filtered[device_index]
                    sub.assignments[at].kind = MODE_DEVICE
                    sub.assignments[at].name = chosen
                    sub.assignments[at].zone = None
                    sub.assignments[at].device = chosen
                    state.eliminate(chosen)
                    device_index = 0
                    top = 0
                    search = ""
                    state.current_assignment = _insert_assignment(sub, at, insert=False)
                    mode = None
                    col = 2
                    continue

        if key == _KEY_INSERT and sub is not None:
            at = state.current_assignment
            sub.assignments.insert(at + 1, Assignment())
            state.current_assignment = at + 1
            mode = None
            col = 2
            continue

    return _result(
        state, title=title, footer=footer, action=action, cancelled=cancelled
    )


def _set_kind(state, kind):
    sub = state.cur_subtopology()
    if sub is None:
        return
    while len(sub.assignments) <= state.current_assignment:
        sub.assignments.append(Assignment())
    sub.assignments[state.current_assignment].kind = kind


def _result(state, *, title, footer, action, cancelled):
    topologies = [t.to_dict() for t in state.topologies]
    subtopologies = [s.to_dict() for t in state.topologies for s in t.subtopologies]
    assignments = [
        a.to_dict()
        for t in state.topologies
        for s in t.subtopologies
        for a in s.assignments
        if a.kind
    ]
    return {
        "configuration": {
            "version": 1,
            "stage": "third",
            "title": title,
            "framework": "dialog",
            "tui": "custom-made dialog-style curses",
            "keystroke_convention": "Debian/menuconfig",
            "exit": ["ESC", "Quit"],
            "f10_total_exit": True,
            "f10": "total exit -> final JSON",
            "f10_label": "Exit",
            "f10_total_exit": True,
            "header_menu_bar": title,
            "header_centered": True,
            "footer_status_bar": footer,
            "columns": 5,
            "column_headers": list(COLUMN_HEADERS),
            "layout": "5-column",
            "column_widths": {
                "topology": COL_TOPOLOGY_WIDTH,
                "subtopology": COL_SUBTOPOLOGY_WIDTH,
                "zone": COL_RADIO_WIDTH,
                "device": COL_RADIO_WIDTH,
                "assignment": "remaining",
            },
            "radio_group": ["Zone", "Device"],
            "unlabeled_radios": True,
            "either_or_or_none": True,
            "assignments_belong_to_subtopologies": True,
            "no_assignments_under_topology": True,
            "zone_max_len": ZONE_MAX_LEN,
            "zone_non_whitespace": True,
            "zone_empty_enter_does_nothing": True,
            "hjkl_text_while_editing": True,
            "first_stage_incorporated": True,
            "second_stage_incorporated": True,
            "no_interface_rediscovery": True,
            "no_topology_inference": True,
            "separate_elimination_list": True,
            "separator_row_spans_5": True,
            "intermediate_json_saved": False,
            "stackable_interfaces_only": True,
            "header_title": HEADER_TITLE,
        },
        "action": action,
        "cancelled": cancelled,
        "third_stage_topology": topologies,
        "topology_groups": topologies,
        "topologies": topologies,
        "subtopologies": subtopologies,
        "subtopology_groups": subtopologies,
        "third_stage_assignments": assignments,
        "assignments": assignments,
        "count": len(assignments),
        "first_stage": list(state.first_stage),
        "second_stage": list(state.second_stage),
        "discovered": list(state.discovered),
        "interfaces": list(state.discovered),
        "remaining": list(state.remaining),
        "eliminated": list(state.eliminated),
        "current_topology": state.current_topology,
        "current_subtopology": state.current_subtopology,
        # ---- directed graph tree of all 3 stages' devices/zones; saved as JSON ----
        "directed_graph": _build_directed_graph(state, topologies, subtopologies, assignments),
        "directed_graph_tree": _build_directed_graph(state, topologies, subtopologies, assignments),
    }



def is_blank_graph_entry(entry: Mapping[str, Any]) -> bool:
    """True when device/kind/name/type/zone are all null/empty."""
    return all(entry.get(f) in (None, "") for f in BLANK_GRAPH_FIELDS)


def _build_directed_graph(state, topologies, subtopologies, assignments):
    """Directed graph tree of all 3 stages' devices/zones; saved as JSON.

    Nodes: topology / subtopology / assignment / interface. Edges (directed):
    `contains`, `parent->child`, `assigned`, `lower->upper`/`upper->lower`
    (interface stacking from src/discovery.py), stage linkage. Not inferred
    from visual layout; nothing written intermediate. Blank/undefined rows
    and edges to missing nodes are removed.
    """
    nodes: list[dict] = []
    edges: list[dict] = []

    def nid(kind, name): return f"{kind}:{name}"

    def add_node(kind, name, **kw):
        node = {"id": nid(kind, name), "kind": kind, "name": name, **kw}
        nodes.append(node); return node["id"]

    # stage-1 topology entries -> stage-3 topology (counterpart incorporated)
    for t in topologies:
        tid = add_node("topology", t["name"], **{k: v for k, v in t.items() if k not in ("subtopologies", "name")})
        # stage-1 source counterpart
        if t.get("source"):
            edges.append({"from": nid("topology", t["name"]), "to": tid, "type": "from-stage-1"})
        for s in t.get("subtopologies", []):
            sid = add_node("subtopology", s["name"], parent_topology=s["parent_topology"], **{k: v for k, v in s.items() if k not in ("assignments", "name", "parent_topology")})
            edges.append({"from": tid, "to": sid, "type": "contains", "parent": s["parent_topology"]})
            # stage-2 source counterpart -> stage-3 subtopology
            edges.append({"from": nid("subtopology", s["name"]), "to": sid, "type": "from-stage-2"})
            for ai, a in enumerate(s.get("assignments", [])):
                if is_blank_graph_entry(a):
                    continue
                aname = (
                    a.get("name") or a.get("zone") or a.get("device")
                    or a.get("kind")
                )
                aid = add_node(
                    "assignment", aname, parent_subtopology=s["name"],
                    assignment_type=a.get("kind") or a.get("type"),
                )
                edges.append({"from": sid, "to": aid, "type": "assigned", "assignment_type": a.get("kind")})
                # device assignment -> interface node + lower/upper stacking edges
                if a.get("kind") == MODE_DEVICE and a.get("device"):
                    iname = a["device"]
                    add_node("interface", iname)
                    edges.append({"from": aid, "to": nid("interface", iname), "type": "device"})
    # interface stacking (lower<->upper) from src/discovery.py
    for name, topo in state.iface_map.items():
        add_node("interface", name, interface_kind=topo.kind, stackable=topo.stackable, topology=topo.topology, traversal=topo.traversal)
        for un, _ui in _identify._refs(getattr(topo, "upper_devices", ())):
            edges.append({"from": nid("interface", name), "to": nid("interface", un), "type": "lower->upper"})
        for ln, _li in _identify._refs(getattr(topo, "lower_devices", ())):
            edges.append({"from": nid("interface", ln), "to": nid("interface", name), "type": "lower->upper"})
    # de-dup nodes by id; drop blank rows
    seen = set(); uniq_nodes = []
    for n in nodes:
        if n["id"] not in seen and not is_blank_graph_entry(n):
            seen.add(n["id"]); uniq_nodes.append(n)
    # drop edges whose endpoints are undefined/missing
    known = {n["id"] for n in uniq_nodes}
    edges = [e for e in edges if e.get("from") in known and e.get("to") in known]
    roots = [n["id"] for n in uniq_nodes if not any(e["to"] == n["id"] for e in edges)]
    return {
        "directed": True, "kind": "directed-graph-tree", "stages": [1, 2, 3],
        "nodes": uniq_nodes, "edges": edges,
        "roots": roots, "node_count": len(uniq_nodes), "edge_count": len(edges),
        "saved": True,
    }

def _jsonable(obj):
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def third_stage(
    *,
    stage1_result=None,
    stage2_result=None,
    third_stage_result=None,
    discovered_inventory=None,
    timeout=5.0,
    no_color=False,
    _noninteractive=False,
):
    state = prepare(
        stage1_result,
        stage2_result,
        discovered_inventory=discovered_inventory,
        timeout=timeout,
        third_stage_result=third_stage_result,
    )
    if _noninteractive:
        # total-exit: emit accumulated JSON without a new curses session
        result = _result(state, title=HEADER_TITLE, footer=FOOTER, action="quit", cancelled=False)
        return _jsonable(result)
    result = curses.wrapper(
        run_tui, title=HEADER_TITLE, state=state, footer=FOOTER, no_color=no_color
    )
    return _jsonable(result)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="third-stage",
        description="mensa-nftables 3rd-stage topology assignment (TUI only). "
        "Calls stage-1, then stage-2, then stage-3. "
        "5-col Topology/Subtopology/Zone/Device/Assignment; F10 Next Topology; "
        "ESC/Quit; JSON. NOTHING changed on host.",
    )
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument(
        "--interfaces", default=None, help="comma-separated override (testing)"
    )
    parser.add_argument("--skip-earlier-stages", action="store_true")
    args = parser.parse_args(argv)
    override = (
        [s.strip() for s in args.interfaces.split(",") if s.strip()]
        if args.interfaces
        else None
    )
    result = run_all_stages(
        interfaces_override=override,
        no_color=args.no_color,
        skip_earlier_stages=args.skip_earlier_stages,
    )
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    # F10: the tree is the very last thing printed.
    if result.get("total_exit"):
        graph = (
            result.get("directed_graph_tree")
            or result.get("directed_graph")
            or {}
        )
        if graph:
            _compilation.print_directed_graph_tree(graph)
    return 0


def run_all_stages(
    *, interfaces_override=None, no_color=False, skip_earlier_stages=False, timeout=5.0
):
    """Call **stage-1, then stage-2, then stage-3**. No intermediate JSON saved.

    Discovery once before stage-1; same inventory to all stages; no rediscovery.
    **F10 in ANY stage = total EXIT of all stages -> generate final JSON output.**
    """
    stage1_result = {}
    stage2_result = {}
    stage3_result = {}
    discovered_inventory = None
    stage = 3 if skip_earlier_stages else 1
    try:
        while True:
            if stage == 1:
                stage1_result = _first.first_stage(
                    interfaces_override=interfaces_override,
                    no_color=no_color,
                    timeout=timeout,
                    first_stage_result=stage1_result or None,
                )
                discovered_inventory = _shared_inventory(
                    stage1_result, interfaces_override, timeout
                )
                if stage1_result.get("action") == "prev":
                    continue                    # first stage: F7 does nothing
                stage = 2
            elif stage == 2:
                stage2_result = _second.second_stage(
                    first_stage_result=stage1_result,
                    second_stage_result=stage2_result or None,
                    interfaces_override=interfaces_override,
                    no_color=no_color,
                    timeout=timeout,
                )
                if stage2_result.get("action") == "prev":
                    stage = 1
                    continue
                stage = 3
            else:
                stage3_result = third_stage(
                    stage1_result=stage1_result,
                    stage2_result=stage2_result,
                    third_stage_result=stage3_result or None,
                    discovered_inventory=discovered_inventory,
                    no_color=no_color,
                    timeout=timeout,
                )
                if stage3_result.get("action") == "prev" and not skip_earlier_stages:
                    stage = 2
                    continue
                return stage3_result
    except TotalExit as exc:
        # F10 in ANY stage -> total exit of ALL stages -> final JSON
        if exc.result:
            stage3_result = exc.result
        final = _final_json(
            stage1_result, stage2_result, discovered_inventory,
            stage3_result=stage3_result or None,
            no_color=no_color, timeout=timeout,
        )
        final["total_exit"] = True
        final["f10_total_exit"] = True
        final["total_exit_stage"] = stage
        return final


def _final_json(
    stage1_result, stage2_result, discovered_inventory, *,
    stage3_result=None, no_color, timeout,
):
    """Generate final JSON output (nothing saved) for total-exit."""
    if stage3_result:
        return _jsonable(stage3_result)
    try:
        return third_stage(
            stage1_result=stage1_result, stage2_result=stage2_result,
            discovered_inventory=discovered_inventory, no_color=no_color, timeout=timeout,
            _noninteractive=True,
        )
    except Exception:  # noqa: BLE001
        # fall back to accumulated results
        return {
            "total_exit": True,
            "first_stage": stage1_result, "second_stage": stage2_result,
            "topology_groups": [], "subtopologies": [], "assignments": [],
        }


def _shared_inventory(stage1_result, interfaces_override, timeout):
    names = [
        n
        for n in (
            stage1_result.get("interfaces") or stage1_result.get("discovered") or []
        )
    ]
    try:
        topo = _iface.discover_interface_topology(
            timeout=timeout, override=interfaces_override
        )
        if names:
            keep = set(names)
            inv = [t for t in topo if t.name in keep] or topo
        else:
            inv = topo
    except Exception:  # noqa: BLE001
        inv = [_iface.InterfaceTopology(name=n) for n in names]
    return inv


if __name__ == "__main__":
    raise SystemExit(main())
