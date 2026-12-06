#!/usr/bin/env python3
"""Second-stage data entry — second-layer topology (TUI only; no GUI, no CLI).

Recreated from revised doc/DESIGN-TUI-2nd-stage.md.

Framework: TUI only; `dialog`-style preferred; Debian/Linux menuconfig
keystrokes; **custom `dialog`-style `curses`** component (standard `dialog`
can't do custom 4-col + inline zone + dynamic pull-down + per-row radio
grouping + dynamic topology-group expansion + F10 + insertion/reflow).
Changes nothing on the host. Outputs JSON of second-stage topology.

Terminology
-----------
- **Topology**: top-level entry from 1st-stage discovery/config.
- **Topology group**: one topology row + all associated assignment rows.
- **Topology row**: first row of a group; also serves as its FIRST assignment row.
- **Assignment**: one Zone or Device association within a group.
- **Assignment row**: visual row = one assignment; each row has mutually
  exclusive radios Zone/Device; permitted states neither / zone / device.
- **Assignment type**: Zone | Device.
- **Zone assignment**: user-defined zone label.
- **Device assignment**: selected network interface.
- **Standalone zone**: topology with Zone assignment but no Device assignment.
- **Unassigned topology**: no Zone and no Device assignment.
- **Additional assignment row**: beneath topology row, same topology group.
- **Separator row**: intentionally blank visual row separating topology groups.
- **Remaining interfaces**: discovered interfaces not eliminated by 1st or
  2nd stage selection.

Preparation
-----------
- Everything from 1st-stage incorporated; **no intermediate JSON saved**.
- **reuse device-elimination list** from 1st stage; **reuse 1st-stage topology**;
  **preserve topology ordering**; **track current topology group**;
  **maintain remaining-interface list** throughout.
- `src/discovery.py` identifies **upper/lower/stackable**.

Layout
------
- header menu bar; **title centered `Mensa Nftables (2nd-layer Topology)`**; footer.
- **4-column**, headers centered: **`Topology`, `Zone`, `Device`, (blank)**.
- widths (excl. cell boundaries): **col-1 fixed 30**, **col-2 fixed 7**,
  **col-3 fixed 7**, **col-4 remaining screen width**.
- **col-1 static; wraps; stays in col-1; no interaction.**
- **col-2/3 unlabeled dialog radios `( )`/`(o)`; may remain unselected;
  mutually exclusive per row; not change other rows.**
- **col-4 Zone inline editable textbox / Device pull-down; wraps; multi-line.**
- col-1 **`name (zone)`**; device `name (interface status, interface type,
  upper/lower/stackable, possible foreign SW association)`; **no `key=`; CSV**.
- **current topology indicator**: current col-1 highlighted.
- **initial**: all 1st-stage in col-1; no 2nd-stage assignments; unselected
  radios; col-4 blank; cursor first topology row col-2 (Zone); ordering preserved.

Assignment management
---------------------
- topology row accommodates first assignment; additional assignment rows
  inserted beneath; same topology group; preserve association + ordering.
- **Zone**: col-4 inline; non-whitespace; max 14; reject whitespace; Backspace;
  echo; cap; **h/j/k/l ordinary text while editing**; **empty ENTER noop**;
  valid ENTER → commit + advance next assignment row.
- **Device**: col-4 pull-down; only eligible non-eliminated; not-stackable
  excluded; empty ok; radio selectable; **ENTER → commit + eliminate +
  updated remaining + advance next assignment row.**
- **standalone zone valid** (no Device needed); **device-only valid** (no
  auto-created Zone); unassigned valid.

Topology navigation
-------------------
- **F3/F4 = previous/next topology** (circular): move topology group;
  cursor col-2; show assignment area; update indicator + footer.
- **F5/F6** reserved for subtopology (third stage); no-op here.
- **F7** previous stage; **F8** next stage. **F10** exits all stages -> JSON.
- **ENTER** commit + advance next assignment row SAME group; NOT next topology;
  insert beneath; subsequent displaced; not wrap to col-1.
- **Insert**: insert additional assignment row; preserve; parent topology;
  subsequent down; cursor in new row.
- **Separator**: one blank row spanning all 4 cols between groups; no data;
  **next top-level topology: line below pushed down** as blank separator.

Keymap (menuconfig): ←/→ h/l · ↑/↓ k/j · Tab skip field · Shift-Tab back ·
Space · ENTER · Backspace · / search · **F3/F4 topology** · **F7 prev stage** ·
**F8 next stage** · **F10 exit-all→JSON** · **Insert** · **DEL delete row** · **ESC** · **Quit**.

Exit
----
- **ESC** quits immediately (exit 0, no JSON) or **Quit**; **F7** previous
  stage; **F8** next stage; **F10** exits all stages -> final JSON;
  emits accumulated JSON.

Output (no visual positions; no intermediate file)
--------------------------------------------------
JSON `topology_groups` + `assignments`, preserving original topology entries,
ordering, group membership, assignment ordering, type, zone labels, selected
interface names; unassigned topology represented; standalone zone w/o device.

Recreate: `python3 src/tui/second_stage.py`. Tests `tests/test_second_stage.py`.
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

import first_stage as _first  # noqa: E402
import interfaces as _iface  # noqa: E402
import identify as _identify  # noqa: E402

TotalExit = _first.TotalExit

HEADER_TITLE = "Mensa Nftables (2nd-layer Topology)"  # revised title
COLUMN_HEADERS = ("Topology", "Zone", "Device", "")
COL_TOPOLOGY_WIDTH = 30
COL_RADIO_WIDTH = 7
FOOTER = (
    " [F3] Prev Topology                         [F7] Prev stage   [Del] Delete row\n"
    " [F4] Next Topology                         [F8] Next stage   [F10] Save-Exit"
)
ZONE_MAX_LEN = 14
MODE_ZONE = "zone"
MODE_DEVICE = "device"
TAG_QUIT = "__quit__"
QUIT_LABEL = "Quit"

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
    """One assignment row: Zone | Device | none."""

    kind: str | None = None  # MODE_ZONE | MODE_DEVICE | None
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
class TopologyGroup:
    """One topology group: topology row + additional assignment rows."""

    topology_kind: str  # 1st-stage kind (zone|device|...)
    name: str
    col1: str  # rendered col-1 topology text
    source: Mapping[str, Any] = field(default_factory=dict)
    assignments: list[Assignment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "topology_kind": self.topology_kind,
            "name": self.name,
            "topology": self.col1,
            "topology_row": self.col1,
            "assignments": [a.to_dict() for a in self.assignments],
            "assignment_count": len([a for a in self.assignments if a.kind]),
            "standalone_zone": any(a.kind == MODE_ZONE for a in self.assignments)
            and not any(a.kind == MODE_DEVICE for a in self.assignments),
            "unassigned": not any(a.kind for a in self.assignments),
            "source": dict(self.source),
        }


@dataclass
class SecondStageState:
    discovered: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)  # reused + maintained
    eliminated: list[str] = field(default_factory=list)  # reused from 1st stage
    first_stage: list[dict[str, Any]] = field(default_factory=list)
    iface_map: dict[str, _iface.InterfaceTopology] = field(default_factory=dict)
    interfaces: list[_iface.InterfaceTopology] = field(default_factory=list)
    groups: list[TopologyGroup] = field(default_factory=list)
    current_group: int = 0
    current_assignment: int = 0  # index within group.assignments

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
        topology group was only cleared.
        """
        cur = self.cur_group()
        if cur is None:
            return False
        if not cur.assignments:
            cur.assignments.append(Assignment())
        at = min(self.current_assignment, len(cur.assignments) - 1)
        row = cur.assignments[at]
        # restore any prior Device value, even if the radio was toggled off
        device_name = row.device or (
            row.name if row.kind == MODE_DEVICE else None
        )
        if device_name:
            self.restore(device_name)
        if len(cur.assignments) > 1:
            cur.assignments.pop(at)
            self.current_assignment = min(at, len(cur.assignments) - 1)
            return True
        row.kind = None
        row.name = None
        row.zone = None
        row.device = None
        return False

    # topology navigation
    def cur_group(self) -> TopologyGroup | None:
        if not self.groups:
            return None
        return self.groups[min(self.current_group, len(self.groups) - 1)]


