# Third stage (stage 3) — assignment + saved graph

**TUI only. `dialog`-style. menuconfig.** `src/tui/third-stage.py`. Changes nothing. JSON. `doc/opencode/DESIGN-key-map.md`. 

## Purpose
Finish assignment using what stages 1 and 2 set up + found devices. 
Interfaces are found **once** before stage 1; same list for all 3; **no re-discovery**; no re-classify; no inference; no change; no saved intermediate JSON. 
Only assign **remaining unused** devices + extra zones. A level-2 can have no assignment. `upper`/`lower`/`stackable`; `stackable` interfaces only.

## Terms
Definitions: `doc/DESIGN-terminology.md` (`level-1`, `level-2`, `level-3`, assignment, group, row, separator, remaining, eliminated). Assignments belong to level-2, not level-1. 

## Screen — `Mensa Nftables (level-3 assignment)`, 5 columns
Headers: `Level-1` · `Level-2` · `Zone` · `Device` · `Assignment`. Widths 30 / 30 / 7 / 7 / rest. Header + footer. 

- **Column 1:** static stage-1 (`name (zone)`, no key=, comma list, wraps).
- **Column 2:** static stage-2 = **4th column from stage 2**, **not a copy of column 1**, `name (zone)`, no key=.
- **Column 3/4:** `( )`/`(o)` radios `Zone`/`Device`; either-or or none; per row.
- **Column 5:** zone textbox / device pull-down; wraps; many lines.
- Cursor starts on first level-2, column 3. Current level-1 highlighted. Pre-filled. Blank separator (5 wide). 

## What you can do
**Zone:** no spaces max14; Backspace; `h j k l` letters; empty noop; ENTER commit + next. 
**Device:** unused + eligible + stackable + traversal; empty; radio; ENTER commit + remove + next. `src/tui/identify.py`. 
**DEL:** delete the current assignment row and its saved radio/data values; the last row of a level-2 is cleared, not removed. 

## Output — then SAVE THE GRAPH
JSON keeps stage-1 order, stage-2 order, level-2↔parent, zone+device, assignment order, unassigned, standalone zone; logical, not screen; no inference; no intermediate file. 

**Directed graph tree** saved as JSON `directed_graph` / `directed_graph_tree`. On **F10**, the JSON is written first, then the tree is printed as the very last step (`src/tui/compilation.py`). 
Stage-1 data-entry → stage-3 **level-1 (col 1)**. Stage-2 data-entry → stage-3 **level-2 (col 2)**, plus its stage-1 partner → level-1. Level-1 groups contain level-2; assignments attach to level-2. 

Nodes: level-1, level-2, assignment, interface (code identifiers remain `topology`/`subtopology` until the code rename). 
Edges: `contains`, `from-stage-1`, `from-stage-2`, `assigned`, `device`, `lower->upper`, `parent`. `stages: [1,2,3]`, `directed: true`, `saved: true`. `doc/human/DESIGN-UX.md`. 
Run `python3 src/tui/third-stage.py`.
