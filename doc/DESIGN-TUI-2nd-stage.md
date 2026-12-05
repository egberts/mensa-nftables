# Second stage (stage 2) — sub-topology

**TUI only. `dialog`-style. menuconfig.** `src/tui/second_stage.py`. Changes nothing. JSON. `doc/DESIGN-key-map.md`. 

## Words
- **Topology** — a top-level item from stage 1.
- **Subtopology** — a stage-2 item under exactly one topology.
- **Topology group** — a topology row + its assignment rows.
- **Subtopology row** — a stage-2 row; also holds the first assignment.
- **Assignment** — a Zone or a Device (or neither).
- **Assignment row** / **additional assignment row** — one per assignment; extras under the same group.
- **Standalone zone** — a zone with no device. **Unassigned** — no zone/device. **Device-only** — a device with no zone.
- **Separator row** — blank line between groups. **Remaining** — unused devices. **Eliminated** — used/taken devices.

**Assignments go on subtopologies, not topologies.** 

## Before you start
Stage-1 incorporated. No intermediate JSON saved. Reuse removed-device list. Keep order. Keep parent links. Track column 1. Keep remaining list. 
`src/discovery.py` finds `upper`/`lower`/`stackable`. No re-discovery. `stackable` is interfaces only.

## Screen — `Mensa Nftables (2nd-layer Topology)`, 4 columns
Headers: `Topology` · `Zone` · `Device` · `(blank)`. Widths 30 / 7 / 7 / rest. Header + footer. 

- **Column 1:** static, wraps, can't edit; `name (zone)`, `name (status, type, upper/lower/stackable, foreign)`, no `key=`, comma list; all stage-1 shown; current one highlighted.
- **Column 2/3:** `( )`/`(o)` radios `Zone`/`Device`; either-or or none.
- **Column 4:** zone textbox / device pull-down; wraps; can be many lines.
- Subtopology row holds first assignment; extra assignment rows; blank separator.

## What you can do
**Zone:** no spaces, max 14; Backspace; `h j k l` letters; empty + ENTER = nothing; valid + ENTER = next assignment. 
**Device:** unused + eligible + stackable (`src/tui/identify.py`; `virbr1`→`vnet7`; `docker0` not `br-*`; same kind/owner blocked; `bridge fdb list`); empty OK; ENTER picks + removes + next. 
**DEL:** delete the current assignment row and its saved radio/data values; the last row of a topology group is cleared, not removed. 

## Output
JSON topology groups + assignments; keep order + parent + type + names; unassigned kept; standalone zone; not from screen; nothing saved. Stage-2 4th column → stage-3 subtopology.
