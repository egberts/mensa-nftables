# Master document list

OpenCode cannot modify any files within the `doc/human` directory, BUT
OpenCode can modify only under `doc/opencode` subdirectory.

- `doc/DESIGN-terminology.md` - Terminology, definitions
- `doc/DESIGN-axioms.md` - Axioms of mensa-nftables

## Core / discovery
- `doc/DESIGN-master.md`
- `doc/DESIGN-main.md`
- `doc/DESIGN-old.md`
- `doc/SUBSYSTEM-Discovery.md` — Discovery; `src/discovery.py`
- `doc/DESIGN-interfaces.md` — stacked interfaces; `topology`/`traversal`; `bridge fdb list`; `identify.py`
- `doc/DESIGN-prioritization.md`
- `doc/PRIORITY.md`

## Co-existence / foreign nftables
- `doc/COEXISTANCE.md`
- `doc/DESIGN-foreign-nftables.md`
- `src/tui/foreign_nftables.py`, `src/tui/netfilter_ownership.py`

## Flow / UX / TUI
- `doc/DESIGN-FLOW.md`
- `doc/DESIGN-UX.md`
- `doc/DESIGN-UX-layouts.md`
- `doc/DESIGN-key-map.md`
- `doc/DESIGN-TUI.md` (1st stage; `src/tui/first_stage.py`)
- `doc/DESIGN-TUI-2nd-stage.md` (2nd; `src/tui/second_stage.py`)
- `doc/DESIGN-TUI-3rd-stage.md` (3rd; `src/tui/third-stage.py`)

## Sources
`src/discovery.py`, `src/tui/{first_stage,second_stage,third-stage,interfaces,identify,foreign_nftables}.py`.

---

# Latest

## `src/discovery.py` (Discovery; read-only)
Interfaces, addresses, routes, bridges, virtualization (LXC/Libvirt/Docker), existing nftables tables+chains. Nothing modified; `nft list ruleset` read-only; honest errors.
- **`upper`/`lower`/`stackable`,`stacked`,`is_upper_device`,`upper_devices`,`lower_devices`**; `lower_*`/`upper_*`; `master`/`slaves`; **ifindex refs**; **`bridge fdb list`→`upper→{lower}` remap**. **`stackable` interfaces-only, NOT zones.**
- **`topology`,`traversal`,`topology_relationship`,`traversal_direction`.** `INTERFACE_TOPOLOGY` seed table: Bridge/Bond `many-lower→one-upper` bidirectional; VLAN/MACVLAN `lower→upper` bidirectional; TAP/TUN `lower↔upper` primarily-permissive-policy-dependent; VXLAN `underlay↔overlay` bidirectional-encapsulated.

## `src/tui/identify.py`
**device pare-down** `stackable_with`/`eligible_devices`. `virbr1`→`vnet7`, NOT `virbr0/2`; `docker0` NOT `br-*`; same-kind; **same foreign (`docker`→`docker`,`libvirt`→`libvirt`)**; actual `lower`→`upper`; `vnetN`↔`virbrN`; `bridge fdb list`; non-eliminated; unstackable→empty; radio still toggles.

## TUI (1st→2nd→3rd `src/tui/third-stage.py run_all_stages`)
stage-1→stage-2 topology; stage-1+stage-2→stage-3 topology + subtopology(=4th-col); **3-col / 4-col / 5-col**; unlabeled radios; `Mensa Nftables*`; no key=/CSV; `name (zone)`; assignment mgmt; separator; `src/tui/identify.py`. **menuconfig; `doc/DESIGN-key-map.md`.**
- **no rediscovery; reuse elimination; track col-1; no intermediate JSON; `stackable` interfaces-only.**
- **save directed graph** `directed_graph`/`directed_graph_tree`. 

## `src/tui/foreign_nftables.py`
no foreign modification; superior lower priority; no overlap + auto-gen; `nft list ruleset`; known/installed/active; controller/config; well-known; priorities; masquerade/SNAT/DNAT; **conflict-first.** `doc/DESIGN-foreign-nftables.md`,`doc/COEXISTANCE.md`.

## `doc/DESIGN-key-map.md` (menuconfig)
