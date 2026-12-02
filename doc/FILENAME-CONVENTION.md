Filename convention


== Rule filename convention ==
----

Syntax:

    <sequence>-<application>-<transport>-<port>-<direction>-<role>-<verdict>.rule

Example:

    010-ssh-tcp-022-out-rep-accept.rule

Component	Value	Meaning
sequence	010	Administrator-assigned rule ordering
application	ssh	SSH service
transport	tcp	TCP transport protocol
port	022	SSH service port
direction	out	Outbound
role	rep	Server reply
verdict	accept	Accept packet

Condensed templating (as used across `src/`, `archive/`, `src/template-rules/`, `build/`):

    <NNN>-<name>-<proto>-<port>-<dir>-<role>-<verdict>.rule
    <NNN>-<name>.rule
    <NNN>-<name>.chain
    <NNN>-<name>.rule.disable
    <NNN>-<name>.rule.disabled

Where:
* `<NNN>` / `<sequence>` - 3-digit administrator ordering (e.g. `000`,`001`,`005`,`010`,`011`,`015`,`020`,`021`,`030`,`031`,`032`,`040`,`041`,`042`,`043`,`044`,`045`,`050`,`100`,`701`,`900`,`901`,`999`,...); sorted lexicographically; leading-zero padded.
* `<application>` / `<name>` - free-form service/target token (case varies: `ssh`,`http`,`https`,`dns`,`DNS`,`NTP`,`DHCP`,`DHCP6`,`SMTPsubmission`,`IMAPS`,`POP3S`,`IRCS`,`TORbridge`,`TORrelay`,`TORdirectory`,`AlexaSTUN`,`AlexaEchoService*`,`OpenVPN`,`Wireguard`,`LIFX`,`Steam`,`NetBIOS`,`net_talk`,`mDNS`,`uPnP`,`IPP`,`NFS*`,`conntrack`,`traceroute`,`count-*`,`ACCEPT*`,`unknown`,...).
* `<transport>` / `<proto>` - `tcp`, `udp`, `icmp`, `icmpv6`, `igmp`, `all`, `arp`, `inet_proto`, `ether`, ... (note: mislabeled files exist, e.g. a `*tcp*` file containing `udp`, e.g. `900-NetBIOS-tcp-dport139-in-req-DROP.rule` containing `udp dport {139,445}`; filename is not proof of rule body).
* `<port>` - `dport`, `sport`, `dportN`, `sportN`, `dportNNNN`, port-range, or omitted; zero-padded in canonical form `022`,`053`,`080`,`443`,... but free-form in practice (`dport22`,`dport123`,`dport9001`,...).
* `<direction>` / `<dir>` - `in`, `out`, `in-out`, `prerouting`, `out_raw`, `prerouting_raw`, `fwd`, ...; generated comments use `remote-to-local` / `local-to-remote`. Actual generated rules say `in-req`/`in-reply`/`out-req`/`out-reply`.
* `<role>` - `req` (request), `rep`/`reply`, `all`, ... (canonical `rep`; repo uses `reply` too).
* `<verdict>` - `accept`, `drop`, `DROP`, `accept`/`drop` mixed-case, `return`, `notrack`, `counter`, ... (canonical `accept`; repo uses `DROP`, `accept`, `return`, etc.).
* `.rule.header.template` - template header for new `.rule` files.
* `README.rules.md` / `*.rules.md` - per-directory Markdown summary of a rules directory.



File type convention
===

`nft`-loadable policy files (the core convention; indentation rules below apply):

* `.nft` - the standalone `nft` script (`src/nftables.nft`, `src/nft-common.nft`, generated `build/nftables.nft`, generated/live dumps `dry-run-src-nftables-ruleset.nft`, `tests/actual_docker_nat.nft`, `*.nft`; `#!/usr/sbin/nft -f`)
* `.table` - table declaration (`filter-inet.table`, `filter-ip.table`, `filter-ip6.table`, `filter-netdev.table`, `filter-arp.table`, `filter-bridge.table`, `nat-inet.table`, `nat-ip.table`, `nat-ip6.table`, `route-inet.table`, `route-ip.table`, `route-ip6.table`, templated `<filter|nat|route>-<family>.table`)
* `.table_block` - statements for use within a table block (surrounded by curly brace delimiters) (`*.table_block`)
* `.chain` - declaration of a regular chain (`*.chain`, e.g. `100-basic.chain`, `*.NNN-*.chain`)
* `.base_chain` - declaration of a base chain (`*.base_chain`, e.g. `base-*.base_chain`, `binding-device-*.base_chain`, `binding-device-netdev-filter-*.base_chain`, `binding-device-*-ingress.base_chain`)
* `.rule` - rule statements for use within a chain block (`*.rule`)
* `.chain_block` - statements for use within a chain block (`*.chain_block`, e.g. `zone-*.chain_block`, `arp-filter-*.chain_block`, `binding-*.chain_block`)

