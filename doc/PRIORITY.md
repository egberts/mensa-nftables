Priority principle:

    default DENY, 
    with sysadmin-controlled early ingress rejection and final egress rejection.

first opportunity to reject and,
final opportunity to reject.
Those are two different security properties,

* INPUT: Sysadmin goes first. An administrative drop prevents Docker and Libvirt from processing the packet at that hook.
* OUTPUT: Sysadmin goes last. An administrative drop prevents the packet from proceeding beyond that hook.

## Family-spec ordering invariant (`family`)

`family` = nftables `family`. (`family_spec` is the upstream nftables **bison** token name for this; we say `family`.) Lower numeric `priority` runs first; **`drop` in an earlier
base chain wins; `accept` does not stop later base chains.** The ordering is **directional** —
it gives sysadmin the **last say** on filtering — and applies per hook and chain-type mechanism
(`filter`, `nat`, `route`, …):

**INBOUND** — `ingress`, `prerouting`, `input`, `forward`:

    **`inet` < `ip6` < `ip`**     (lower number runs first)

`inet` family first, `ip6` second, **`ip` family last / dropped last** (`ip` has the
highest number). Sysadmin-early + `ip` last => first opportunity to reject.

**OUTBOUND** — `output`, `postrouting`, `egress`:

    **`ip` < `ip6` < `inet`**     (lower number runs first)

`ip` family first, `ip6` second, **`inet` family last / dropped last** (`inet` has the
highest number). Sysadmin-late + `inet` last => final opportunity to reject.

(All `family` = nftables `family`; see `tools/template-rules.rule.header.template`,
"Priority (ALL family)".) `bridge`, `netdev`, and `arp` use their own separate priority
namespaces and are ordered independently of the `inet`/`ip6`/`ip` triple. (`egress` is `netdev`.)

This refines the asymmetric stance above: **at input, `inet` first, `ip6`, `ip` last; at output,
`ip` first, `ip6`, `inet` last** — combined with `INPUT` sysadmin-early / `OUTPUT` sysadmin-late
you still get first opportunity to reject (input) and final opportunity to reject (output), and
sysadmin retains the last say on filtering.

Combining both the overall authoritative stance and inbound `inet`/`ip6`/`ip` vs. outbound
`ip`/`ip6`/`inet`, we get this sysadmin nftables:

# Netfilter Hook Priority Reference

## 1. Priority table

