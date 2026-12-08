# Finding stacked network interfaces

Reads `src/discovery.py` inventory. **Read-only.** `src/tui/interfaces.py`, `src/tui/identify.py`. 

Definitions of `stackable`, `stacked`, `upper device`, `lower device`, `master`, interface `topology`, `traversal`, and `bridge fdb list`: `doc/DESIGN-terminology.md`.

## Where relationships come from
- `/sys/class/net/<iface>/lower_*` (this is upper); `upper_*` (this is lower); `ip -d link show`.
- **`bridge fdb list`** (`bridge -j fdb list`, read-only): lists **lower→upper** only; we **remap `upper→{lower}`** (a matrix). Exact `vnetN`↔`virbrN`. `bridge fdb list` only; `self` skipped.
- **`ifindex` references, not just names.**

## Interface topology + which way packets go
Each interface has `topology`,`traversal` (+ words). Table `INTERFACE_TOPOLOGY`:

| Interface | Topology | Traversal |
|---|---|---|
| Bridge | Many lower → one upper | Bidirectional |
| Bond | Many lower → one upper | Bidirectional |
| VLAN | Lower → upper | Bidirectional |
| MACVLAN | Lower → upper | Bidirectional |
| TAP | Lower ↔ upper | Usually open, policy can restrict |
| TUN | Lower ↔ upper | Usually open, policy can restrict |
| VXLAN | Underlay ↔ overlay | Bidirectional, wrapped (encapsulated) |

## Device list narrowing (`identify.py`)
For a device's interface topology, show only **unused** + **stackable-with-that-device**: `virbr1`→`vnet7`, not `virbr0`/`virbr2`; `docker0` not `br-*`; same kind blocked; same owner software (`docker`→`docker`, `libvirt`→`libvirt`); real `lower`→`upper`. Empty list OK. Radio still works. 

**Adds info to `discovery.py`; creates/changes nothing.**