Non-`nft`-policy file types (also used; not loaded as `nft` rules):

Shell / scripts (most notably `*.sh`):
* `.sh` - `sh`/`bash` helper or build script; executable; `#!/bin/sh` or `#!/bin/bash` shebang. Includes:
  - root: `nft-config.sh`
  - `tools/*.sh`: `address.sh`, `debug.sh`, `dev-setup.sh`, `discovery-report.sh`, `discovery.sh`, `insert-error-files-in-rules.sh`, `interfaces.sh`, `interface-stable.sh`, `mensa-debug-maintainer.sh`, `mensa-kernel-load.sh`, `mensa-list-ruleset.sh`, `mensa-load.sh`, `mensa-strace.sh`, `mensa-test-syntax.sh`, `routing.sh`
  - `tests/*.sh`: `docker_nat_helper.sh`
  - `archive/**/*.sh`: `zone-clone.sh`, `zone-zone-clone.sh`
  - templated `<name>.sh`, `mensa-<name>.sh`, `<name>-report.sh`, `<name>-setup.sh`, `<name>-clone.sh`
* `.sh.snippet` - a shell snippet meant to be sourced, not executed directly (`tests/detect-docker-nat.sh.snippet`, `*.sh.snippet`)
* `.ps1` - PowerShell script (cross-platform packaging, `distro/**`, `*.ps1`)
* `.fish` - `fish` shell script (`*.fish`)
* `.csh` - C-shell script (`*.csh`)

Docs:
* `.md` - Markdown documentation (`README.md`, `README`, `README.rules.md`, `README*`, `DESIGN.md`, `DESIGN-*.md`, `doc/DESIGN.TABLES.EXISTING.md`, `src/DESIGN-TLV.md`, `AGENT.md`, `doc/*.md`, `src/**/README*`, `src/**/DESIGN*`, `MULTIPLE-DEVICES-PARENT-IP-ALSO.md`, per-directory notes, `*.TABLES.EXISTING.md`, `*.nft-config.sh.md`)
* `.nft-config.sh.md` - Markdown doc for `nft-config.sh` (`doc/DESIGN.nft-config.sh.md`)
* `.rules.md` - Markdown summarizing a rules directory (`README.rules.md`, `*.rules.md`)
* `.txt` - plain-text notes/lists (`VALID-FAMILY.txt`, `VALID-FAMILY-TYPE-HOOK-COMBOS.txt`, `VALID-HOOKS.txt`, `VALID-TYPES.txt`, `DIRECTORIES.txt`, `NFT-CONFIG-LIMITATIONS.txt`, `TODO`-style)
* `.xhtml`, `.xhtml.pdf`, `.pdf`, `.xml` - rendered docs/diagrams (`nftables-railroad-chart.xhtml.pdf`, `*.xml`)

