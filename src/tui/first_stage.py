#!/usr/bin/env python3
"""First-stage data entry — Terminal User Interface (no GUI, no CLI).

Implements revised doc/DESIGN-TUI.md FIRST-STAGE DATA ENTRY.

Framework
---------
- TUI only (no GUI, no CLI). 'dialog' is the *preferred* TUI framework,
  for now; this is a *custom-made* `dialog`-style TUI using **Debian/Linux
  menuconfig keystroke convention**.  It changes nothing (no interface,
  zone, or nftables modification); it collects data entry and emits JSON.

Preparation (revised DESIGN-TUI.md)
-----------------------------------
- Perform discovery of network interface devices (`ip link list`;
  reuses src/discovery.py; `/sys/class/net` fallback).
- **Maintain a separate list of discovered devices for elimination**
  (`remaining`): devices chosen in Device mode are removed so later
  lines offer only non-eliminated (remaining) interfaces.

First-stage data entry
----------------------
- **header menu bar; title is centered as `Mensa Nftables`**
- **3-column layout; column headers: `Zone`, `Device`, (blank)**
- **footer status bar**
- **First line appears**, and each subsequent line has the same layout:
    * Column 1 — a **radio button: Zone**
    * Column 2 — a **radio button: Device**
      (grouped together, either-or, only one selectable)
    * Column 3 — a **textbox** (Zone) or **pull-down** (Device)
- **Exit**: press **F10**, or select **Quit** in the combo pull-down.
- **At exit, outputs a JSON of first-stage topology.**

Per-line behavior (revised DESIGN-TUI.md)
-----------------------------------------
- **Zone radio selected** → column-3 **textbox** takes user-definable
  **non-whitespace** text (maximum **14**-char length); accept a text
  string. **If no text inputted, ENTER does nothing (stays in the same
  field).** After entering text for the zone label, **ENTER goes to the
  next line.**
- **Device radio selected** → column-3 **textbox becomes a pull-down box
  of valid interfaces**. After selection, **ENTER goes to the next line
  also of the same line-layout. After ENTER, that interface is eliminated
  from the separately-maintained discovered devices.** For the nth line,
  the Device pull-down shows **non-eliminated (remaining)** interfaces.
- **This continues until EXIT** (F10 / Quit).
- **Outputs a JSON of first-stage topology.**

Keystroke convention (Debian / menuconfig style)
------------------------------------------------
- ←/→ or h/l move column · ↑/↓ or k/j move/scroll
- Tab skip field · Shift-Tab previous field
- Space toggle radio (Zone vs Device, either-or)
- type in col-3 edit zone textbox (non-whitespace, max 14)
- Enter save cell/next field (empty Zone + ENTER does nothing)
- / search (pull-down) · DEL delete/clear row · F8 next stage · F10 save-exit
- `Quit` quit · Esc quit (exit 0, no JSON)

JSON output: `{"configuration": {...}, "first_stage_topology": [...],
"topology": [...], "lines": [...], "zone_or_device...", "interfaces",
"discovered", "remaining"/"eliminated", "count", ...}`.
"""

from __future__ import annotations

import argparse
import curses
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

try:
    import discovery  # type: ignore
except Exception:  # pragma: no cover
    discovery = None  # type: ignore

APP_TITLE = "Mensa Nftables"
#: header menu bar title, CENTERED (revised DESIGN-TUI.md).
HEADER_TITLE = "Mensa Nftables"
COLUMN_HEADERS = ("Zone", "Device", "")
HEADER = "Mensa Nftables"  # centered at render time
FOOTER = (
    "                                                              [Del] Delete row\n"
    "                                            [F8] Next stage   [F10] Save-Exit"
)
ZONE_MAX_LEN = 14

TAG_QUIT = "__quit__"
QUIT_LABEL = "Quit"
MODE_ZONE = "zone"
MODE_DEVICE = "device"