| **Priority** | **Hook**                 | **Owner**          | **Family**                 | **Chain type**                                      | **Type / reference**      |
| ------------ | ------------------------ | ------------------ | -------------------------- | --------------------------------------------------- | ------------------------- |
| -460         | input                    | Sysadmin           | inet, ip6, ip              | `filter`                                            | pre-defrag(-450)-10       |
| -410         | input                    | Sysadmin           | inet, ip6, ip              | `filter`                                            | pre-conntrack(-400)-10    |
| -311         | ingress                  | Sysadmin           | netdev                     | `filter`                                            | raw (-300) - 11           |
| -310         | ingress                  | Sysadmin           | inet                       | `filter`                                            | raw (-300) - 10           |
| -310         | prerouting               | Sysadmin           | bridge                     | `filter`                                            | dstnat (-300) - 10        |
| -300         | prerouting               | Netfilter          | bridge                     | `filter`                                            | dstnat                    |
| -300         | prerouting               | Docker             | ip, ip6                    | `filter`                                            | raw (where registered)    |
| -225         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`                                            | SELinux first             |
| -210         | prerouting               | Sysadmin           | bridge                     | `filter`                                            | filter (-200) - 10        |
| -210         | prerouting               | Sysadmin           | inet                       | `filter`                                            | conntrack (-200) - 10     |
| -209         | prerouting               | Sysadmin           | ip6                        | `filter`                                            | conntrack (-200) - 9      |
| -208         | prerouting               | Sysadmin           | ip                         | `filter`                                            | conntrack (-200) - 8      |
| -200         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`                                            | conntrack                 |
| -160         | prerouting               | Sysadmin           | inet                       | `filter`, `nat`                                     | mangle (-150) - 10        |
| -159         | prerouting               | Sysadmin           | ip6                        | `filter`, `nat`                                     | mangle (-150) - 9         |
| -158         | prerouting               | Sysadmin           | ip                         | `filter`, `nat`                                     | mangle (-150) - 8         |
| -150         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`, `nat`                                     | mangle                    |
| -110         | prerouting               | Sysadmin           | inet                       | `filter`, `nat`                                     | dstnat (-100) - 10        |
| -109         | prerouting               | Sysadmin           | ip6                        | `filter`, `nat`                                     | dstnat (-100) - 9         |
| -108         | prerouting               | Sysadmin           | ip                         | `filter`, `nat`                                     | dstnat (-100) - 8         |
| -100         | prerouting               | Docker / Libvirt   | ip, ip6                    | `filter`, `nat`                                     | dstnat (where registered) |
| -10          | input                    | Sysadmin           | inet                       | `filter`, `nat`                                     | filter - 10               |
| -9           | input                    | Sysadmin           | ip6                        | `filter`; `nat`                                     | filter (0) - 9            |
| -8           | input                    | Sysadmin           | ip                         | `filter`; `nat`                                     | filter (0) - 8            |
| -5           | input                    | Sysadmin           | bridge                     | `filter`                                            | filter (0) - 5            |
| -5           | input                    | Sysadmin           | arp                        | `filter`                                            | filter (0) - 5            |
| -3           | forward                  | Sysadmin           | inet                       | `filter`                                            | filter(0) - 3             |
| -2           | forward                  | Sysadmin           | ip6                        | `filter`                                            | filter(0)-2               |
| -1           | forward                  | Sysadmin           | ip                         | `filter`                                            | filter(0)-1               |
| 0            | input / forward / output | 3rd party components | Varies                     | `filter`; `nat` (IP families, input/output); `route` (IP families, output) | filter |
| +5           | output                   | Sysadmin           | ip6                        | `filter`; `nat`, `route` (ip, ip6, inet only)       | filter (0) + 5            |
| +5           | output                   | Sysadmin           | bridge                     | `filter`                                            | filter (0) + 5            |
| +5           | output                   | Sysadmin           | arp                        | `filter`                                            | filter (0) + 5            |
| +8           | output                   | Sysadmin           | ip                         | `filter`; `nat`, `route` (ip, ip6, inet only)       | filter (0) + 8            |
| +9           | output                   | Sysadmin           | ip6                        | `filter`; `nat`, `route` (ip, ip6, inet only)       | filter (0) + 9            |
| +10          | output                   | Sysadmin           | inet                       | `filter`; `nat`, `route` (ip, ip6, inet only)       | filter (0) + 10           |
| +50          | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | security                  |
| +58          | postrouting              | Sysadmin           | ip                         | `filter`, `nat`                                     | security (50) + 8         |
| +59          | postrouting              | Sysadmin           | ip6                        | `filter`, `nat`                                     | security (50) + 9         |
| +60          | postrouting              | Sysadmin           | inet                       | `filter`, `nat`                                     | security (50) + 10        |
| +100         | output                   | Netfilter          | bridge                     | `filter`                                            | out                       |
| +100         | postrouting              | Docker / Libvirt   | ip, ip6                    | `filter`, `nat`                                     | srcnat (where registered) |
| +108         | postrouting              | Sysadmin           | ip                         | `filter`, `nat`                                     | srcnat (100) + 8          |
| +109         | postrouting              | Sysadmin           | ip6                        | `filter`, `nat`                                     | srcnat (100) + 9          |
| +110         | postrouting              | Sysadmin           | inet                       | `filter`, `nat`                                     | srcnat (100) + 10         |
| +110         | output                   | Sysadmin           | bridge                     | `filter`                                            | out (100) + 10            |
| +200         | postrouting              | Sysadmin           | bridge                     | `filter`                                            | filter                    |
| +205         | postrouting              | Sysadmin           | ip                         | `filter`, `nat`                                     | numeric priority          |
| +206         | postrouting              | Sysadmin           | ip6                        | `filter`, `nat`                                     | numeric priority          |
| +207         | postrouting              | Sysadmin           | inet                       | `filter`, `nat`                                     | numeric priority          |
| +225         | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | SELinux last              |
| +300         | postrouting              | Netfilter          | bridge                     | `filter`                                            | srcnat                    |
| +300         | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | conntrack helper          |
| +305         | egress                   | Sysadmin           | netdev                     | `filter`                                            | numeric priority          |
| +310         | egress                   | Sysadmin           | netdev                     | `filter`                                            | numeric priority          |
| +310         | postrouting              | Sysadmin           | bridge                     | `filter`                                            | srcnat (300) + 10         |


## 2. Standard priority reference

### IP, IPv6 and INET families

| **Priority** | **Hook**                 | **Owner**          | **Family**                 | **Chain type**                                      | **Type / reference**      |
| ------------ | ------------------------ | ------------------ | -------------------------- | --------------------------------------------------- | ------------------------- |
| -300         | prerouting               | Netfilter          | bridge                     | `filter`                                            | dstnat                    |
| -225         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`                                            | SELinux first             |
| -200         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`                                            | conntrack                 |
| -150         | prerouting               | Netfilter          | inet, ip6, ip              | `filter`, `nat`                                     | mangle                    |
| -100         | prerouting               | Docker / Libvirt   | ip, ip6                    | `filter`, `nat`                                     | dstnat (where registered) |
| 0            | input / forward / output | Other applications | Varies                     | `filter`; `nat` (IP families, input/output); `route` (IP families, output) | filter |
| +50          | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | security                  |
| +100         | output                   | Netfilter          | bridge                     | `filter`                                            | out                       |
| +100         | postrouting              | Docker / Libvirt   | ip, ip6                    | `filter`, `nat`                                     | srcnat (where registered) |
| +225         | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | SELinux last              |
| +300         | postrouting              | Netfilter          | bridge                     | `filter`                                            | srcnat                    |
| +300         | postrouting              | Netfilter          | ip, ip6, inet              | `filter`, `nat`                                     | conntrack helper          |


### Bridge family

| Priority | Name | Purpose |
|---:|---|---|
| -300 | dstnat | Destination NAT |
| -200 | filter | Bridge filtering |
| 0 | brnf | Bridge netfilter processing |
| +100 | out | Bridge output |
| +200 | filter | Bridge filtering |
| +300 | srcnat | Source NAT |

### Netdev family

| Priority | Name | Purpose |
|---:|---|---|
| 0 | filter | Interface-level filtering |

## 3. Sysadmin priority convention

The administrative firewall uses asymmetric placement to establish early ingress rejection and final egress rejection.

This table is a copy of `##1. Priority table`, **Sysadmin rows only** (all non-sysadmin entries
— Netfilter, Docker, Libvirt, Other applications, `docker0`/`DOCKER` — removed); priorities match
`##1`. Ordering per hook/family follows `family`: **INBOUND `inet` < `ip6` < `ip`**; **OUTBOUND
`ip` < `ip6` < `inet`**. **INPUT sysadmin-first / OUTPUT sysadmin-last.**

