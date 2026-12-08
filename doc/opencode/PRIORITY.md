# PRIORITY

Priority reference for nftables base chains. `doc/human/DESIGN-prioritization.md` is for **compiler-stage processing** (how mensa uses this); this file is the **reference data + validator**.

Implementation: `src/tui/priority-validator.py`. 

## Base chain = family + type + hook + priority
nftables ordering: `<family>, <chain-type>, <hook>, <priority_name>, <pre|post>, <protocol>, <port>`. 

**Valid kernel combinations** (`VALID_BASE_CHAIN_COMBINATIONS`):
- `ip`,`ip6`: `filter` prerouting/input/forward/output/postrouting; `nat` prerouting/input/output/postrouting; `route` output.
- `inet`: `filter` prerouting/input/forward/output/postrouting/**ingress**; `nat` prerouting/input/output/postrouting; `route` output.
- `bridge`: `filter` prerouting/input/forward/output/postrouting.
- `arp`: `filter` input/output.
- `netdev`: `filter` **ingress**/**egress**.
- `route` chain type only `output`; `nat` not on `forward`/`ingress`(non-inet); etc.

**Any integer priority is valid** for a valid base chain (`is_valid_priority`); recognition/recommendation are separate. 

## Validation levels (`PriorityStatus` / `validate_priority`)
1. **INVALID** — invalid base chain or non-int priority.
2. **VALID** — valid base chain + integer.
3. **RECOGNIZED** — matches a standard priority keyword (`is_recognized_priority`, `get_standard_priority_keywords`).
4. **RECOMMENDED** — foreign components commonly use it (`is_recommended_priority`, `get_foreign_priority_references`, `describe_priority`; `doc/opencode/COEXISTANCE.md`).

## Standard priority names
**nftables shortcuts** (`STANDARD_PRIORITY_REFERENCES`, `STANDARD_PRIORITY_NAMES`, `LINUX_PRIORITY_NAMES`, `get_priority_name`). Number is what nft renders as a name. `priority filter ± N`, `dstnat + N`, … (`filter±N`); `name ± offset`. 

| name | number | typical context |
|---|---|---|
| `raw` | -300 | prerouting (raw); netdev ingress |
| `mangle` | -150 | prerouting; etc |
| `dstnat` | -100 | `nat` prerouting; bridge prerouting |
| `filter` | 0 | input/forward/output; `nat`/`route` `filter` |
| `security` | 50 | postrouting (security); SELinux-adjacent |
| `srcnat` | 100 | `nat` postrouting; bridge postrouting 300 variant… |
| `out` | 300 | bridge output `out`; … |
| `conntrack` | -200 | connection tracking |
| `SELinux first` | -225 | prerouting |
| `SELinux last` | 225 | postrouting |
| `conntrack helper` | 300 | postrouting |
| `brnf` | 0 | bridge filtering |
| bridge `dstnat`/`filter`/`srcnat` | -300/-200,200/300 | bridge namespace |

`get_priority_name(family, chain_type, hook, priority, max_offset=10)` → `name` or `name +/- offset`; `format_priority_reference(...)` → `(name(anchor)±offset)`. 

## `src/discovery.py` collected foreign priorities
From `nft list ruleset`. `ExistingNftables.priorities_by_hook`, `occupied_priorities`, `priority_bounds`, `STANDARD_PRIORITY_NAMES`, `KERNEL_PRIORITY_CONSTANTS`, `priority_name_to_number`, `priority_number_to_name`. `masquerade`/SNAT/DNAT. `src/tui/foreign_nftables.py`. 

## mensa superior + pre/post (compiler)
**lower priority number than foreign**; `pre`/`post` **offset 5** (`src/tui/priority-validator.py` + `doc/human/DESIGN-prioritization.md`; mensa = `sysadmin`). `mensa-nftables` never changes foreign nftables; no security-meaning change. 

## Foreign priorities (`FOREIGN_PRIORITY_REFERENCES` / `get_foreign_priorities`)
Sorted distinct per `<family>-<chain_type>-<hook>`. Known Netfilter + **Docker** + **Libvirt** + other-app `filter` 0 + NAT/route 0. `FOREIGN_PRIORITY_REFERENCES` = `PriorityReference` records; a separate `_FOREIGN_PRIORITY_TUPLES` holds plain 4-tuples for `get_foreign_priorities`. `LINUX_PRIORITY_NAMES` (family,anchor,name) provided. (Fixed `priority-validator.py`.)
