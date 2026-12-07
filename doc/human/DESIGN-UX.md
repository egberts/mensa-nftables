User Interface
===

Idea is to construct a direct graph of devices/zones using TUI.

TUI screen layout has 3 components:

- title bar
- body
- status bar

Body is used to construct nodes for each level.

Root (Depth 0) is skipped due to lack of data.  We start with Level 1 data-entry.


Direct Graph components
===
A valid device is a non-eliminated network interface device. Prior use of a device name gets eliminated from future offering/usage.

A node is either a valid device or a zone name.

Displayed non-leaf nodes are static and cannot be changed.

Data entry only occurs on leaf-node.


Miller-Columns
---

Nodes are defined on a per-line basis.

Miller-Columns is the viewing of a node across level(s) (of a direct graph) on a single line. A single line contains columns (levels) showing a path to its leaf-node. A leaf-node is last column having the device/zone node.

Much like a filespec, it shows the full directory (path, non-leaf nodes) to its file (leaf-node, content), per line.

At level 0, user defines all the zones and devices. A line per node.

Miller-Columns, Nesting variant
---

My nesting variant of Miller-Columns involved displaying full path of its direct graph to the end-nodes; as  the next screen goes deeper a level, an extra column is displayed showing its newly-created parent-connecting non-leaf node.

For a screen/body, One column is added for each direct-graph node level.

A separate screen is created for each level, each next one screen having one more column (level) than the previous.

At level 1, each line shows the user-defined zones and devices. User adds zero or more level 2 nodes having a device/zone.

At level 2, each line shows the nodes of both level 0 and 1.  User adds zero or more level 3 nodes having a device/zone.

For each level, an additional column is added.

Per-Level Construction
---
All 
How the 3 stages work together: labeling columns by their depth, rather than their node.

For example:

| Column heading | Contents
| --- | --- |
| Root (Depth 0) | Root nodes
| Level 1 | Direct successors
| Level 2 | Successors of selected Level 1 node
| Level 3 | Successors of selected Level 2 node

Each UX page (body), increases a column to reflect its level(s).

- 1st stage UX - defines the level 1
- 2nd stage UX - defines the level 2
- 3rd stage UX - defines the level 3

Multiple screens enables creation of each specific level of a direct graph. This is called the Miller-Columns.

Nesting of Miller-Columns within a Miller-Columns allows deeper level of node definitions.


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