Other:
* `.conf` - configuration (`nftables.conf`, `*.conf`)
* `.json` - configuration metadata (`*.json`)
* `.typed` - typed marker/data files (`*.typed`)
* `.py` / `.pyc` - Python helper sources / bytecode under `archive/` tooling (not part of the `nft` ruleset; `*.py`, `*.cpython-313.pyc`)
* `.pem` - key/certificate material (not policy)
* `.cfg`, `.iml`, `.gdbinit`, `.gitignore`, `.snippet`, `.template`, `.rule.header.template`, `.TABLES.EXISTING.md`, `.nft-config.sh.md`
* `.swp` - Vim swap artifact (transient; never loaded; `find ... ! -name '*.swp'`; see `.gitignore`; `*.swp`, e.g. `.base-*.swp`, `.binding-*.swp`, `.*.swp`)
* `Makefile` - `make` driver (`build`, `all`, `help`, ...); `SRC`, `BUILDDIR`, `ZONES`
* `nftables.nft` - top-level consolidated standalone `nft` script (`src/nftables.nft`; generated `build/nftables.nft`); `#!/usr/sbin/nft -f`
* `nft-common.nft` - site-specific `nft` `define`s included by `nftables.nft`
* `nft-config.sh` - the (one-time) `bash` configurator script
* `mensa-*.sh` - mensa tooling (`mensa-load.sh`, `mensa-kernel-load.sh`, `mensa-list-ruleset.sh`, `mensa-test-syntax.sh`, `mensa-debug-maintainer.sh`, `mensa-strace.sh`)
* `dry-run-*.nft` / `dry-run-src-nftables-ruleset.nft` - generated dry-run/live `nft list ruleset` snapshot (`src/dry-run-src-nftables-ruleset.nft`); produced by `tools/mensa-list-ruleset.sh`
* `LICENSE`, `TODO`, `DIRECTORIES.txt`, `NFT-CONFIG-LIMITATIONS.txt`, `.gitignore`, `.gdbinit`, `.iml`, `.pem`, `.json`, `.typed`, `.cfg`
* (no extension) - marker/flag files; `.disabled`/`.disable*` siblings never loaded (see Disabled policy convention). Placeholder/flag files:
  `POINTS_TO_HOOKS_DIR`, `POINTS_TO_ZONES_DIR`, `_CALLED_BY_PARENT_ZONES`, `*_CALLED_BY_PARENT_ZONES`, `DEVICE_GETS_RENAMED`, `ZONE_GETS_RENAMED`, `ZONE_FREE_ZONE`, `RULES_COULD_GO_HERE_BUT_NOT_NOW`, `WHEN_TO_ADD_*`, `WHEN_TO_ADD_devices_DIRECTORY_HERE`, `MULTIPLE-DEVICES-PARENT-IP-ALSO`, `*_GETS_RENAMED`, `POINTS_TO_*`, `DIRECTORIES.txt`, `VALID-*.txt`, `VALID-FAMILY.txt`, `VALID-FAMILY-TYPE-HOOK-COMBOS.txt`, `VALID-HOOKS.txt`, `VALID-TYPES.txt`, `README`, `LICENSE`, `TODO`



== Condensed templating of file names used in this effort ==
----

Notation: `<FAMILY>` ∈ `inet|ip|ip6|arp|bridge|netdev`; `<TYPE>` ∈ `filter|nat|route`; `<HOOK>` ∈ `prerouting|input|forward|output|output_filter|output_raw|output_out|postrouting|ingress|egress` (+ `conntrack`,`dstnat`,`filter`,`mangle`,`raw`,`security`,`srcnat`,`out`,... priority tokens); `<PROTO>` ∈ `tcp|udp|icmp|icmpv6|igmp|all|...`; `<DEVICE>` = interface name (`wlo1`,`lo`,`eno2`,`virbr0`,`virbr1`,`virbr2`,`docker0`,`br-*`,`DEVICE`,`DEVICE_GETS_RENAMED`,`LOOPBACK`,...); `<ZONE>` = `arca|homelan|loopback|red|ZONE|ZONE_GETS_RENAMED|ZONE_FREE_ZONE|CLOSEDNET|...`; `<FAMILY-TYPE>` = `<FAMILY>-<TYPE>`; `<FAMILY-TYPE-HOOK>` = `<FAMILY>-<TYPE>-<HOOK>`; `<DEVICE_INTF_DEV>` etc = `nft` defines from `nft-common.nft`; `<NNN>` = 3-digit sequence; `<name>` = free-form token. Source dirs `src/1-types|types`, `src/2-hooks|hooks`, `src/3-devices|bindings`, `src/template-rules`, `archive`, `build`, `distro`, `doc`, `tools`, `tests`, `src/types`, `src/hooks`, `src/bindings`, `src/bindings/devices`, `src/bindings/devices/DEVICE`, `src/bindings/devices/DEVICE_GETS_RENAMED`, `src/bindings/devices/LOOPBACK`, `src/bindings/devices/DEVICE/rules`, `src/bindings/devices/DEVICE/protocols`, `src/bindings/devices/DEVICE/protocols/rules`, `src/bindings/devices/DEVICE/zones`, `src/bindings/devices/DEVICE/zones/<ZONE>`, `src/bindings/zones`, `src/bindings/zones/<ZONE>`, `src/hooks/hook-<HOOK>`, `src/template-rules` mirror `src/bindings`.

`nft`-policy files (all inside `src/`, `archive/`, `src/template-rules/`, `build/`, `tests/`):

