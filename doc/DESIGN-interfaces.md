# Finding stacked network interfaces

Reads `src/discovery.py` inventory. **Read-only.** `src/tui/interfaces.py`, `src/tui/identify.py`. 

Attributes are **separate** (not either/or):

- **stackable** — can be a **lower** device under another network interface (e.g. `eth0` under a VLAN; `bond0`, `br0`). 
- **stacked** — currently has an **upper** device (e.g. `eth0`,`eth1` under `bond0`).
- **upper device** — currently has ≥1 **lower** device (e.g. `bond0` over `eth0`,`eth1`).

**`stackable` is for network interfaces only, not zones.** Zones can nest, but that's not called `stackable`. 

## Where relationships come from
- `/sys/class/net/<iface>/lower_*` (this is upper); `upper_*` (this is lower); `ip -d link show`.
- **`bridge fdb list`** (`bridge -j fdb list`, read-only): lists **lower→upper** only; we **remap `upper→{lower}`** (a matrix). Exact `vnetN`↔`virbrN`. `bridge fdb list` only; `self` skipped.
- **`ifindex` references, not just names.**

## Topology + which way packets go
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
For a device topology, show only **unused** + **stackable-with-that-device**: `virbr1`→`vnet7`, not `virbr0`/`virbr2`; `docker0` not `br-*`; same kind blocked; same owner software (`docker`→`docker`, `libvirt`→`libvirt`); real `lower`→`upper`. Empty list OK. Radio still works. 

**Adds info to `discovery.py`; creates/changes nothing.**
