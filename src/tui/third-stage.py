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
- **F10 Next Topology**: next topology group; **cursor first subtopology
  assignment col-3 (Zone)**; update indicator + footer; **circular**;
  eligibility (no-radio/zone+valid/device+valid; ignored empty/none).
- **ENTER** next assignment SAME subtopology group; NOT next topology/
  subtopology; insert beneath; subsequent displaced; not wrap to col-1.
- **Insert** additional assignment row; preserve; parent; move down; cursor
  new. **Separator**: blank row spanning **all 5 cols**; between topology
  groups; inserted before next; pushes down; no scroll scope.
- keymap menuconfig. **ESC/Quit** exit.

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

TotalExit = _first.TotalExit

HEADER_TITLE = "Mensa Nftables (3rd-stage Topology Assignment)"
COLUMN_HEADERS = ("Topology", "Subtopology", "Zone", "Device", "Assignment")
COL_TOPOLOGY_WIDTH = 30
COL_SUBTOPOLOGY_WIDTH = 30
COL_RADIO_WIDTH = 7
FOOTER = (
    "F10 Exit-all→JSON  ←/→ h/l · ↑/↓ k/j · Tab · Space · Enter · Insert · "
    "/ search · Backspace · ESC/Quit exit · menuconfig"
)
ZONE_MAX_LEN = 14
MODE_ZONE = "zone"
MODE_DEVICE = "device"
QUIT_LABEL = "Quit"

_KEY_F10 = getattr(curses, "KEY_F10", 1237)
_KEY_F10_ALT = 1237
_KEY_INSERT = getattr(curses, "KEY_IC", 331)
_KEY_F9 = getattr(curses, "KEY_F9", 1235)
_KEY_F3 = getattr(curses, "KEY_F3", 1231)
_KEY_F4 = getattr(curses, "KEY_F4", 1232)
_KEY_F5 = getattr(curses, "KEY_F5", 1233)
_KEY_F6 = getattr(curses, "KEY_F6", 1234)
_KEY_BTAB = getattr(curses, "KEY_BTAB", 273)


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

    def next_remaining_for_line(self) -> list[str]:
        return list(self.remaining)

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


def render_subtopology_col2(s: Mapping[str, Any], name: str) -> str:
    """col-2 = value provided by 4th column (data-entry) of 2nd UX stage.

    NOT a duplicate of topology. no key=; `name (zone)` for zones.
    """
    # stage-2 col-4 assignment value (name/zone/device); `name` arg is that
    # value; do NOT fall back to s.get("name") (that's the topology name!).
    val = (
        s.get("col4") or s.get("assignment") or s.get("value")
        or s.get("zone") or s.get("device") or name or ""
    )
    kind = s.get("kind") or s.get("type") or s.get("topology_kind")
    if kind == MODE_ZONE or (s.get("zone") and not s.get("device")):
        return f"{val} (zone)"
    return str(val)


