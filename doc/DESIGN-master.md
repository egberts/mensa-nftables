# Master document list

OpenCode cannot modify any files within the `doc/human` directory, BUT
OpenCode can modify only under `doc/opencode` subdirectory.

## Definitions
- `doc/DESIGN-terminology.md` — all terminology and definitions
- `doc/DESIGN-axioms.md` — axioms of mensa-nftables

## Index
- `doc/DESIGN-master.md` — this index
- `doc/human/` — human-authored design documents (read-only to OpenCode)
  - `doc/human/DESIGN.md`
  - `doc/human/DESIGN-main.md`
  - `doc/human/DESIGN-FLOW.md`
  - `doc/human/DESIGN-UX.md`
  - `doc/human/DESIGN-compiler.md`
  - `doc/human/DESIGN-compiler-optimization.md`
  - `doc/human/DESIGN-compiler-optimizer.md`
  - `doc/human/DESIGN-compiler-reprioritization.md`
  - `doc/human/DESIGN-optimizer-dead-chain.md`
  - `doc/human/DESIGN-prioritization.md`
- `doc/opencode/` — OpenCode-maintained design documents
  - `doc/opencode/COEXISTANCE.md`
  - `doc/opencode/DESIGN-foreign-nftables.md`
  - `doc/opencode/DESIGN-interfaces.md` — stacked interfaces; interface `topology`/`traversal`; `bridge fdb list`; `identify.py`
  - `doc/opencode/DESIGN-key-map.md`
  - `doc/opencode/DESIGN-old.md`
  - `doc/opencode/DESIGN-TUI.md` (stage 1; `src/tui/first_stage.py`)
  - `doc/opencode/DESIGN-TUI-2nd-stage.md` (stage 2; `src/tui/second_stage.py`)
  - `doc/opencode/DESIGN-TUI-3rd-stage.md` (stage 3; `src/tui/third-stage.py`)
  - `doc/opencode/DESIGN-UX-layouts.md`
  - `doc/opencode/PRIORITY.md`
  - `doc/opencode/SUBSYSTEM-Discovery.md` — Discovery; `src/discovery.py`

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
stage-1→stage-2 level-1→level-2; stage-1+stage-2→stage-3 level-1 + level-2(=4th-col); **3-col / 4-col / 5-col**; unlabeled radios; `Mensa Nftables*`; no key=/CSV; `name (zone)`; assignment mgmt; separator; `src/tui/identify.py`. **menuconfig; `doc/opencode/DESIGN-key-map.md`.**
- **no rediscovery; reuse elimination; track col-1; no intermediate JSON; `stackable` interfaces-only.**
- **save directed graph** `directed_graph`/`directed_graph_tree`. 

## `src/tui/foreign_nftables.py`
no foreign modification; superior lower priority; no overlap + auto-gen; `nft list ruleset`; known/installed/active; controller/config; well-known; priorities; masquerade/SNAT/DNAT; **conflict-first.** `doc/opencode/DESIGN-foreign-nftables.md`,`doc/opencode/COEXISTANCE.md`.

## `doc/opencode/DESIGN-key-map.md` (menuconfig)
