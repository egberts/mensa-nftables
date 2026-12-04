# PRIORITY (nftables priority reference)

`sysadmin` == `mensa-nftables`. mensa base chains use a **lower priority number** than foreign components to be superior. `pre`/`post` offset ±5. `doc/DESIGN-prioritization.md`.

## Ordering
`<family>, <chain-type>, <hook>, <priority_name>, <pre|post>, <protocol>, <port>`. `<family>-<chain_type>-<hook>`.

## Standard nftables priority names → number
| name | number |
|---|---|
| `raw` | -300 |
| `mangle` | -150 |
| `dstnat` | -100 |
| `filter` | 0 |
| `security` | 50 |
| `srcnat` | 100 |
| `out` | 300 |

Kernel constants (`KERNEL_PRIORITY_CONSTANTS`): `raw-before-defrag -450`, `conntrack-defrag -400`, `conntrack -200`, `selinux-*`, `conntrack-helper 300`, `conntrack-confirm INT_MAX`, `first/last`. `priority filter ± N`, `dstnat + N`, … (`filter±N`).

## Chain types / hooks
- types: `filter`, `nat`, `route`.
- hooks: `prerouting`,`input`,`forward`,`output`,`postrouting`,`ingress`,`egress`. family-dependent.

## Collected foreign priorities
`src/discovery.py` from `nft list ruleset`. `ExistingNftables.priorities_by_hook`, `occupied_priorities`, `priority_bounds`, `STANDARD_PRIORITY_NAMES`, `priority_name_to_number`, `priority_number_to_name`. `masquerade`/SNAT/DNAT. `src/tui/foreign_nftables.py`.
