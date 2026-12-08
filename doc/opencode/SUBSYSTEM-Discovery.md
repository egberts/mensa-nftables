# Discovery subsystem

Find facts about the computer. **Read-only.** `src/discovery.py`. Nothing changed. JSON.

## What it finds
- **Interfaces** — every network interface.
- **Addresses** — every address on each interface.
- **Routes** — keep a route table.
- **Bridges** — every bridge port, bridge group, spanning-tree setting.
- **Virtualization** — 
  - **containers**: **LXC, Libvirt, Docker** — known program, running processes, controller state, controller settings; 
  - **network**: all addresses the controller uses/keeps.
- **Co-existence** — earlier nftables setup; find owners by known table/chain names; current **base-chain priorities**; **masquerade / SNAT / DNAT**.

**Not modifying foreign nftables.** (ownership: mensa owns only its own tables.)

## Interface details
`ifindex`, type, status, master, `upper`/`lower`/`stackable`, `topology`,`traversal`, `bridge fdb list`, etc. `doc/opencode/DESIGN-interfaces.md`. 

## API
`discover`, `discover_interfaces`, `discover_addresses`, `discover_routes`, `discover_bridges`, `discover_virtualization`, `discover_existing_nftables`. 
Python. `python3 src/discovery.py`. 
