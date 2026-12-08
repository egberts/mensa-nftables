
All definitions are based on Netfilter terminology

## Definitions

* **mensa-nftables** - this software
* **mensa** - an optional qualifier to distinguish between this nftables and foreign nftables. Not including the word 'foreign' implies `mensa`.

# Architecture

* **Program 1** - discovery, UX, compiler, and ruleset generation. Owns correctness; must produce a correct firewall without Program 2.
* **Program 2** - traffic-aware ruleset ordering/optimization over Program 1's output. Owns performance; must preserve Program 1's security semantics.

# Basic building block

* **3-tuple** - family/chain_type/hook
* **4-tuple** - family/chain_type/hook/priority_number

# Foreign software components

* **foreign SW components** - other software who handles nftables.
* **foreign nftables** - other software components' creation of nftables.
* **standard priority name** - standard/Linux names for well-known priorities. Baked into 'nft'/'nftables'.
* **priority name** - well-known priorities, may include additional names commonly used by foreign nftables. (TBD)
* **co-existence** - mensa-nftables maintains a superior ruleset over any foreign SW component's Netfilter ruleset, without modifying that component's nftables.
* **dedicated table owner** - foreign SW component that owns its own named table/namespace (e.g. `inet docker`, `inet lxd`).
* **shared-ruleset consumer** - foreign SW component that shares conventional tables/chains with others.
* **indirect Netfilter user** - foreign SW component that reaches Netfilter through another tool.
* **conflict-first** - report any foreign table/chain/priority conflict before generating mensa names.

# Directed graph and UX levels

The UX terms formerly called `topology` and `subtopology` are now `level-1` and `level-2`; the third stage defines `level-3`. Code identifiers are renamed separately.

* **zone** - a user-definable label for a grouping.
* **device** - a Linux network interface name.
* **node** - a zone or a device.
* **directed graph** (direct graph) - a graph of nodes (zones/devices) plus parent/child edges, built by stages 1-3.
* **level** - all nodes at the same depth in a directed graph.
* **root node** - depth 0; the stage-1 page's parent. Skipped because it has no data; stage 1 starts at level-1.
* **level-1** - the first graph level; the top-level zones/devices created by stage 1. (Old term: `topology`.)
* **level-2** - the second graph level; nodes created by stage 2, each under exactly one level-1. (Old term: `subtopology`.)
* **level-3** - the third graph level; nodes/assignments created by stage 3, each under one level-2.
* **stage 1** - the first UX page; constructs level-1.
* **stage 2** - the second UX page; constructs level-2 under level-1.
* **stage 3** - the third UX page; constructs level-3 under level-2.
* **Miller-Columns** - viewing a node across graph levels on a single line; each column is a level, and the leaf-node is the last column.
* **nesting variant** - each deeper UX stage adds one column/level to the Miller-Columns view.
* **hierarchal graph browser** - a nesting Miller-Columns UX layout for device/zone graphs.
* **leaf-node** - the last column on a line; the only node where data entry occurs.
* **non-leaf node** - a displayed ancestor node; static and not editable.
* **valid device** - a non-eliminated network interface device.
* **discovered** - all devices found before stage 1.
* **remaining** - unused devices.
* **eliminated** - used/taken devices.

# Assignments

* **assignment** - a zone, a device, or neither, attached to a level-2.
* **assignment row** - one row per assignment.
* **additional assignment row** - an extra assignment under the same level-2 group.
* **standalone zone** - a zone with no device.
* **unassigned** - an assignment row with no zone/device; **unassigned level-2** - a level-2 with no assignment.
* **device-only** - a device with no zone.
* **separator row** - a blank line between groups.
* **level-1 group** - a level-1 row plus its level-2 rows/assignments.
* **level-2 group** - a level-2 row plus its assignment rows.
* **level-2 row** - a stage-2 row; also holds the first assignment.

# Interface stacking