# ---------------------------------------------------------------------------
# preparation
# ---------------------------------------------------------------------------


def render_topology_col1(
    entry: Mapping[str, Any], iface_map: Mapping[str, _iface.InterfaceTopology]
) -> str:
    """col-1 static text (no key=; CSV)."""
    kind = entry.get("kind") or entry.get("mode")
    name = str(entry.get("name") or entry.get("zone") or entry.get("device") or "")
    if kind == MODE_ZONE or (entry.get("zone") and not entry.get("device")):
        return f"{name} (zone)"
    topo = iface_map.get(name)
    if topo is not None:
        return _iface.annotate(topo, order="status-type-foreign", keys=False)
    status = entry.get("status") or "unknown"
    typ = entry.get("type") or "ether"
    foreign = entry.get("foreign") or "none"
    return f"{name} ({status}, {typ}, {foreign})"


def prepare(
    first_stage_result: Mapping[str, Any] | None = None,
    *,
    interfaces_override: Sequence[str] | None = None,
    timeout: float = 5.0,
    second_stage_result: Mapping[str, Any] | None = None,
) -> SecondStageState:
    """Incorporate 1st-stage; reuse elimination; preserve topology ordering."""
    fs = first_stage_result or {}
    first_topology = list(fs.get("first_stage_topology") or fs.get("topology") or [])
    topo = _iface.discover_interface_topology(
        timeout=timeout, override=interfaces_override
    )
    iface_map = {t.name: t for t in topo}
    discovered = [t.name for t in topo]
    for e in first_topology:
        nm = e.get("name")
        if nm and (e.get("kind") == MODE_DEVICE) and nm not in discovered:
            discovered.append(nm)
    prior_eliminated = list(fs.get("eliminated") or [])
    prior_remaining = fs.get("remaining")
    if prior_remaining is not None:
        remaining = list(prior_remaining)
        for n in discovered:
            if n not in remaining and n not in prior_eliminated:
                remaining.append(n)
    else:
        remaining = [n for n in discovered if n not in prior_eliminated]
    groups: list[TopologyGroup] = []
    for e in first_topology:
        kind = str(e.get("kind") or e.get("mode") or "")
        nm = str(e.get("name") or e.get("zone") or e.get("device") or "")
        groups.append(
            TopologyGroup(
                topology_kind=kind,
                name=nm,
                col1=render_topology_col1(e, iface_map),
                source=dict(e),
                assignments=[Assignment()],  # topology row = first assignment row
            )
        )
    if second_stage_result:
        prior_groups = (
            second_stage_result.get("topology_groups")
            or second_stage_result.get("topology")
            or []
        )
        for group, prior in zip(groups, prior_groups):
            if str(prior.get("name") or "") != group.name:
                continue
            restored = [
                Assignment(
                    kind=a.get("kind") or a.get("type"),
                    name=a.get("name"),
                    zone=a.get("zone"),
                    device=a.get("device"),
                )
                for a in (prior.get("assignments") or [])
                if isinstance(a, Mapping)
            ]
            if restored:
                group.assignments = restored
        if second_stage_result.get("remaining") is not None:
            remaining = list(second_stage_result["remaining"])
        if second_stage_result.get("eliminated") is not None:
            prior_eliminated = list(second_stage_result["eliminated"])
    return SecondStageState(
        discovered=list(discovered),
        remaining=remaining,
        eliminated=list(prior_eliminated),
        first_stage=first_topology,
        iface_map=iface_map,
        interfaces=topo,
        groups=groups,
        current_group=0,
        current_assignment=0,
    )


