# Python main()

Extensible. 

## Components
**3 major:** **Configuration** · **Discovery** (`src/discovery.py`) · **Compilation Content**.
**2 minor:** **TUI UX** (dialog-style; multi-layered topology; `doc/DESIGN-UX.md`) · **nftables output generator**.

## Extra modules
`src/tui/first_stage.py`, `src/tui/second_stage.py`, `src/tui/third-stage.py`, `src/tui/interfaces.py`, `src/tui/identify.py`, `src/tui/foreign_nftables.py`. `doc/DESIGN-master.md`. **Read-only; nothing modified.**

## Basic flow

First program
- Assumptions
  - 14 known 3-tuples identified
    - construct template for mensa-specific table and chain names
  - all known Linux devices identified
  - Known system (built-in) priority names
- Discovery of foreign network interface devices and their various types
- Determine available (non-conflicting) table/chain names for mensa to use.
- What topology end-user wants (UX stages)
- Directed graph of zones/devices, having topology, subtopology, assignments, interfaces, and relationships.
- Compiler
  - Existing ruleset sizing and chain structures (entirely base chains)
  - Device optimization, interface matching
  - Zone optimization and redundancy
  - Select between individual rules, maps, and vmaps.
  - Reduce unnecessary jump and goto operations.
  - Determine which interfaces are needed by each ruleset.
  - Reduce repeated interface matching.
  - Minimize the number of regular chains.
  - Merge or eliminate redundant zones.
  - Use user-defined device labels when generating chain names.
  - Dead base chains, elimination of
  - Priority management
    - Surrounding foreign base chains
      - "Wrapper" priority of mensa "pre"/"post" hooks around foreign chains.
- Ruleset generation

Second program

- traffic-aware ruleset ordering

## JSON files

| Representation | Purpose
| --- | --- |
| Original directed graph | Preserves user intent and topology
| Optimized compiler graph | Represents the simplified nftables implementation

Multiple JSON files ensures better unit testing of each steps/stages.


## Sketch
```python
interfaces = discover_interfaces()          # src/discovery.py
configuration = assign_interfaces(interfaces)  # TUI stage-1 (+2/3)
if configuration is None:
    return 1
network_config.set_interfaces(configuration["interfaces"])
# ... directed_graph saved as JSON
```
