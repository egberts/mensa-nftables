# Third stage (stage 3) — assignment + saved graph

**TUI only. `dialog`-style. menuconfig.** `src/tui/third-stage.py`. Changes nothing. JSON. `doc/DESIGN-key-map.md`. 

## Purpose
Finish assignment using what stages 1 and 2 set up + found devices. 
Interfaces are found **once** before stage 1; same list for all 3; **no re-discovery**; no re-classify; no inference; no change; no saved intermediate JSON. 
Only assign **remaining unused** devices + extra zones. A subtopology can have no assignment. `upper`/`lower`/`stackable`; `stackable` interfaces only.

## Words
**Topology**; **Subtopology** (one parent); **topology group**; **subtopology group**; **subtopology row** (stage-2 4th column; first assignment); **assignment**; **assignment row**; **additional assignment row**; **Zone**; **Device**; **standalone zone**; **unassigned subtopology**; **separator**; **remaining**; **eliminated**. Assignments belong to subtopologies, not topologies. 

## Screen — `Mensa Nftables (3rd-stage Topology Assignment)`, 5 columns
Headers: `Topology` · `Subtopology` · `Zone` · `Device` · `Assignment`. Widths 30 / 30 / 7 / 7 / rest. Header + footer. 

- **Column 1:** static stage-1 (`name (zone)`, no key=, comma list, wraps).
- **Column 2:** static stage-2 = **4th column from stage 2**, **not a copy of column 1**, `name (zone)`, no key=.
- **Column 3/4:** `( )`/`(o)` radios `Zone`/`Device`; either-or or none; per row.
- **Column 5:** zone textbox / device pull-down; wraps; many lines.
- Cursor starts on first subtopology, column 3. Current topology highlighted. Pre-filled. Blank separator (5 wide). 

## What you can do
**Zone:** no spaces max14; Backspace; `h j k l` letters; empty noop; ENTER commit + next. 
**Device:** unused + eligible + stackable + traversal; empty; radio; ENTER commit + remove + next. `src/tui/identify.py`. 
**DEL:** delete the current assignment row and its saved radio/data values; the last row of a subtopology is cleared, not removed. 

## Output — then SAVE THE GRAPH
JSON keeps stage-1 order, stage-2 order, subtopology↔parent, zone+device, assignment order, unassigned, standalone zone; logical, not screen; no inference; no intermediate file. 

**Directed graph tree** saved as JSON `directed_graph` / `directed_graph_tree`. On **F10**, the JSON is written first, then the tree is printed as the very last step (`src/tui/compilation.py`). 
Stage-1 data-entry → stage-3 **topology (col 1)**. Stage-2 data-entry → stage-3 **subtopology (col 2)**, plus its stage-1 partner → topology. Topology groups contain subtopologies; assignments attach to subtopology. 

Nodes: `topology`, `subtopology`, `assignment`, `interface`. 
Edges: `contains`, `from-stage-1`, `from-stage-2`, `assigned`, `device`, `lower->upper`, `parent`. `stages: [1,2,3]`, `directed: true`, `saved: true`. `doc/DESIGN-UX.md`. 
Run `python3 src/tui/third-stage.py`.