| **Priority** | **Hook**   | **Family**  | **Chain type**             | **Type / reference**  | **Relative position** |
| ------------ | ---------- | ----------- | -------------------------- | --------------------- | --------------------- |
| -311         | ingress    | netdev      | `filter`                   | raw (-300) - 11       | Early                 |
| -310         | ingress    | inet        | `filter`                   | raw (-300) - 10       | Early                 |
| -310         | prerouting | bridge      | `filter`                   | dstnat (-300) - 10    | Early                 |
| -210         | prerouting | bridge      | `filter`                   | filter (-200) - 10    | Early                 |
| -210         | prerouting | inet        | `filter`                   | conntrack (-200) - 10 | Early                 |
| -209         | prerouting | ip6         | `filter`                   | conntrack (-200) - 9  | Early                 |
| -208         | prerouting | ip          | `filter`                   | conntrack (-200) - 8  | Early                 |
| -160         | prerouting | inet        | `filter`, `nat`            | mangle (-150) - 10    | Early                 |
| -159         | prerouting | ip6         | `filter`, `nat`            | mangle (-150) - 9     | Early                 |
| -158         | prerouting | ip          | `filter`, `nat`            | mangle (-150) - 8     | Early                 |
| -110         | prerouting | inet        | `filter`, `nat`            | dstnat (-100) - 10    | Early                 |
| -109         | prerouting | ip6         | `filter`, `nat`            | dstnat (-100) - 9     | Early                 |
| -108         | prerouting | ip          | `filter`, `nat`            | dstnat (-100) - 8     | Early                 |
| -10          | input      | inet        | `filter`, `nat`            | filter - 10           | First                 |
| -9           | input      | ip6         | `filter`; `nat`            | filter (0) - 9        | First                 |
| -8           | input      | ip          | `filter`; `nat`            | filter (0) - 8        | First                 |
| -5           | input      | bridge      | `filter`                   | filter (0) - 5        | First                 |
| -5           | input      | arp         | `filter`                   | filter (0) - 5        | First                 |
| -3           | forward    | inet        | `filter`                   | filter(0) - 3         | First                 |
| -2           | forward    | ip6         | `filter`                   | filter(0)-2           | First                 |
| -1           | forward    | ip          | `filter`                   | filter(0)-1           | First                 |
| +5           | output     | ip6         | `filter`; `nat`, `route`   | filter (0) + 5        | Last                  |
| +5           | output     | bridge      | `filter`                   | filter (0) + 5        | Last                  |
| +5           | output     | arp         | `filter`                   | filter (0) + 5        | Last                  |
| +8           | output     | ip          | `filter`; `nat`, `route`   | filter (0) + 8        | Last                  |
| +9           | output     | ip6         | `filter`; `nat`, `route`   | filter (0) + 9        | Last                  |
| +10          | output     | inet        | `filter`; `nat`, `route`   | filter (0) + 10       | Last                  |
| +58          | postrouting| ip          | `filter`, `nat`            | security (50) + 8     | Late                  |
| +59          | postrouting| ip6         | `filter`, `nat`            | security (50) + 9     | Late                  |
| +60          | postrouting| inet        | `filter`, `nat`            | security (50) + 10    | Late                  |
| +108         | postrouting| ip          | `filter`, `nat`            | srcnat (100) + 8      | Late                  |
| +109         | postrouting| ip6         | `filter`, `nat`            | srcnat (100) + 9      | Late                  |
| +110         | postrouting| inet        | `filter`, `nat`            | srcnat (100) + 10     | Late                  |
| +110         | output     | bridge      | `filter`                   | out (100) + 10        | Last                  |
| +200         | postrouting| bridge      | `filter`                   | filter                | Late                  |
| +205         | postrouting| ip          | `filter`, `nat`            | numeric priority      | Late                  |
| +206         | postrouting| ip6         | `filter`, `nat`            | numeric priority      | Late                  |
| +207         | postrouting| inet        | `filter`, `nat`            | numeric priority      | Late                  |
| +305         | egress     | netdev      | `filter`                   | numeric priority      | Late                  |
| +310         | egress     | netdev      | `filter`                   | numeric priority      | Late                  |
| +310         | postrouting| bridge      | `filter`                   | srcnat (300) + 10     | Late                  |

