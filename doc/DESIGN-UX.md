# How the 3 stages work together

**TUI only. `dialog`-style. menuconfig. nothing changed. JSON.** keys `doc/DESIGN-key-map.md`. 
**Find interfaces once before stage 1; same list for all stages; no re-discovery; no saved intermediate; `stackable` is interfaces only.** `src/tui/third-stage.py run_all_stages`. 

## Stage 1 → Stage 2 → Stage 3

**Stage 1** (`first_stage.py`, `Mensa Nftables`, 3-col `Zone/Device/`): collect devices + zones; `name (zone)`, `name (status,foreign,type,upper,lower,stackable)`, no `key=`, comma list; removed-list; **stage-1→stage-2 topology**. 

**Stage 2** (`second_stage.py`, `Mensa Nftables (2nd-layer Topology)`, 4-col `Topology/Zone/Device/blank`): **stage-1 shown as topology (col 1)**; topology group; subtopology row; **4th column data-entry**; standalone zone; device-only; unassigned; separator; removed-list; **4th column → stage-3 subtopology.** 

**Stage 3** (`third-stage.py`, `Mensa Nftables (3rd-stage Topology Assignment)`, 5-col `Topology/Subtopology/Zone/Device/Assignment`): **stage-1 topology (col 1)**; **stage-2 subtopology (col 2) = stage-2 4th column; stage-1 partner → topology; not a copy**; assignments→subtopology; standalone zone; device-only; unassigned; separator; removed-list; no re-discovery; **F10→exit + JSON.** 

## Result — SAVE THE GRAPH
Stage 1→2. Stage 1+2→3. **Then save a directed graph.** 
**Directed graph tree of all 3 stages' devices + zones.** `_result.directed_graph`. 
Nodes `topology/subtopology/assignment/interface`. Edges `contains`,`from-stage-1`,`from-stage-2`,`assigned`,`device`,`lower->upper`,`parent`. Ordering + parent kept; not inferred; `upper`/`lower`/`stackable`/`topology`/`traversal`; saved as JSON. 

## Discovery vs UX vs Compilation
**Discovery** inventories. **UX** (3 stages) sets intent + removes duplicates. **Compiler** reads the graph + applies pre/post priority. Nothing in Discovery pre-decides topology. 
`src/discovery.py`, `src/tui/identify.py`. keys `doc/DESIGN-key-map.md`.