* `nftables.nft`, `nftables.conf`, `nft-common.nft`, `nftables-*.nft`, `dry-run-*.nft`, `dry-run-src-nftables-ruleset.nft`, `*.nft`, `*-nftables-ruleset.nft`
* `<filter|nat|route>-<FAMILY>.table` (`filter-inet.table`,`filter-ip.table`,`filter-ip6.table`,`filter-netdev.table`,`filter-arp.table`,`filter-bridge.table`,`nat-inet.table`,`nat-ip.table`,`nat-ip6.table`,`route-inet.table`,`route-ip.table`,`route-ip6.table`)
* `base-<FAMILY-TYPE-HOOK>[-<PRIORITY>].base_chain` (`base-<FAMILY>-filter-<HOOK>`,`base-<FAMILY>-nat-<HOOK>`,`base-<FAMILY>-route-<HOOK>`,`base-netdev-filter-ingress`,`base-netdev-filter-egress`,`base-<FAMILY>-filter-input_filter`,...; `<PRIORITY>` ∈ `conntrack|dstnat|filter|mangle|raw|security|srcnat|out|prerouting|...`); `base-*.table_block`; `base-inet-filter-ingress.table_block`,`base-netdev-filter-ingress.table_block`,`base-netdev-filter-egress.table_block`; `binding-device-<FAMILY>-filter-ingress.base_chain`,`binding-device-netdev-filter-ingress.base_chain`,`binding-device-netdev-filter-egress.base_chain`,`binding-device-<FAMILY>-filter-ingress.table_block`
* `binding-<...>.table_block`: `binding-device-<DEVICE>-<FAMILY-TYPE-HOOK>.table_block`, `binding-device-<FAMILY-TYPE-HOOK>.table_block`, `binding-<FAMILY-TYPE-HOOK>.table_block`, `binding-zone-<...>.table_block`, `binding-netdev-<...>.table_block`, `binding-arp-<...>.table_block`, `binding-bridge-<...>.table_block`, `binding-inet-<...>.table_block`, `binding-device-*.table_block`, `binding-*.table_block`, `binding-device-<DEVICE>-*.table_block`
* `devices-<FAMILY-TYPE-HOOK>.table_block` (`devices-*-filter-*`,`devices-*-nat-*`,`devices-*-route-*`,`devices-netdev-*`,`devices-arp-*`,`devices-bridge-*`,`devices-inet-*`,`devices-ip-*`,`devices-ip6-*`,`devices-<FAMILY-TYPE-HOOK>.table_block`)
* `subzones-<FAMILY-TYPE-HOOK>.table_block`, `zones-<FAMILY-TYPE-HOOK>.table_block`, `zone-<FAMILY-TYPE-HOOK>.chain_block`, `zone-<...>.chain_block`, `subzone-*`, `subzones-*`, `zones-*`
* `proto-<FAMILY-TYPE-HOOK>-<PROTO>.table_block`, `protocols-<FAMILY-TYPE-HOOK>.table_block`, `protocols-<FAMILY-TYPE-HOOK>-<PROTO>.table_block` (`proto-inet-filter-input-tcp.table_block`,`proto-inet-filter-input-udp.table_block`,`protocols-inet-filter-input.table_block`,`proto-*.table_block`,`protocols-*.table_block`)
* `<FAMILY-TYPE-HOOK>[-<PROTO>][-<name>].rule` (`inet-filter-input-tcp`,`inet-filter-input-udp`,`inet-filter-input-icmp`,`inet-filter-input-igmp`,`inet-filter-output_filter*`,`inet-filter-ingress`,`ip-filter-input*`,`ip6-filter-input*`,`arp-filter-*`,`bridge-filter-*`,`netdev-filter-*`,`*-tcp`,`*-udp`,`*-icmp`,... rule dirs); `<NNN>-<...>.rule`, `<NNN>-<...>.rule.disable`, `<NNN>-<...>.rule.disabled`, `*.chain`, `*.chain.disable`, `*.chain_block`, `*.table_block`, `*.disabled`, `*.disable`
* `<FAMILY-TYPE>` chains/tables `<FAMILY>_<TYPE>`, `<FAMILY-TYPE>`, `<FAMILY-TYPE-HOOK>`; `<FAMILY-TYPE-HOOK>_DEVICE`, `<FAMILY-TYPE-HOOK>_DEVICE_<PROTO>`, `<FAMILY-TYPE-HOOK>_DEVICE_ZONE`, `dispatcher_<FAMILY-TYPE-HOOK>_DEVICE_ZONE`, `map_dispatch_<FAMILY-TYPE-HOOK>_devices`, `map_dispatch_<FAMILY-TYPE-HOOK>_DEVICE_protocols`, `<...>_DEVICE`, `<...>_ZONE`, `dispatcher_*_ZONE` (chain names; doc says condense file names but these appear in generated `*.nft`)
* `<DEVICE>`, `<ZONE>`, `<FAMILY>`, `<TYPE>`, `<HOOK>`, `<PROTO>`, `<NAME>`, `<PRIORITY>`, `<SEQUENCE>`, `<APPLICATION>`, `<TRANSPORT>`, `<PORT>`, `<DIRECTION>`, `<ROLE>`, `<VERDICT>`, `<CHAIN>`, `<TABLE>`, `<FAMILY_SPEC>`, `<CHAIN_TYPE>`, `<HOOK_NAME>`, `<POLICY>`, `<DEVICE_INTF_DEV>`, `<LOOPBACK_INTF_DEV>`, `<HOMELAN_INTF_DEV>`, `<LIBVIRT_INTF_DEV>`, `<CLOSEDNET_INTF_DEV>`, `<ZONE_INTF_DEV>`, `<DEVICE_ZONE_INTF_DEV>`, `<ZONE_DEVICE_INTF_DEV>`, `$<...>` nft defines