# ---------------------------------------------------------------------------
# device eligibility (stackable + non-eliminated)
# ---------------------------------------------------------------------------


def _stackable_name(
    name: str, iface_map: Mapping[str, _iface.InterfaceTopology]
) -> bool:
    topo = iface_map.get(name)
    if topo is not None:
        return bool(topo.stackable)
    return (
        _iface.is_stackable(name, None, None)
        if hasattr(_iface, "is_stackable")
        else True
    )


def _filter_devices(
    names: Sequence[str], search: str, iface_map: Mapping[str, _iface.InterfaceTopology]
) -> list[str]:
    if not search:
        return list(names)
    s = search.lower()
    return [
        n
        for n in names
        if s in n.lower()
        or (n in iface_map and s in _iface.annotate(iface_map[n]).lower())
    ]


def device_pulldown_items(state: SecondStageState, search: str) -> list[str]:
    """eligible non-eliminated + stackable-with-col1-topology-device.

    Pares down available devices when on a *device-based topology*:
    `remaining` ∩ `identify.stackable_with(candidate, topology_device)`
    minus `eliminated`. e.g. `vnet6`/`vnet7`/`vnet8` appear only with
    `virbr0`/`virbr1`/`virbr2`. unstackable topology -> empty; radio still
    toggles. `upper`/`lower`/`stackable` from `src/discovery.py`.
    """
    cur = state.cur_group()
    cur_dev = cur.name if (cur and cur.topology_kind == MODE_DEVICE) else None
    topo_device = state.iface_map.get(cur_dev) if cur_dev else None
    if cur_dev and topo_device is not None and not _identify.is_stackable(topo_device):
        return []  # empty pulldown; radio still toggles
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
# curses rendering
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
    current_group,
):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    cw1 = COL_TOPOLOGY_WIDTH
    cw2 = COL_RADIO_WIDTH
    cw3 = COL_RADIO_WIDTH
    x1 = 1
    x2 = x1 + cw1 + 1
    x3 = x2 + cw2 + 1
    x4 = x3 + cw3 + 1

    _safe_addstr(stdscr, 0, 0, " " * (w - 1))
    _centered(stdscr, 0, title, curses.A_REVERSE)
    hdr = 2
    xs = (x1, x2, x3, x4)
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
        _safe_addstr(stdscr, yy, x1 + cw1, "│")
        _safe_addstr(stdscr, yy, x2 + cw2, "│")
        _safe_addstr(stdscr, yy, x3 + cw3, "│")

    row = hdr + 2
    # ---- topology groups ----
    for gi, group in enumerate(state.groups):
        if row >= h - 2:
            break
        is_current = gi == current_group
        col1_attr = curses.A_REVERSE if is_current else curses.A_DIM
        col1_w = cw1
        used = _add_wrapped(stdscr, row, x1, col1_w, group.col1, col1_attr)
        # assignment rows (topology row accommodates first assignment)
        n_assignments = max(1, len(group.assignments))
        base_row = row
        for ai, a in enumerate(group.assignments):
            ry = base_row + ai
            if ry >= h - 2:
                break
            if ai > 0 and (base_row + used) > ry:
                ry = base_row + used + ai - 1
            az = "(o)" if a.kind == MODE_ZONE else "( )"
            ad = "(o)" if a.kind == MODE_DEVICE else "( )"
            if is_current and ai == state.current_assignment:
                az = "(o)" if (a.kind == MODE_ZONE or mode == MODE_ZONE) else "( )"
                ad = "(o)" if (a.kind == MODE_DEVICE or mode == MODE_DEVICE) else "( )"
                c2 = curses.A_REVERSE if col == 1 else 0
                c3 = curses.A_REVERSE if col == 2 else 0
                c4attr = curses.A_REVERSE if col == 3 else 0
                _safe_addstr(stdscr, ry, x2, az, c2)
                _safe_addstr(stdscr, ry, x3, ad, c3)
                if mode == MODE_ZONE:
                    _safe_addstr(
                        stdscr, ry, x4, f"[{zone_text:<{ZONE_MAX_LEN}}]", c4attr
                    )
                elif mode == MODE_DEVICE:
                    _safe_addstr(stdscr, ry, x4, "▼", c4attr)
                else:
                    _safe_addstr(stdscr, ry, x4, (a.name or ""), c4attr)
            else:
                _safe_addstr(stdscr, ry, x2, az, curses.A_DIM)
                _safe_addstr(stdscr, ry, x3, ad, curses.A_DIM)
                _safe_addstr(stdscr, ry, x4, (a.name or ""), curses.A_DIM)
        row = base_row + max(used, n_assignments)
        # SEPARATOR ROW: blank, spans all 4 cols, pushes next group down
        if row < h - 1:
            _safe_addstr(stdscr, row, x1, " " * (w - 2))
        row += 1

    # ---- current assignment column-4 pull-down (device) ----
    cur = state.cur_group()
    if cur is not None and mode == MODE_DEVICE:
        filtered = device_pulldown_items(state, search)
        list_y = min(row if row > 0 else hdr + 3, h - 3)
        list_h = max(1, h - list_y - 2)
        n = len(filtered) + 1
        iface_map = state.iface_map
        for i in range(list_h):
            idx = top + i
            if idx >= n:
                break
            if idx < len(filtered):
                nm = filtered[idx]
                txt = _iface.annotate(iface_map[nm]) if nm in iface_map else nm
            else:
                txt = QUIT_LABEL
            attr = curses.A_REVERSE if idx == device_index else 0
            _safe_addstr(stdscr, list_y + i, x4, "  " + txt, attr)

    # ---- TWO-line status bar ----
    line1, line2 = _first.footer_lines(footer)
    _safe_addstr(stdscr, h - 2, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 2, 0, line1, curses.A_REVERSE)
    _safe_addstr(stdscr, h - 1, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 1, 0, line2, curses.A_REVERSE)
    stdscr.refresh()


