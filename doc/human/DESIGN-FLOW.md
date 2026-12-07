# Order of operations

```
start
   |
Configuration
   |
Discovery         find interfaces, addresses, routes, bridges,
   |              virtualization, nftables; upper/lower/stackable;
   |              topology/traversal; bridge fdb; (read-only)
Discovery Model
   |
Topology          stage-1 -> stage-2 -> stage-3 TUI;
   |              topology groups + subtopologies + assignments;
   |              narrow device lists; saved directed graph
Topology Model
   |
Policy
   |
Policy Model
   |
Priority          find used priorities; pre/post; stay superior;
   |              don't change foreign nftables; don't lose security
Compiler Context
   |
IR (internal form)
   |
nftables output
   |
Validation
```

## Components
`src/discovery.py`; `src/tui/first_stage.py` → `second_stage.py` → `third-stage.py`; `src/tui/identify.py`; `src/tui/foreign_nftables.py`. keys `doc/DESIGN-key-map.md`. 

`interfaces = discover_interfaces()`; `configuration = assign_interfaces(interfaces)`. 
