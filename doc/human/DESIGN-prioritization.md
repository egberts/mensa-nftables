# Priority

mensa-nftables should **win** over other nftables. The way to win: use a **lower priority number** for its base chains than nearby foreign base chains.

Implementation: `src/tui/priority-validator.py` (reference data, validation, naming); foreign inventory: `src/tui/foreign_nftables.py`.

## Base chain
`<hook>, <chain_type>, <priority>, <policy>[, <device>]`.

Implied and supplied attribute is `<family>`.

`VALID_BASE_CHAIN_COMBINATIONS` / `is_valid_base_chain`:
- `ip`, `ip6`: `filter` prerouting/input/forward/output/postrouting; `nat` prerouting/input/output/postrouting; `route` output.
- `inet`: `filter` prerouting/input/forward/output/postrouting/ingress; `nat` prerouting/input/output/postrouting; `route` output.
- `bridge`: `filter` prerouting/input/forward/output/postrouting.
- `arp`: `filter` input/output.
- `netdev`: `filter` ingress/egress.

Any integer priority is valid for a valid base chain (`is_valid_priority`; `bool` is rejected).

## References
`PriorityReference(owner, families, chain_types, hook, priority, keyword=None, description="")`.
- `STANDARD_PRIORITY_REFERENCES`: standard keywords and documented contexts (`raw`, `mangle`, `dstnat`, `filter`, `security`, `srcnat`, bridge namespace, ARP/NETDEV).
- `FOREIGN_PRIORITY_REFERENCES`: known foreign-component registrations; sysadmin-owned entries excluded.
- `_FOREIGN_PRIORITY_TUPLES`: `(family, chain_type, hook, priority)` for `get_foreign_priorities`.
- `STANDARD_PRIORITY_NAMES`: `(family, chain_type, hook, priority, name)`; `LINUX_PRIORITY_NAMES`: `(family, priority, name)`.

Family sets: `IP_FAMILIES` = ip/ip6/inet; `IP6_FAMILIES` = ip/ip6; `ALL_FAMILIES` = ip/ip6/inet/bridge/arp/netdev.

## Validation
`PriorityStatus`: `INVALID=0`, `VALID=1`, `RECOGNIZED=2`, `RECOMMENDED=3`.

`validate_priority(family, chain_type, hook, priority)`:
1. `INVALID` — invalid base chain or non-integer priority.
2. `RECOMMENDED` — matches `FOREIGN_PRIORITY_REFERENCES` (`is_recommended_priority`, `get_foreign_priority_references`).
3. `RECOGNIZED` — matches a standard keyword (`is_recognized_priority`, `get_standard_priority_keywords`).
4. `VALID` — valid base chain + integer, otherwise unrecognized.

`describe_priority()` → `owner: description or keyword or "priority"` per matching foreign registration.

## Naming
- `get_priority_name(family, chain_type, hook, priority, max_offset=10)` → `name` or `name +/- offset`; `None` when no standard name is within `max_offset`. Nearest anchor wins; ties favor the lower numeric anchor.
- `format_priority_reference(family, priority, max_outside_offset=10)` → `(name(anchor))`, `(name(anchor)±offset)`, or the plain number. Nearest family-wide anchor; ties lower. Outside the outermost anchors the offset limit applies. Non-int `priority` → `TypeError`; bad `max_outside_offset` → `ValueError`.
- `get_foreign_priorities(family, chain_type, hook)` → sorted distinct foreign priorities.

## Foreign nftables
`src/tui/foreign_nftables.py` is read-only: it never modifies foreign nftables (axiom: `mensa-nftables shall not modify foreign SW components' nftables`). `priority`/`prio` are structural keys in mensa JSON configuration (`_STRUCTURAL_KEYS`) and are ignored during own-name extraction. The module covers foreign table/chain inventory, conflict detection, and non-overlapping mensa name generation; conflicts are reported before going further.