def _input_search(stdscr, prompt: str) -> str:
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


def _list_height(stdscr) -> int:
    h, _w = stdscr.getmaxyx()
    return max(1, h - 11)


# ---------------------------------------------------------------------------
# F10 eligibility
# ---------------------------------------------------------------------------


def _f10_eligible(
    state: SecondStageState,
    mode: str | None,
    zone_text: str,
    device_index: int,
    search: str,
) -> bool:
    """F10 available iff: no radio selected | zone selected+valid | device selected+valid."""
    if not state.groups:
        return False
    if mode is None:
        return True
    if mode == MODE_ZONE:
        return bool("".join(zone_text.split())[:ZONE_MAX_LEN])  # valid non-whitespace
    if mode == MODE_DEVICE:
        filtered = device_pulldown_items(state, search)
        return bool(filtered) and 0 <= device_index < len(
            filtered
        )  # valid device selected
    return True


# ---------------------------------------------------------------------------
# assignment row insertion / reflow
# ---------------------------------------------------------------------------


def _insert_assignment(group: TopologyGroup, at: int, insert: bool) -> int:
    """ENTER commits + advance; Insert explicitly inserts. Returns new index."""
    while len(group.assignments) <= at:
        group.assignments.append(Assignment())
    # ensure a blank next assignment row beneath current, same topology group
    if insert:
        group.assignments.insert(at + 1, Assignment())
        return at + 1
    # ENTER advances to next assignment row (insert beneath if at end)
    if at + 1 >= len(group.assignments):
        group.assignments.append(Assignment())
        return at + 1
    return at + 1