_KEY_F10 = getattr(curses, "KEY_F10", 1237)
_KEY_F10_ALT = 1237
_KEY_F7 = getattr(curses, "KEY_F7", 1236)
_KEY_F8 = getattr(curses, "KEY_F8", 1238)
_KEY_F3 = getattr(curses, "KEY_F3", 1231)
_KEY_F4 = getattr(curses, "KEY_F4", 1232)
_KEY_F5 = getattr(curses, "KEY_F5", 1233)
_KEY_F6 = getattr(curses, "KEY_F6", 1234)
_KEY_BTAB = getattr(curses, "KEY_BTAB", 273)
_KEY_DEL = getattr(curses, "KEY_DC", 330)


class TotalExit(Exception):
    """F10 in ANY stage: total exit of all stages -> generate final JSON output."""

    def __init__(self, result: Mapping[str, Any] | None = None):
        self.result = result
        super().__init__("total exit")


# ---------------------------------------------------------------------------
# Preparation: discovery + separate elimination list
# ---------------------------------------------------------------------------


@dataclass
class Interface:
    name: str
    ifindex: int | None = None
    kind: str | None = None
    operstate: str | None = None
    master: str | None = None
    source: str | None = None

    def label(self) -> str:
        return self.name + "  (" + ", ".join(self.annotation_parts()) + ")"

    def annotation_parts(self) -> list[str]:
        return [
            f"status={line_status(self.name, operstate=self.operstate)}",
            f"foreign={'|'.join(foreign_associations(self.name)) or 'none'}",
            f"type={interface_type(self)}",
        ]