* **stackable** - a network interface that can be a lower device under another network interface (e.g. `eth0` under a VLAN; `bond0`, `br0`). Interfaces only, not zones.
* **stacked** - currently has an upper device (e.g. `eth0`, `eth1` under `bond0`).
* **upper device** - currently has at least one lower device (e.g. `bond0` over `eth0`, `eth1`).
* **lower device** - a device that sits under an upper device.
* **master** - the upper device reported by the kernel/netlink (`slaves` are its lower devices).
* **interface topology** - the `topology` attribute of a network interface: the shape/direction of its stacking relationship (`many-lower→one-upper`, `lower→upper`, `lower↔upper`, `underlay↔overlay`). This is not the directed graph or the level-N UX terms.
* **traversal** - the packet direction for an interface topology: bidirectional, `lower→upper`, `lower↔upper`, or `underlay↔overlay` encapsulated.
* **bridge fdb list** - read-only `lower→upper` bridge associations; mensa remaps them to `upper→{lower}`.
* **`INTERFACE_TOPOLOGY`** - the seed table mapping interface kinds (bridge/bond/VLAN/MACVLAN/TAP/TUN/VXLAN) to interface topology and traversal.

# Compiler / optimizer

* **compiler** - reads the directed graph and existing nftables environment, optimizes zones/devices/rules/chains/priorities, and generates the nftables configuration.
* **optimizer** - second pass over the generated ruleset (files, `include`s, rule order); may improve performance but must preserve security semantics.
* **priority wrapper** - the mensa base chains placed before (`pre`) and after (`post`) foreign base chains.
* **priority offset** - numeric offset from a foreign priority used to place the `pre`/`post` wrappers.
* **dead chain** - a leaf node of the directed graph with zero rules, or with rules that conflict with an ancestor (device name, IP subnet, or protocol identifier).
* **dead chain detector** - optimization-stage traversal from root to leaf that identifies dead chains. It does not belong in the UX, compiler, or performance stages.

# Netfilter / nftables layer

* **chain** - Netfilter nftables chain, basic building blocks of nftables.
* **base chain** - Netfilter nftables chain that have a hook/priority/policy[/device].
* **regular chain** - Netfilter nftables chain that DO NOT have a hook/priority/policy[/device].
* **family** — the nftables `family` value. Values: `ip`, `ip6`, `inet`,
  `arp`, `bridge`, `netdev`. `ip` != `ip6`. Each family has its own priority
  space. Ordering: inbound `inet` < `ip6` < `ip`. Outbound `ip` < `ip6` <
  `inet`. `bridge`, `netdev`, `arp` order on their own. See
  `doc/opencode/PRIORITY.md`.
  NOTE: `family_spec` is the nftables bison token name. We say **family**.
  (Said once here.)
* **chain type** — `filter`, `nat`, or `route`. Do not reduce into 'type'.
* **hook** (hook name) — `ingress`, `prerouting`, `input`, `forward`,
  `output`, `postrouting`, `egress`. `egress` is `netdev`.
* **hook priority** — base-chain order. Written `_<priority>`. Named
  (`raw`, `mangle`, `dstnat`, `filter`, `security`, `srcnat`, `conntrack`,
  `nat`, `out`, `route`, ...) or numeric. LOWER runs first. `drop` in an
  earlier base chain wins. `accept` does not stop later base chains.
* **priority** - an integer value, or a valid string.
* **priority number** - an integer value (and not a valid string)
* **priority name** - priority names mapped to a specific priority number. (may be a Linux/standard priority name or a foreign priority name)
* **non-standard priority name** - Includes only the industry-standard priority names, not the Linux/standard defined priority names.
* **extended priority name** - Includes both the industry-standard priority names and Linux/standard defined priority names.
* **proto** — protocol-dispatch token. Layer 4. `-tcp`, `-udp`, `-icmp`,
  `-icmpv6`, `-igmp`, ... Added to a branch for protocol dispatch. NOT part
  of the 3-tuple or 4-tuple. A directory name may carry `-<proto>`.
