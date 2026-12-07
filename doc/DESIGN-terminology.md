
All definitions are based on Netfilter terminology

## Definition

* **mensa-nftables** - this software
* **mensa** - an optional qualifier to distinguish between this nftables and foreign nftables. Not including the word 'foreign' implies `mensa`.

# Basic building block

- 3-tuple - family/chain_type/hook
- 4-tuple - family/chain_type/hook/priority_number
- base chain - Netfilter nftables chain that have a hook/priority/policy[/device].

# Foreign Software Components

* **foreign SW components** - other software who handles nftables.
* **foreign nftables** - other software components' creation of nftables.
* **standard priority name** - standard/Linux names for well-known priorities. Baked into 'nft'/'nftables'.
* **priority name** - well-known priorities, may include additional names commonly used by foreign nftables. (TBD)



Topology
-----


* **zone** - an user-definable label for a grouping
* **device** - an Linux network interface name
* **node** - zone or device
* **topology** - a direct graph of nodes containing devices/zones
* **Level** - All nodes at the same depth
* **stage 1** - constructing the level 0 of a direct-graph
* **stage 2** - constructing the level 1 of its direct-graph
* **stage 3** - constructing the level 2 of its direct-graph
* **root node** - a stage 1 UX layout of constructing the first level (0) of a direct-graph.
* **topology** - a stage 2 UX layout of constructing the second level (1) of a direct-graph.
* **subtopology** - a stage 3 UX layout of constructing the third level (2) of a direct-graph.
* **hierarchal graph browser** - a nesting Miller-Columns UX layout for device/zone topology.

Netfilter / nftables layer
--------------------------

* **chain** - Netfilter nftables chain, basic building blocks of nftables.
* **base chain** - Netfilter nftables chain that have a hook/priority/policy[/device].
* **regular chain** - Netfilter nftables chain that DO NOT have a hook/priority/policy[/device].
* **family** — the nftables `family` value. Values: `ip`, `ip6`, `inet`,
  `arp`, `bridge`, `netdev`. `ip` != `ip6`. Each family has its own priority
  space. Ordering: inbound `inet` < `ip6` < `ip`. Outbound `ip` < `ip6` <
  `inet`. `bridge`, `netdev`, `arp` order on their own. See `doc/PRIORITY.md`.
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