# ---------------------------------------------------------------------------
# core loop
# ---------------------------------------------------------------------------


def run_tui(stdscr, *, title, state, footer, no_color=False):
    curses.curs_set(0)
    if curses.has_colors() and not no_color:
        curses.start_color()
        curses.use_default_colors()
    stdscr.keypad(True)

    mode: str | None = None  # no radio selected at first
    col = 1  # cursor col-2 (Zone) at first line col-1
    zone_text = ""
    top = 0
    search = ""
    device_index = 0
    action = "quit"
    cancelled = False
    state.current_group = 0
    state.current_assignment = 0

    while True:
        cur = state.cur_group()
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
            status=f"group {state.current_group+1}/{len(state.groups)} row {state.current_assignment+1} remaining={len(remaining)}",
            current_group=state.current_group,
        )
        key = stdscr.getch()

        # ---- exit: ESC or Quit; F10 NOT exit ----
        if key == 27:
            raise SystemExit(0)   # ESC quit straight to exit(0); no JSON output
        if (
            key in (ord("q"), ord("Q"))
            and col == 3
            and mode == MODE_DEVICE
            and device_index == len(filtered)
        ):
            action = "quit"
            cancelled = False
            break

        if key == _KEY_DEL:
            # DEL deletes the assignment row at the cursor. The last row of
            # a topology group cannot be deleted: clear it instead.
            if cur is not None:
                state.delete_current_assignment()
            mode = None
            zone_text = ""
            search = ""
            device_index = 0
            top = 0
            col = 1
            continue

        editing_zone = col == 3 and mode == MODE_ZONE

        # ---- navigation (h/j/k/l ordinary text while editing zone) ----
        if key == curses.KEY_LEFT:
            col = max(1, col - 1)
            continue
        if key == curses.KEY_RIGHT:
            col = min(3, col + 1)
            continue
        if key == ord("\t"):
            col = 1 + (col % 3)
            continue
        if key == _KEY_BTAB:
            col = 1 + ((col - 2) % 3)
            continue
        if key in (_KEY_F5, _KEY_F6):
            # subtopologies are introduced in the third stage
            continue
        if key in (_KEY_F3, _KEY_F4):
            if state.groups:
                step = -1 if key == _KEY_F3 else 1
                state.current_group = (
                    state.current_group + step
                ) % len(state.groups)
                state.current_assignment = 0
            mode = None
            zone_text = ""
            col = 1
            top = 0
            search = ""
            device_index = 0
            continue
        if not editing_zone:
            if key == ord("h"):
                col = max(1, col - 1)
                continue
            if key == ord("l"):
                col = min(3, col + 1)
                continue
            if key in (curses.KEY_UP, ord("k")):
                if col == 3 and mode == MODE_DEVICE:
                    device_index = max(0, device_index - 1)
                    top = min(top, device_index)
                elif cur and state.current_assignment > 0:
                    state.current_assignment -= 1
                continue
            if key in (curses.KEY_DOWN, ord("j")):
                if col == 3 and mode == MODE_DEVICE:
                    device_index = min(ndev - 1, device_index + 1)
                    if device_index >= top + _list_height(stdscr):
                        top = device_index - _list_height(stdscr) + 1
                elif cur and state.current_assignment < len(cur.assignments) - 1:
                    state.current_assignment += 1
                continue

        # ---- radio toggle (per row; not affect other rows; either-or or none) ----
        if key == ord(" "):
            if col == 1:
                _set_assignment_kind(state, None if mode == MODE_ZONE else MODE_ZONE)
                mode = None if mode == MODE_ZONE else MODE_ZONE
            elif col == 2:
                _set_assignment_kind(
                    state, None if mode == MODE_DEVICE else MODE_DEVICE
                )
                mode = None if mode == MODE_DEVICE else MODE_DEVICE
            continue

        if key == ord("/") and col == 3 and mode == MODE_DEVICE:
            search = _input_search(stdscr, "search: ")
            top = 0
            device_index = 0
            continue

        # ---- column-4 ZONE inline editing; h/j/k/l ordinary text ----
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

        # ---- F10 remapped: total EXIT of all stages -> final JSON ----
        if key == _KEY_F10 or key == _KEY_F10_ALT:
            raise TotalExit()                       # F10: total exit ALL stages -> final JSON
        if key == _KEY_F7:
            action = "prev"; cancelled = False; break   # F7: previous stage
        if key == _KEY_F8:
            action = "next"; cancelled = False; break   # F8: next stage

        # ---- ENTER -> commit + advance next assignment row in same group ----
        if key in (curses.KEY_ENTER, 10, 13):
            if col == 1:
                mode = MODE_ZONE
                _set_assignment_kind(state, MODE_ZONE)
                col = 3
                continue
            if col == 2:
                mode = MODE_DEVICE
                _set_assignment_kind(state, MODE_DEVICE)
                col = 3
                continue
            if col == 3 and cur is not None:
                at = state.current_assignment
                if mode == MODE_ZONE:
                    entered = "".join(zone_text.split())[:ZONE_MAX_LEN]
                    if not entered:
                        continue  # empty zone ENTER noop
                    cur.assignments[at].kind = MODE_ZONE
                    cur.assignments[at].name = entered
                    cur.assignments[at].zone = entered
                    cur.assignments[at].device = None
                    zone_text = ""
                    state.current_assignment = _insert_assignment(cur, at, insert=False)
                    mode = None
                    col = 1
                    continue
                if mode == MODE_DEVICE:
                    if not (0 <= device_index < len(filtered)):
                        if device_index == len(filtered):
                            action = "quit"
                            cancelled = False
                            break  # Quit in combo pull-down
                        continue
                    chosen = filtered[device_index]
                    cur.assignments[at].kind = MODE_DEVICE
                    cur.assignments[at].name = chosen
                    cur.assignments[at].zone = None
                    cur.assignments[at].device = chosen
                    state.eliminate(chosen)  # eliminate from remaining
                    device_index = 0
                    top = 0
                    search = ""
                    state.current_assignment = _insert_assignment(cur, at, insert=False)
                    mode = None
                    col = 1
                    continue

        # ---- Insert -> insert additional assignment row ----
        if key == _KEY_INSERT and cur is not None:
            at = state.current_assignment
            cur.assignments.insert(at + 1, Assignment())
            state.current_assignment = at + 1
            mode = None
            col = 1
            continue

    return _result(
        state, title=title, footer=footer, action=action, cancelled=cancelled
    )


