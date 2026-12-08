# Second stage (stage 2) — level-2

**TUI only. `dialog`-style. menuconfig.** `src/tui/second_stage.py`. Changes nothing. JSON. `doc/opencode/DESIGN-key-map.md`. 

## Terms
Definitions: `doc/DESIGN-terminology.md` (`level-1`, `level-2`, assignment, group, row, separator, remaining, eliminated).

**Assignments go on level-2, not level-1.** 

## Before you start
Stage-1 incorporated. No intermediate JSON saved. Reuse removed-device list. Keep order. Keep parent links. Track column 1. Keep remaining list. 
`src/discovery.py` finds `upper`/`lower`/`stackable`. No re-discovery. `stackable` is interfaces only.

## Screen — `Mensa Nftables (level-2)`, 4 columns
Headers: `Level-1` · `Zone` · `Device` · `(blank)`. Widths 30 / 7 / 7 / rest. Header + footer. 

- **Column 1:** static, wraps, can't edit; `name (zone)`, `name (status, type, upper/lower/stackable, foreign)`, no `key=`, comma list; all stage-1 shown; current one highlighted.
- **Column 2/3:** `( )`/`(o)` radios `Zone`/`Device`; either-or or none.
- **Column 4:** zone textbox / device pull-down; wraps; can be many lines.
- level-2 row holds first assignment; extra assignment rows; blank separator.

## What you can do
**Zone:** no spaces, max 14; Backspace; `h j k l` letters; empty + ENTER = nothing; valid + ENTER = next assignment. 
**Device:** unused + eligible + stackable (`src/tui/identify.py`; `virbr1`→`vnet7`; `docker0` not `br-*`; same kind/owner blocked; `bridge fdb list`); empty OK; ENTER picks + removes + next. 
**DEL:** delete the current assignment row and its saved radio/data values; the last row of a level-1 group is cleared, not removed. 

## Output
JSON level-1 groups + assignments; keep order + parent + type + names; unassigned kept; standalone zone; not from screen; nothing saved. Stage-2 4th column → stage-3 level-2.