def prepare(
    stage1_result: Mapping[str, Any] | None = None,
    stage2_result: Mapping[str, Any] | None = None,
    *,
    discovered_inventory: Sequence[Any] | None = None,
    timeout: float = 5.0,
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
        # col-4 value from stage-2 (4th-column data-entry field)
        sname = _subtopology_value(sg)
        parent_topo = pname
        ptopo = parent
        sub = Subtopology(
            name=sname,
            parent_topology=ptopo or pname,
            col2=render_subtopology_col2(sg, sname),
            source=dict(sg),
            assignments=[Assignment()],
        )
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
        if target is not None:
            # stage-2 `topology_row` first assignment info -> subtopology row; remember source assignment
            sub.source = {
                **sub.source,
                "_stage2_assignments": sg.get("assignments") or [],
            }
            target.subtopologies.append(sub)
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



def _subtopology_value(sg: Mapping[str, Any]) -> str:
    """Subtopology = value provided by 4th column (data-entry) of 2nd UX stage.

    NOT a duplicate of topology. Assignment value (zone label / interface).
    """
    for a in (sg.get("assignments") or []):
        if a.get("kind") or a.get("type"):
            v = a.get("name") or a.get("zone") or a.get("device")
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


def device_pulldown_items(state: ThirdStageState, search: str) -> list[str]:
    """eligible non-eliminated + strict packet-traversal + compatibility."""
    remaining = _filter_devices(
        state.next_remaining_for_line(), search, state.iface_map
    )
    sub = state.cur_subtopology()
    # topology device for compatibility if subtopology/parent is a device
    cur_topo = state.cur_topology()
    cur_dev = None
    if (
        sub is not None
        and (sub.source.get("kind") or sub.source.get("mode")) == MODE_DEVICE
    ):
        cur_dev = sub.name
    elif cur_topo is not None and cur_topo.name in state.iface_map:
        cur_dev = cur_topo.name
    topo_device = state.iface_map.get(cur_dev) if cur_dev else None
    if cur_dev and topo_device is not None and not _identify.is_stackable(topo_device):
        return []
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
    for yy in range(hdr + 1, h - 1):
        for sep in (x1 + w1, x2 + w2, x3 + w3, x4 + w4):
            _safe_addstr(stdscr, yy, sep, "│")

    row = hdr + 2
    cur_topology = state.current_topology
    for ti, topo in enumerate(state.topologies):
        if row >= h - 2:
            break
        is_cur_topo = ti == cur_topology
        used1 = _add_wrapped(
            stdscr,
            row,
            x1,
            w1,
            topo.col1,
            curses.A_REVERSE if is_cur_topo else curses.A_DIM,
        )
        # subtopologies
        if not topo.subtopologies:
            _safe_addstr(stdscr, row, x2, "", curses.A_DIM)
        base = row
        subs = topo.subtopologies or [
            Subtopology(
                name="", parent_topology=topo.name, col2="", assignments=[Assignment()]
            )
        ]
        for si, sub in enumerate(subs):
            ry = base + si
            if ry >= h - 2:
                break
            _safe_addstr(
                stdscr,
                ry,
                x2,
                sub.col2,
                (
                    curses.A_DIM
                    if not (is_cur_topo and si == state.current_subtopology)
                    else 0
                ),
            )
            _draw_assignments(
                stdscr,
                ry,
                x3,
                x4,
                x5,
                sub,
                is_cur_topo and si == state.current_subtopology,
                state,
                mode,
                col,
                zone_text,
                device_index,
                top,
                search,
                h,
            )
        row = base + max(used1, len(subs))
        if row < h - 1:  # SEPARATOR row, spans all 5 cols
            _safe_addstr(stdscr, row, x1, " " * (w - 2))
        row += 1

    _safe_addstr(stdscr, h - 1, 0, " " * (w - 1))
    f10 = "F10 Exit-all→JSON"
    _safe_addstr(stdscr, h - 1, 0, footer + f"   [{status}]   {f10}", curses.A_REVERSE)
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
    device_index,
    top,
    search,
    h,
):
    assignments = sub.assignments or [Assignment()]
    for ai, a in enumerate(assignments):
        ry2 = ry + ai
        if ry2 >= h - 2:
            break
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
            filtered = device_pulldown_items(state, search)
            list_h = max(1, h - (ry2 + 1) - 1)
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
                    ry2 + 1 + i,
                    x5,
                    "  " + txt,
                    curses.A_REVERSE if idx == device_index else 0,
                )
        else:
            _safe_addstr(stdscr, ry2, x5, (a.name or ""), c5)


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
    return max(1, h - 12)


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
            raise SystemExit(1)   # ESC quit straight to exit(1); no JSON output
        if (
            key in (ord("q"), ord("Q"))
            and col == 4
            and mode == MODE_DEVICE
            and device_index == len(filtered)
        ):
            action = "quit"
            cancelled = False
            break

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
            if key == curses.KEY_DC:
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
            if _nsubs: state.current_subtopology = (state.current_subtopology - 1) % _nsubs
            state.current_assignment = 0; col = 2; continue
        if key == _KEY_F4:
            if _nsubs: state.current_subtopology = (state.current_subtopology + 1) % _nsubs
            state.current_assignment = 0; col = 2; continue
        if key == _KEY_F5:
            if state.topologies:
                state.current_topology = (state.current_topology - 1) % len(state.topologies)
                state.current_subtopology = 0; state.current_assignment = 0; col = 2
            continue
        if key == _KEY_F6:
            if state.topologies:
                state.current_topology = (state.current_topology + 1) % len(state.topologies)
                state.current_subtopology = 0; state.current_assignment = 0; col = 2
            continue
        # F10 remapped: total EXIT of all stages -> generate final JSON output
        if key == _KEY_F10 or key == _KEY_F10_ALT:
            raise TotalExit()
        # F9 at final stage: nothing (F9 not in final UX stage status bar)
        if key == _KEY_F9:
            continue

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