def _set_assignment_kind(state: SecondStageState, kind: str | None) -> None:
    cur = state.cur_group()
    if cur is None:
        return
    while len(cur.assignments) <= state.current_assignment:
        cur.assignments.append(Assignment())
    cur.assignments[state.current_assignment].kind = kind


def _result(
    state: SecondStageState, *, title, footer, action, cancelled
) -> dict[str, Any]:
    groups = [g.to_dict() for g in state.groups]
    assignments = [a.to_dict() for g in state.groups for a in g.assignments if a.kind]
    return {
        "configuration": {
            "version": 1,
            "stage": "second",
            "title": title,
            "framework": "dialog",
            "tui": "custom-made dialog-style curses",
            "keystroke_convention": "Debian/menuconfig",
            "exit": ["ESC", "Quit"],
            "f10_total_exit": True,
            "f10": "total exit -> final JSON",
            "f10_label": "Exit",
            "f9": "Next stage",
            "f10_total_exit": True,
            "header_menu_bar": title,
            "header_centered": True,
            "footer_status_bar": footer,
            "columns": 4,
            "column_headers": list(COLUMN_HEADERS),
            "layout": "4-column",
            "column_widths": {
                "topology": COL_TOPOLOGY_WIDTH,
                "zone": COL_RADIO_WIDTH,
                "device": COL_RADIO_WIDTH,
                "col4": "remaining",
            },
            "radio_group": ["Zone", "Device"],
            "unlabeled_radios": True,
            "either_or_or_none": True,
            "zone_max_len": ZONE_MAX_LEN,
            "zone_non_whitespace": True,
            "zone_empty_enter_does_nothing": True,
            "hjkl_text_while_editing": True,
            "first_stage_incorporated": True,
            "intermediate_json_saved": False,
            "separate_elimination_list": True,
            "track_current_topology_group": True,
            "separator_row": True,
            "header_title": HEADER_TITLE,
        },
        "action": action,
        "cancelled": cancelled,
        # JSON of second-stage topology: groups + assignments
        "topology_groups": groups,
        "topology": groups,
        "lines": assignments,
        "assignments": assignments,
        "count": len(assignments),
        "first_stage": list(state.first_stage),
        "discovered": list(state.discovered),
        "interfaces": list(state.discovered),
        "remaining": list(state.remaining),
        "eliminated": list(state.eliminated),
        "current_topology_group": state.current_group,
    }


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def second_stage(
    *,
    first_stage_result: Mapping[str, Any] | None = None,
    second_stage_result: Mapping[str, Any] | None = None,
    interfaces_override: Sequence[str] | None = None,
    timeout: float = 5.0,
    no_color: bool = False,
) -> dict[str, Any]:
    state = prepare(
        first_stage_result,
        interfaces_override=interfaces_override,
        timeout=timeout,
        second_stage_result=second_stage_result,
    )
    result = curses.wrapper(
        run_tui, title=HEADER_TITLE, state=state, footer=FOOTER, no_color=no_color
    )
    return _jsonable(result)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="second_stage",
        description="mensa-nftables 2nd-layer topology (TUI only). 'Mensa Nftables (2nd-layer Topology)'; "
        "4-col Topology/Zone/Device/blank; topology groups; F10 Next Topology (circular); "
        "ENTER next assignment; Insert; ESC/Quit; JSON. NOTHING changed on host.",
    )
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument(
        "--interfaces", default=None, help="comma-separated override (testing)"
    )
    parser.add_argument("--skip-first-stage", action="store_true")
    args = parser.parse_args(argv)
    override = (
        [s.strip() for s in args.interfaces.split(",") if s.strip()]
        if args.interfaces
        else None
    )
    first_stage_result: dict[str, Any] = {}
    if not args.skip_first_stage:
        first_stage_result = _first.first_stage(
            interfaces_override=override, no_color=args.no_color
        )
    result = second_stage(
        first_stage_result=first_stage_result,
        interfaces_override=override,
        no_color=args.no_color,
    )
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