### Intended INPUT ordering

| Owner | Priority |
|---|---:|
| Sysadmin | -1 |
| Libvirt | 0 |
| Docker | 0 |

### Intended OUTPUT ordering

| Owner | Priority |
|---|---:|
| Libvirt | 0 |
| Docker | 0 |
| Sysadmin | +1 |

**Verdict semantics:**

- `accept`: Terminates evaluation of the current base chain; subsequent base chains can still evaluate the packet.
- `drop`: Immediately terminates packet processing.
- `reject`: Terminates packet processing and generates an appropriate rejection response.

## 4. Family and hook compatibility

| Family | ingress | prerouting | input | forward | output | postrouting | egress |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `ip` | No | Yes | Yes | Yes | Yes | Yes | No |
| `ip6` | No | Yes | Yes | Yes | Yes | Yes | No |
| `inet` | Yes* | Yes | Yes | Yes | Yes | Yes | No |
| `bridge` | No | Yes | Yes | Yes | Yes | Yes | No |
| `arp` | No | No | Yes | No | Yes | No | No |
| `netdev` | Yes | No | No | No | No | No | Yes** |

\* Linux 5.10 and later.

\** Linux 5.16 and later.

## 5. Important implementation notes

- Numeric priority determines execution order. Lower values execute first.
- Equal priorities do not guarantee ordering between base chains.
- An `accept` verdict does not override a subsequent base-chain `drop`.
- A `drop` verdict prevents subsequent base chains at that hook from processing the packet.
- `mangle`, `dstnat`, `srcnat`, and `filter` are priority names, not nftables chain types.
- `filter` is a chain type; `nat` is another chain type.
- `inet` supports shared IPv4/IPv6 processing.
- `bridge` has its own priority namespace.
- `netdev` supports ingress and egress processing.
- `inet` ingress requires Linux 5.10 or later.
- `netdev` egress requires Linux 5.16 or later.
- Docker and Libvirt registrations must be verified against the installed firewall backend and software version.
- `postrouting` and `egress` are distinct hooks. Egress is not a substitute for postrouting.

## 6. References

- [nftables Wiki — Netfilter hooks](https://wiki.nftables.org/wiki-nftables/index.php/Netfilter_hooks)
- [nftables Wiki — Families](https://wiki.nftables.org/wiki-nftables/index.php/Nftables_families)
- [Debian nftables(8) manual](https://manpages.debian.org/trixie/nftables/nft.8.en.html)
- [Docker — Firewall with nftables](https://docs.docker.com/engine/network/firewall-nftables/)
- [Libvirt — Firewall and network filtering](https://libvirt.org/firewall.html)

**Editorial note:** This is a working design reference, not a verified inventory of registrations on the running host. The SELinux, connection-tracking helper, bridge, and vendor-owned entries should be checked against the applicable kernel and actual registrations before being treated as authoritative.

TODO: It is possible to have a dual-FORWARD (separate pre-forward/post-forward) here.