def discover_interfaces(
    *, override: Sequence[str] | None = None, timeout: float = 5.0
) -> list[Interface]:
    """Perform discovery of network interface devices (`ip link list`). Read-only."""
    if override is not None:
        return [Interface(name=n, source="override") for n in override]
    if discovery is not None:
        try:
            return [
                Interface(
                    name=i.ifname,
                    ifindex=i.ifindex,
                    kind=i.kind,
                    operstate=i.operstate,
                    master=i.master,
                    source="src/discovery.py (ip link list)",
                )
                for i in discovery.discover_interfaces(
                    with_addresses=False, timeout=timeout
                )
            ]
        except Exception:  # noqa: BLE001
            pass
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
            [ip, "-j", "link"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            out = [
                Interface(
                    name=str(e["ifname"]),
                    ifindex=e.get("ifindex"),
                    kind=(e.get("linkinfo") or {}).get("info_kind"),
                    operstate=e.get("operstate"),
                    source="ip link list",
                )
                for e in json.loads(proc.stdout)
                if isinstance(e, dict) and e.get("ifname")
            ]
            if out:
                return out
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        pass
    try:
        proc = subprocess.run(
            [ip, "link"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        out = []
        for line in proc.stdout.splitlines():
            if not line or line[0].isspace():
                continue
            parts = line.split(":", 2)
            if len(parts) >= 2 and parts[0].strip().isdigit():
                out.append(
                    Interface(
                        name=parts[1].strip(),
                        ifindex=int(parts[0]),
                        source="ip link list",
                    )
                )
        if out:
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return [
            Interface(name=n, source="/sys/class/net")
            for n in sorted(os.listdir("/sys/class/net"))
        ]
    except OSError:
        return []


# Back-compat alias.
list_interfaces = discover_interfaces


@dataclass
class TopologyLine:
    """One committed first-stage line (same layout each line)."""

    mode: str  # zone | device
    name: str  # zone label or interface name
    column1: str = COLUMN_HEADERS[0]
    column2: str = COLUMN_HEADERS[1]
    zone: str | None = None
    device: str | None = None
    user_defined: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.mode,
            "name": self.name,
            "zone_or_device": self.mode,
            "zone": self.zone,
            "device": self.device,
            "user_defined": self.user_defined,
            "column1": self.column1,
            "column2": self.column2,
            "column3": self.name,
            "layout": "3-column",
        }


@dataclass
class FirstStageState:
    """First-stage data-entry state."""

    discovered: list[str] = field(default_factory=list)  # all discovered devices
    remaining: list[str] = field(default_factory=list)  # discovered minus eliminated
    eliminated: list[str] = field(default_factory=list)  # removed devices
    lines: list[TopologyLine] = field(default_factory=list)
    interfaces: list[Interface] = field(default_factory=list)

    def eliminate(self, name: str) -> None:
        """After ENTER on Device, interface eliminated from discovered list."""
        if name in self.remaining:
            self.remaining.remove(name)
        if name not in self.eliminated:
            self.eliminated.append(name)

    def restore(self, name: str) -> None:
        """Undo elimination when a committed Device row is deleted."""
        if name in self.eliminated:
            self.eliminated.remove(name)
        if name not in self.remaining:
            self.remaining.append(name)
            if name in self.discovered:
                order = {n: i for i, n in enumerate(self.discovered)}
                self.remaining.sort(key=lambda n: order.get(n, len(order)))

    def next_remaining_for_line(self) -> list[str]:
        """For nth-line Device pulldown: non-eliminated (remaining) interfaces."""
        return list(self.remaining)

    def delete_last_line(self) -> TopologyLine | None:
        """Delete the last committed row; restore its eliminated device."""
        if not self.lines:
            return None
        removed = self.lines.pop()
        device_name = removed.device or (
            removed.name if removed.mode == MODE_DEVICE else None
        )
        if device_name:
            self.restore(device_name)
        return removed


def prepare(
    override: Sequence[str] | None = None,
    timeout: float = 5.0,
    first_stage_result: Mapping[str, Any] | None = None,
) -> FirstStageState:
    """Discovery + separate elimination list (optionally restore a prior run)."""
    interfaces = discover_interfaces(override=override, timeout=timeout)
    names = [i.name for i in interfaces]
    if not first_stage_result:
        return FirstStageState(
            discovered=list(names),
            remaining=list(names),
            eliminated=[],
            lines=[],
            interfaces=interfaces,
        )
    discovered = [
        str(n) for n in (first_stage_result.get("discovered") or names)
    ]
    eliminated = [str(n) for n in (first_stage_result.get("eliminated") or [])]
    remaining = [
        str(n)
        for n in (
            first_stage_result.get("remaining")
            or [n for n in discovered if n not in eliminated]
        )
    ]
    iface_by_name = {i.name: i for i in interfaces}
    for n in discovered:
        iface_by_name.setdefault(n, Interface(name=n))
    lines: list[TopologyLine] = []
    for entry in (
        first_stage_result.get("first_stage_topology")
        or first_stage_result.get("topology")
        or []
    ):
        if not isinstance(entry, Mapping):
            continue
        mode = str(entry.get("kind") or entry.get("mode") or MODE_ZONE)
        name = str(
            entry.get("name") or entry.get("zone") or entry.get("device") or ""
        )
        lines.append(
            TopologyLine(
                mode=mode,
                name=name,
                zone=entry.get("zone"),
                device=entry.get("device"),
                user_defined=bool(entry.get("user_defined")),
            )
        )
    return FirstStageState(
        discovered=discovered,
        remaining=remaining,
        eliminated=eliminated,
        lines=lines,
        interfaces=[iface_by_name[n] for n in discovered if n in iface_by_name],
    )


# ---------------------------------------------------------------------------
# zone text rule
# ---------------------------------------------------------------------------


def sanitize_zone(text: str, max_len: int = ZONE_MAX_LEN) -> str:
    cleaned = "".join(text.split())
    return cleaned[:max_len]


def zone_is_valid(text: str, max_len: int = ZONE_MAX_LEN) -> bool:
    return bool(text) and len(text) <= max_len and not any(ch.isspace() for ch in text)


# ---------------------------------------------------------------------------
# curses rendering
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# per-interface annotation (revised): status, foreign-SW association, type
# ---------------------------------------------------------------------------

# known foreign software components (mirrors src/tui/foreign_nftables.py);
# `possible association` is heuristic, not proof.
_FOREIGN_TABLES = (
    "docker",
    "libvirt",
    "lxc",
    "lxd",
    "incus",
    "firewalld",
    "kube-proxy",
    "calico",
    "tailscale",
    "netavark",
    "nftables",
)

# interface-name signatures -> possible foreign SW component.
_FOREIGN_INTERFACE_PATTERNS = (
    ("docker", ("docker", "br-", "veth")),  # docker bridges / veth pairs
    ("libvirt", ("virbr", "vnet", "vif", "tap")),  # libvirt bridges / tap devices
    ("lxc", ("lxcbr", "lxc")),  # LXC bridge
    ("lxd", ("lxdbr", "lxd")),  # LXD bridge
    ("incus", ("incusbr", "incus")),
    ("kubernetes", ("cni", "cali", "flannel", "kube")),
    ("tailscale", ("tailscale", "ts-")),
    ("wireguard", ("wg",)),
    ("openvpn", ("tun", "tap")),
)


def foreign_associations(name: str) -> list[str]:
    """Possible association with foreign SW components (heuristic, not proof)."""
    n = (name or "").lower()
    found: list[str] = []
    for component, prefixes in _FOREIGN_INTERFACE_PATTERNS:
        if any(n == p or n.startswith(p) for p in prefixes):
            found.append(component)
    # Reuse the nftables controller attribution heuristic if available.
    try:
        import discovery as _disc  # type: ignore

        for who in sorted(_disc.attribute_controller(table_name=name, chain_name=name)):
            if who not in found:
                found.append(who)
    except Exception:  # noqa: BLE001
        pass
    return found


def interface_type(iface: "Interface") -> str:
    """Interface type (kernel kind / link_type / loopback / bridge / ...)."""
    if getattr(iface, "kind", None):
        return str(iface.kind)
    if getattr(iface, "link_type", None):
        return str(iface.link_type)
    if iface.name == "lo":
        return "loopback"
    return "ether"


def line_status(
    name: str,
    *,
    operstate: str | None = None,
    used: set[str] | None = None,
    eliminated: set[str] | None = None,
) -> str:
    """Per-interface line status string."""
    parts: list[str] = []
    if operstate:
        parts.append(str(operstate).lower())
    used = used or set()
    eliminated = eliminated or set()
    if name in eliminated:
        parts.append("eliminated")
    elif name in used:
        parts.append("used")
    else:
        parts.append("available")
    return ",".join(parts) if parts else "available"


def annotate_interface(
    iface: "Interface",
    *,
    used: set[str] | None = None,
    eliminated: set[str] | None = None,
) -> str:
    """`name (status, foreign, type)` — parenthesised next to interface name."""
    status = line_status(
        iface.name, operstate=iface.operstate, used=used, eliminated=eliminated
    )
    foreign = "|".join(foreign_associations(iface.name)) or "none"
    base = f"{iface.name} (status={status}, foreign={foreign}, type={interface_type(iface)}"
    # Part: DESIGN-interfaces.md — add upper/lower if applicable (kernel
    # lower_*/upper_* + master/slaves; recorded as ifindex refs upstream).
    try:
        import interfaces as _iface  # type: ignore

        lowers = _iface.lower_devices(iface.name)
        uppers = _iface.upper_devices(iface.name)
        if lowers:
            base += ", upper=" + "|".join(
                f"{r.name}#{r.ifindex}" if r.ifindex is not None else r.name
                for r in lowers
            )
        if uppers:
            base += ", lower=" + "|".join(
                f"{r.name}#{r.ifindex}" if r.ifindex is not None else r.name
                for r in uppers
            )
    except Exception:  # noqa: BLE001
        # fall back to discovery device tree fields if present
        mast = getattr(iface, "master", None)
        if mast:
            base += f", lower={mast}"
    return base + ")"


def _safe_addstr(win, y, x, text, attr=0):
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x < 0:
        return
    try:
        win.addnstr(y, x, text, max(0, w - x - 1), attr)
    except curses.error:
        pass


def _centered(win, y, text, attr=0):
    h, w = win.getmaxyx()
    x = max(0, (w - len(text)) // 2)
    _safe_addstr(win, y, x, text, attr)


def footer_lines(footer: str | Sequence[str]) -> tuple[str, str]:
    """Normalize a footer into the TWO-line status bar."""
    if isinstance(footer, str):
        parts = footer.splitlines()
    else:
        parts = [str(p) for p in footer]
    return (
        parts[0] if parts else "",
        parts[1] if len(parts) > 1 else "",
    )


def _draw(
    stdscr,
    *,
    title,
    footer,
    state,
    mode,
    col,
    zone_text,
    device_sel,
    device_index,
    top,
    search,
    current_row,
    status,
):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    col1_w = max(8, w // 4)
    col2_w = max(8, w // 4)
    col3_x = col1_w + col2_w + 2

    # header menu bar; TITLE CENTERED 'Mensa Nftables'
    _safe_addstr(stdscr, 0, 0, " " * (w - 1))
    _centered(stdscr, 0, title, curses.A_REVERSE)

    hdr_y = 2
    _safe_addstr(
        stdscr, hdr_y, 1, COLUMN_HEADERS[0], curses.A_BOLD | curses.A_UNDERLINE
    )
    _safe_addstr(
        stdscr, hdr_y, col1_w + 1, COLUMN_HEADERS[1], curses.A_BOLD | curses.A_UNDERLINE
    )
    _safe_addstr(
        stdscr, hdr_y, col3_x, COLUMN_HEADERS[2], curses.A_BOLD | curses.A_UNDERLINE
    )
    _safe_addstr(stdscr, hdr_y + 1, 1, "─" * (w - 2))
    for yy in range(hdr_y + 1, h - 2):
        _safe_addstr(stdscr, yy, col1_w, "│")
        _safe_addstr(stdscr, yy, col1_w + col2_w + 1, "│")

    # committed lines (each same 3-column layout)
    row_y = hdr_y + 2
    for ln in state.lines:
        if row_y >= h - 2:
            break
        rz = "(o)" if ln.mode == MODE_ZONE else "( )"
        rd = "(o)" if ln.mode == MODE_DEVICE else "( )"
        _safe_addstr(stdscr, row_y, 1, f"{rz} Zone", curses.A_DIM)
        _safe_addstr(stdscr, row_y, col1_w + 1, f"{rd} Device", curses.A_DIM)
        _safe_addstr(stdscr, row_y, col3_x, ln.name, curses.A_DIM)
        row_y += 1

    # current editing line (first line appears; subsequent same layout)
    cur = current_row + len(state.lines)
    cur_y = hdr_y + 2 + len(state.lines)
    rz = "(o)" if mode == MODE_ZONE else "( )"
    rd = "(o)" if mode == MODE_DEVICE else "( )"
    a1 = curses.A_REVERSE if col == 0 else 0
    a2 = curses.A_REVERSE if col == 1 else 0
    a3 = curses.A_REVERSE if col == 2 else 0
    _safe_addstr(
        stdscr, cur_y, 1, f"{rz} Zone", a1 | (curses.A_BOLD if mode == MODE_ZONE else 0)
    )
    _safe_addstr(
        stdscr,
        cur_y,
        col1_w + 1,
        f"{rd} Device",
        a2 | (curses.A_BOLD if mode == MODE_DEVICE else 0),
    )

    if mode == MODE_ZONE:
        _safe_addstr(stdscr, cur_y, col3_x, f"[{zone_text:<{ZONE_MAX_LEN}}]", a3)
        _safe_addstr(
            stdscr,
            cur_y + 1,
            col3_x,
            f"non-whitespace · max {ZONE_MAX_LEN} · {len(zone_text)}/{ZONE_MAX_LEN} · empty ENTER does nothing",
            curses.A_DIM,
        )
    else:
        _safe_addstr(
            stdscr, cur_y, col3_x, "▼ " + (device_sel or "(choose interface)"), a3
        )
        list_y = min(cur_y + 1, h - 3)
        list_h = max(1, h - list_y - 2)
        remaining = state.next_remaining_for_line()
        filtered = _filter_devices(remaining, search, state.interfaces)
        iface_map = {i.name: i for i in state.interfaces}
        used_names = {ln.name for ln in state.lines}
        elim = set(state.eliminated)
        n = len(filtered) + 1  # + Quit
        for i in range(list_h):
            idx = top + i
            if idx >= n:
                break
            if idx < len(filtered):
                nm = filtered[idx]
                mark = " ▸" if nm == device_sel else "  "
                text = annotate_interface(
                    iface_map.get(nm, Interface(name=nm)),
                    used=used_names,
                    eliminated=elim,
                )
            else:
                mark = "  "
                text = QUIT_LABEL
            attr = curses.A_REVERSE if (col == 2 and idx == device_index) else 0
            _safe_addstr(stdscr, list_y + i, col3_x, mark + text, attr)
        if search:
            _safe_addstr(
                stdscr, cur_y + 1, col3_x, f"search:{search}", curses.A_UNDERLINE
            )
        _safe_addstr(
            stdscr,
            cur_y,
            col3_x + max(1, w - col3_x - len("remaining=") - 1),
            f"remaining={len(filtered)}",
            curses.A_DIM,
        )
    _ = cur

    line1, line2 = footer_lines(footer)
    _safe_addstr(stdscr, h - 2, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 2, 0, line1, curses.A_REVERSE)
    _safe_addstr(stdscr, h - 1, 0, " " * (w - 1))
    _safe_addstr(stdscr, h - 1, 0, line2, curses.A_REVERSE)
    stdscr.refresh()


def _filter_devices(
    names: Sequence[str], search: str, interfaces: Sequence[Interface]
) -> list[str]:
    if not search:
        return list(names)
    s = search.lower()
    labels = {i.name: i.label().lower() for i in interfaces}
    return [n for n in names if s in n.lower() or s in labels.get(n, n.lower())]


def _list_height(stdscr) -> int:
    h, _w = stdscr.getmaxyx()
    return max(1, h - 10)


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


# ---------------------------------------------------------------------------
# core loop
# ---------------------------------------------------------------------------


def run_tui(stdscr, *, title, state, footer, no_color=False):
    curses.curs_set(0)
    if curses.has_colors() and not no_color:
        curses.start_color()
        curses.use_default_colors()
    stdscr.keypad(True)

    mode = MODE_ZONE
    col = 0
    zone_text = ""
    device_sel = ""
    top = 0
    search = ""
    device_index = 0
    action = "quit"
    cancelled = False

    while True:
        remaining = state.next_remaining_for_line()
        filtered = _filter_devices(remaining, search, state.interfaces)
        ndev = len(filtered) + 1
        _draw(
            stdscr,
            title=title,
            footer=footer,
            state=state,
            mode=mode,
            col=col,
            zone_text=zone_text,
            device_sel=device_sel,
            device_index=device_index,
            top=top,
            search=search,
            current_row=0,
            status=f"line {len(state.lines)+1} mode={mode} col={col+1}/3 remaining={len(remaining)}",
        )
        key = stdscr.getch()

        if key == _KEY_F10 or key == _KEY_F10_ALT:
            raise TotalExit()                       # F10: total exit ALL stages -> final JSON
        if key == _KEY_F8:
            action = "next"; cancelled = False; break   # F8: next stage
        if key == _KEY_F7:
            continue                                    # F7: no previous page here
        if key == 27:
            raise SystemExit(0)   # ESC quit straight to exit(0); no JSON output
        if key == _KEY_DEL:
            # DEL deletes the row at the cursor: clear the in-progress row;
            # if it is already empty, remove the last committed row.
            if zone_text or device_sel:
                zone_text = ""
                device_sel = ""
                mode = MODE_ZONE
            elif state.lines:
                state.delete_last_line()
            else:
                mode = MODE_ZONE
            search = ""
            top = 0
            device_index = 0
            col = 0
            continue

        editing_zone = col == 2 and mode == MODE_ZONE

        # column navigation; h/l/k/j nav disabled while editing zone textbox
        if key == curses.KEY_LEFT:
            col = max(0, col - 1)
            continue
        if key == curses.KEY_RIGHT:
            col = min(2, col + 1)
            continue
        if key == ord("\t"):
            col = (col + 1) % 3
            continue
        if key == _KEY_BTAB:
            col = (col - 1) % 3
            continue
        if key in (_KEY_F3, _KEY_F4, _KEY_F5, _KEY_F6):
            # no topology/subtopology areas in the first stage
            continue
        if not editing_zone:
            if key == ord("h"):
                col = max(0, col - 1)
                continue
            if key == ord("l"):
                col = min(2, col + 1)
                continue
            if key in (curses.KEY_UP, ord("k")):
                if col == 2 and mode == MODE_DEVICE:
                    device_index = max(0, device_index - 1)
                    top = min(top, device_index)
                continue
            if key in (curses.KEY_DOWN, ord("j")):
                if col == 2 and mode == MODE_DEVICE:
                    device_index = min(ndev - 1, device_index + 1)
                    if device_index >= top + _list_height(stdscr):
                        top = device_index - _list_height(stdscr) + 1
                continue

        if key == ord(" "):
            if col == 0:
                mode = MODE_ZONE
            elif col == 1:
                mode = MODE_DEVICE
            continue

        if key == ord("/") and col == 2 and mode == MODE_DEVICE:
            search = _input_search(stdscr, "search: ")
            top = 0
            device_index = 0
            continue

        # ---- column-3 ZONE TEXTBOX: inline editing (non-whitespace, max 14) ----
        if editing_zone:
            if key in (curses.KEY_BACKSPACE, 127, 8):
                zone_text = zone_text[:-1]
                continue
            if 32 <= key <= 126:
                c = chr(key)
                if c.isspace():
                    continue  # non-whitespace
                if len(zone_text) >= ZONE_MAX_LEN:
                    continue  # maximum 14-char length
                zone_text += c  # echo + advance
                continue

        if key in (curses.KEY_ENTER, 10, 13):
            if col == 0:
                mode = MODE_ZONE
                col = 2
                continue
            if col == 1:
                mode = MODE_DEVICE
                col = 2
                continue
            # column 3
            if mode == MODE_ZONE:
                entered = sanitize_zone(zone_text, ZONE_MAX_LEN)
                # If no text inputted, ENTER does nothing (stays in same field).
                if not entered:
                    continue
                # pressing ENTER after entering zone label goes to next line
                state.lines.append(
                    TopologyLine(
                        mode=MODE_ZONE,
                        name=entered,
                        zone=entered,
                        device=None,
                        user_defined=True,
                    )
                )
                zone_text = ""
                col = 0
                mode = MODE_ZONE
                continue
            # device pull-down
            if 0 <= device_index < len(filtered) + 1:
                if device_index == len(filtered):  # Quit in combo pull-down
                    action = "quit"
                    cancelled = False
                    break
                chosen = filtered[device_index]
                device_sel = chosen
                # after ENTER -> next line, same layout; eliminate interface
                state.lines.append(
                    TopologyLine(
                        mode=MODE_DEVICE,
                        name=chosen,
                        zone=None,
                        device=chosen,
                        user_defined=False,
                    )
                )
                state.eliminate(chosen)
                device_sel = ""
                device_index = 0
                top = 0
                search = ""
                col = 0
                mode = MODE_DEVICE
                continue

        if (
            key == ord("q")
            and col == 2
            and mode == MODE_DEVICE
            and device_index == len(filtered)
        ):
            action = "quit"
            cancelled = False
            break

    topology = [ln.to_dict() for ln in state.lines]
    return {
        "configuration": {
            "version": 1,
            "stage": "first",
            "title": title,
            "framework": "dialog",  # preferred
            "tui": "custom-made dialog-style curses",
            "component": "pull-down",
            "keystroke_convention": "Debian/menuconfig",
            "exit": ["F10", "Quit"],
            "header_menu_bar": title,  # centered 'Mensa Nftables'
            "header_centered": True,
            "footer_status_bar": footer,
            "columns": 3,
            "column_headers": list(COLUMN_HEADERS),
            "layout": "3-column",
            "column3": {
                "zone": "textbox",
                "device": "pulldown of valid (non-eliminated) interfaces",
            },
            "zone_max_len": ZONE_MAX_LEN,
            "zone_non_whitespace": True,
            "zone_empty_enter_does_nothing": True,
            "radio_group": ["Zone", "Device"],
            "either_or_single_select": True,
            # Preparation
            "discovery": "network interface devices via `ip link list`",
            "separate_elimination_list": True,
        },
        "action": action,
        "cancelled": cancelled,
        # first-stage topology
        "first_stage_topology": topology,
        "topology": topology,
        "lines": topology,
        "count": len(topology),
        "zone_lines": [t for t in topology if t["kind"] == MODE_ZONE],
        "device_lines": [t for t in topology if t["kind"] == MODE_DEVICE],
        "zones": [t["name"] for t in topology if t["kind"] == MODE_ZONE],
        "devices": [t["name"] for t in topology if t["kind"] == MODE_DEVICE],
        # preparation + elimination
        "interfaces": list(state.discovered),
        "discovered": list(state.discovered),
        "remaining": list(state.remaining),
        "eliminated": list(state.eliminated),
        "source": {"interfaces": "ip link list", "discovery": "src/discovery.py"},
    }


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def first_stage(
    *,
    title: str = HEADER_TITLE,
    footer: str = FOOTER,
    interfaces_override: Sequence[str] | None = None,
    timeout: float = 5.0,
    no_color: bool = False,
    first_stage_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare (discovery + elimination list) then run first-stage; return JSON."""
    state = prepare(
        override=interfaces_override,
        timeout=timeout,
        first_stage_result=first_stage_result,
    )
    result = curses.wrapper(
        run_tui, title=title, state=state, footer=footer, no_color=no_color
    )
    return _jsonable(result)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="first_stage",
        description="mensa-nftables first-stage data entry (TUI only; no GUI/CLI). "
        "'Mensa Nftables' header; 3-column Zone/Device/blank; repeating lines; "
        "F10/Quit exits; outputs JSON of first-stage topology.",
    )
    parser.add_argument("--title", default=HEADER_TITLE)
    parser.add_argument("--footer", default=FOOTER)
    parser.add_argument(
        "--interfaces",
        default=None,
        help="comma-separated valid-interface override (testing); default `ip link list`",
    )
    parser.add_argument("--no-color", action="store_true")
    args = parser.parse_args(argv)
    override = (
        [s.strip() for s in args.interfaces.split(",") if s.strip()]
        if args.interfaces
        else None
    )
    result = first_stage(
        title=args.title,
        footer=args.footer,
        interfaces_override=override,
        no_color=args.no_color,
    )
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