Shell (most notably `*.sh`; see above): `nft-config.sh`, `tools/*.sh`, `mensa-*.sh`, `*.sh`, `*.sh.snippet`, `*.ps1`, `*.fish`, `*.csh`, `*-clone.sh`, `*-setup.sh`, `*-report.sh`, `*.snippet`

Docs/build: `README*`, `README.md`, `README.rules.md`, `*.rules.md`, `DESIGN*`, `DESIGN.md`, `DESIGN-*.md`, `src/DESIGN-TLV.md`, `doc/DESIGN.TABLES.EXISTING.md`, `*.TABLES.EXISTING.md`, `*.nft-config.sh.md`, `doc/*.md`, `AGENT.md`, `TODO`, `LICENSE`, `*.txt`, `*.xhtml`, `*.pdf`, `*.xml`, `nftables-railroad-chart.xhtml.pdf`, `*.md`, `Makefile`, `*.json`, `*.pem`, `*.typed`, `*.cfg`, `*.iml`, `*.gdbinit`, `*.gitignore`, `.gitignore`, `*.swp`, `*.py`, `*.pyc`, `*.nft`, `*.conf`, `*.snippet`, `*.template`, `.rule.header.template`, `*.rule.header.template`, `VALID-*.txt`, `VALID-FAMILY.txt`, `VALID-FAMILY-TYPE-HOOK-COMBOS.txt`, `VALID-HOOKS.txt`, `VALID-TYPES.txt`, `DIRECTORIES.txt`, `NFT-CONFIG-LIMITATIONS.txt`, `NFT-LIMITATIONS.md`, `*_GETS_RENAMED`, `POINTS_TO_*`, `_CALLED_BY_PARENT_ZONES`, `*_CALLED_BY_PARENT_ZONES`, `ZONE_FREE_ZONE`, `RULES_COULD_GO_HERE_BUT_NOT_NOW`, `WHEN_TO_ADD_*`, `*.disabled`, `*.disable`, `*.disable*`

Also used in this effort (not repo policy; ephemeral/scratch): `/tmp/opencode/nft-test/*.nft`, `/tmp/opencode/head-check` (git worktree), `dry-run-src-nftables-ruleset.nft`, `/tmp/opencode/FILENAME-CONVENTION.md.bak`, `src/dry-run-src-nftables-ruleset.nft`, `tests/detect-docker-nat.sh.snippet`, `src/bindings/devices/DEVICE/protocols/rules/*`, `archive/**`, `archive/rules/**`, `archive/zones/**`, `archive/zones/arca/**`, `distro/**`, `src/types/**`, `src/hooks/**`, `src/bindings/**`, `src/template-rules/**`, `src/dry-run-*`, `dry-run-*`, `*.nft-config.sh.md`, `doc/FILENAME-CONVENTION.md`, `doc/DESIGN.nft-config.sh.md`, `tools/mensa-list-ruleset.sh`, `nft-config.sh`, `nftables.nft`, `nft-common.nft`, `nft`, `Makefile`, `AGENT.md`, `README.md`, `DESIGN.md`, `TODO`.