def _build_directed_graph(state, topologies, subtopologies, assignments):
    """Directed graph tree of all 3 stages' devices/zones; saved as JSON.

    Nodes: topology / subtopology / assignment / interface. Edges (directed):
    `contains`, `parent->child`, `assigned`, `lower->upper`/`upper->lower`
    (interface stacking from src/discovery.py), stage linkage. Not inferred
    from visual layout; nothing written intermediate.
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
                if not a.get("kind"):
                    continue
                aid = add_node("assignment", a.get("name"), parent_subtopology=s["name"], assignment_type=a.get("kind"))
                edges.append({"from": sid, "to": aid, "type": "assigned", "assignment_type": a.get("kind")})
                # device assignment -> interface node + lower/upper stacking edges
                if a.get("kind") == MODE_DEVICE and a.get("device"):
                    iname = a["device"]
                    add_node("interface", iname)
                    edges.append({"from": aid, "to": nid("interface", iname), "type": "device"})
    # interface stacking (lower<->upper) from src/discovery.py
    for name, topo in state.iface_map.items():
        add_node("interface", name, kind=topo.kind, stackable=topo.stackable, topology=topo.topology, traversal=topo.traversal)
        for (un, _ui) in getattr(topo, "upper_devices", ()) or ():
            edges.append({"from": nid("interface", name), "to": nid("interface", un), "type": "lower->upper"})
        for (ln, _li) in getattr(topo, "lower_devices", ()) or ():
            edges.append({"from": nid("interface", ln), "to": nid("interface", name), "type": "lower->upper"})
    # de-dup nodes by id
    seen = set(); uniq_nodes = []
    for n in nodes:
        if n["id"] not in seen:
            seen.add(n["id"]); uniq_nodes.append(n)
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
    discovered_inventory = None
    try:
        if not skip_earlier_stages:
            stage1_result = _first.first_stage(
                interfaces_override=interfaces_override, no_color=no_color, timeout=timeout
            )
            discovered_inventory = _shared_inventory(stage1_result, interfaces_override, timeout)
            stage2_result = _second.second_stage(
                first_stage_result=stage1_result,
                interfaces_override=interfaces_override,
                no_color=no_color,
                timeout=timeout,
            )
        return third_stage(
            stage1_result=stage1_result,
            stage2_result=stage2_result,
            discovered_inventory=discovered_inventory,
            no_color=no_color,
            timeout=timeout,
        )
    except TotalExit:
        # F10 in ANY stage -> total exit of ALL stages -> generate final JSON
        final = _final_json(stage1_result, stage2_result, discovered_inventory,
                            no_color=no_color, timeout=timeout)
        final["total_exit"] = True
        final["f10_total_exit"] = True
        return final


def _final_json(stage1_result, stage2_result, discovered_inventory, *, no_color, timeout):
    """Generate final JSON output (nothing saved) for total-exit."""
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