== Disabled policy convention ==
----
* `.disabled` - a policy file renamed to end in `.disabled` is COPIED (if its containing branch is selected to be copied) but is NEVER loaded as active policy; it matches no active `nft include`. Prefer `.disabled` over deleting; `src/template-rules` + `build/template-rules` exist for restoration. (`.disable*` artifacts likewise; current repo also uses `.disable`; never active.)
* rename `X.rule` -> `X.rule.disabled` to disable; rename back to `.rule` to enable.
* `.rule.disable`, `.chain.disable`, `.rule.disabled`, `.chain.disabled`, `.disable`, `.disabled`, `.disable*`, `.swp` (and `.disable*` artifacts) are never active `nft include` matches. `X.rule.disabled` / `X.rule.disable` / `X.chain.disable` variants. `.disabled` policy file renamed back restores. (`.disabled` says "never loaded"; `.disable` likewise.)


== Header order + Title + EOF (tools/fix-headers.py, tools/check-called-by.py) ==
----
* src2 discontinued; back to `src/` + `build/`. `nft-config.sh` `cp -a src/. build/`; `nft -I src|build -c -f nftables.nft`; `nft` includes by PATH; no template engine; `nft define $VAR` value-only.
* `.nft`-like header files start with a `#` BLANK line. Reordered canonical header order:

    #
    # File:
    # Path:
    # Title:
    # Family:
    # Type:
    # Hook:
    # Priority:
    # Policy:
    # Zone:
    # Device:        (if base chain declared)
    # Table:
    # Chain:
    # Called by:
    # Description:

* `File:`; `Path:`; `Title:` consistent + short + PRIMARY FUNCTION + any 3-tuple/4-tuple `<FAMILY>/<TYPE>/<HOOK>`/`<FAMILY>/<TYPE>/<HOOK>/<PRIORITY>` (`inet/filter/input`, `inet/filter/input/filter`, `<FAMILY-TYPE-HOOK_PRIORITY>`); `Family`; `Type`; `Hook`; `Priority: <integer> (<family-specific-priority-mnemonic> + <offset>)` (`filter(0)`->`filter`; mangle=-150 security=50 srcnat=100 raw=-300 dstnat=-100 out=0; bridge dstnat=-300 filter=-200 out=100 srcnat=300; lower first); `Policy`; `Zone`; `Device` (`.base_chain`, `hook ... device "..."`); `Table`; `Chain` (last chain usage); `Called by:` full repo-relative caller(s); `Called by: TBD`; `Description`. `<HOOK_PRIORITY>`. 
* **ALL `.nft`-like files end with a SINGLE blank line at EOF** (`...last\n\n`; not no-newline; not multiple blanks; `nft`-include-safe). `*.nft`,`*.table`,`*.table_block`,`*.base_chain`,`*.chain`,`*.chain_block`,`*.rule`,`*.nftables`,`*.conf`,`*.snippet`,`*.template`,`.disabled`,`.disable*`,... 
* tools: `tools/fix-headers.py src|build`, then `tools/check-called-by.py src|build`. `nft-config.sh`. `nft -c`. `nft` syntax unaffected. `nft` `include` safe-skipping unaffected. 

File content indentation
---
Indentation are done in 4-space increment, no tab allowed.

For `.nft`, no indentation of nft commands.

For `.table`, 4-space indentation is used for nft base_cmd commands, and 2-indent for its table block declaration, 3-ident where as needed for inside non-table delimiter '{', '}'.

For `.table_block`, 2-ident for its table block content (already in '{', '}' by prior include file), 3-indent and 4-ident as needed for within first set and second set of block delimiters.

For `.chain`, 2-ident for its chain block declaration (both base or regular), 3-indent or 4-ident within 1st or 2nd set of block delimiter.

For `.base_chain`, same as `.chain` above.  Policy to be on same line as type/hook/priority[/device] line, separated by a semicolon (in accordance with nftables syntax)

For `.rule`, is always starts at 3-indent, followed by an additional indent for within each nested block pair-of-delimiters.

For `.sh`, shell conventions (`#!/bin/sh`/`#!/bin/bash`); `.ps1`/`.fish`/`.csh` per their shell; `.md`/`.txt` free-form; `.sh.snippet` sourced.

