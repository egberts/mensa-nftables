mensa-nftables DESIGN
=====================

Plain-language guide. Short sentences. Subject first. 8th-grade reading level
(USAF style). Geek words are kept. Each term means one thing.

Going from a rule, its organization, outward to `nft-config.sh`.
Then `nft-config.sh` builds `build/`.

This document fixes TERMINOLOGY and the SELECTION rule. Use these words.


1. WORDS WE USE
===============

Netfilter / nftables layer
--------------------------

* **family** — the nftables `family` value. Values: `ip`, `ip6`, `inet`,
  `arp`, `bridge`, `netdev`. `ip` != `ip6`. Each family has its own priority
  space. Ordering: inbound `inet` < `ip6` < `ip`. Outbound `ip` < `ip6` <
  `inet`. `bridge`, `netdev`, `arp` order on their own. See `doc/PRIORITY.md`.
  NOTE: `family_spec` is the nftables bison token name. We say **family**.
  (Said once here.)
* **chain type** — `filter`, `nat`, or `route`.
* **hook** (hook name) — `ingress`, `prerouting`, `input`, `forward`,
  `output`, `postrouting`, `egress`. `egress` is `netdev`.
* **hook priority** — base-chain order. Written `_<priority>`. Named
  (`raw`, `mangle`, `dstnat`, `filter`, `security`, `srcnat`, `conntrack`,
  `nat`, `out`, `route`, ...) or numeric. LOWER runs first. `drop` in an
  earlier base chain wins. `accept` does not stop later base chains.
* **base chain** vs **regular chain**. **policy** (`accept`/`drop`).
  **dispatcher** chain.
* **proto** — protocol-dispatch token. Layer 4. `-tcp`, `-udp`, `-icmp`,
  `-icmpv6`, `-igmp`, ... Added to a branch for protocol dispatch. NOT part
  of the 3-tuple or 4-tuple. A directory name may carry `-<proto>`.

project layer
-------------

* **DEVICE** — the network-interface device. Also a RESERVED word. Used as a
  substitution template. Not allowed in comments, headers, or labels. Cloned
  and renamed in `build/`.
* **ZONE** — a user-set network area. Traffic is segregated by zoning rules.
  `ZONE` is a reserved template word.
* **scope** — DEVICE, ZONE, or a combo. DEVICE-level, ZONE-level,
  DEVICE-ZONE-level, ZONE-DEVICE-level, DEVICE-DEVICE-level,
  DEVICE-DEVICE-ZONE-level, ZONE-DEVICE-DEVICE-level. No DEVICE/ZONE combo
  is blocked.
* **LOOPBACK** — the always-added loopback DEVICE.
* **template** / **substitution**.

rules structure
---------------

* **3-tuple** (3-tuple rule) — nftables **family** + **chain type** + **hook
  name**. `<family>-<type>-<hook>`.
* **4-tuple** (4-tuple rule) — 3-tuple + **hook priority**.
  `<family>-<type>-<hook>_<priority>`.
* **branch** (rule branch) — a NON-LEAF node. Not ending with a rule. A
  `rules/` subdirectory. Branch == **rule group** == **rule directory**. It
  has a name. A branch is copied as a unit. NOT called a pathway, because it
  carries no DEVICE/ZONE scope.
* **priority-less branch** == **3-tuple branch**. **priority-based branch**
  == **4-tuple branch**.
* **pathway** — a partial or full chain of **scope**. Then `<family>`,
  `<chain type>`, `<hook name>`, `<hook priority>`.
* **full pathway** — full id of a directed-graph path from **base chain** to
  **rule**.
* **rule** — a chain-level nftables statement (`.rule`). A rule file holds
  rules used only inside a chain block. Rule groups sit in one subdir. A
  rule that hits ALL priority in one direction/family/hook sits in the
  **3-tuple** (priority-less) branch.
* **template-rules** / **rule directory template** / **template rule
  directory** — `src/template-rules`. Every rule directory is stored here.
  Flat. 1-deep.
* **rules/** — per-**scope** `rules/` under `src/bindings/*...*` and
  `build/.../rules/`.
* **refill_rules** — re-fill every `rules/` with matching `template-rules`
  branches. See §2.
* **like-branch** — same-named matching branch.
* **build/template-rules** — verbatim copy of `src/template-rules`. For the
  end user. Not worked on by `nft-config.sh`. See §2.

build / tooling
---------------

* **src/** -> **build/**. **build/template-rules**. **build/bindings/**.
* **build/** is first copied from `src/`. Then all work happens in `build/`.
  `build/` is `nft` output. One bash script does it: **`nft-config.sh`**.
* **`nft-config.sh`** — the git-root builder. `src/`->`build/`. `refill_rules`.
  `build/template-rules` AS-IS. Binds DEVICE. Adds LOOPBACK.
* **`tools/discovery.sh`** — sourced network library. (`interfaces.sh`,
  `address.sh`, `routing.sh`.)
* **`tools/discovery-report.sh`** — read-only print of discovery. Renamed
  from `tools/nft-config.sh`. Does NOT build. `nft-config.sh` sources
  `tools/discovery.sh`, not this file.
* **nft** — the only firewall tool. `nft -f`. `nft -c -f`. `nft -I`.
* **project-root-relative includes**. **nft include wildcard**.

file layer
----------

* **File extension sets syntax. Directory sets organization.** Directory
  names are not syntax. No directory-nesting syntax. Includes are
  project-root-relative.
* **`.nft`** standalone. **`.table`** top-level. **`.table_block`** in
  table. **`.chain`** regular-chain. **`.base_chain`** base-chain.
  **`.chain_block`** in chain. **`.rule`** chain rule. See
  `doc/FILENAME-CONVENTION.md`, root `DESIGN.md`.
* **`.disabled` convention** — rename `X.rule` -> `X.rule.disabled`. A
  `.disabled` file is COPIED. It is NEVER active. No active `include`
  matches it. Prefer `.disabled` over deleting. Deleted files return from
  git. `src/template-rules` and `build/template-rules` aid restoration. A
  `.disabled` file is copied only if its branch is selected. (`.disable*`
  too. Current repo uses `.disable`. Never active.)
* **`.gitignore`. editor artifacts** `*.swp`, `*.swo`, `*.swn`, `*.swo~`,
  `*~`, `.#*`. Not policy. Dropped.
* **rule filename** — `<sequence>-<application>-<transport>-<port>-<direction>-<role>-<verdict>.rule`.
  `sequence`; `application`; `transport`; `port`; `direction` `in|out`;
  `role` `req|rep`; `verdict` `accept|drop|reject`. `AGENT.md`,
  `doc/FILENAME-CONVENTION.md`.
* **nft comment** — `<direction> <app>/<transport>/<port> <request-or-reply>`.
  No "Allow"/"Accept". `in`/`out` hook choice is separate. Endpoint
  direction is explicit.


2. SELECTION / PROPAGATION RULE  (family/type/hook/priority)
============================================================

WHAT MATCHES
------------
Matching key = **`<family>-<type>-<hook>[_<priority>][-<proto>]`.**
A branch name. 3-tuple or 4-tuple, optional `-<proto>`. `ip`!=`ip6`.
`filter`!=`nat`. `family`, `chain type`, `hook`, `hook priority`, `proto`
are kept. **"match its pathway"** = full `scope` + `<family>-<type>-<hook>
[_<priority>][-<proto>]`. A source branch S copies to target T only if S
and T are the SAME **like-branch** (`T == S`, `X -> X`). `template-rules`
`<branch>` -> matching `build/.../rules/<branch>`. Source `template-rules/
<family>-<type>-<hook>[_<priority>][-<proto>]` -> same named `rules/`
branch. Copied as-is.

NO CROSS-POLLINATION
--------------------
Drop cross-pollination. Completely.

* No cross-copying of branches into another. Branches are copied as-is.
* No cross-pollination between rule subdirectories. Not ever.
* **No non-prioritized -> prioritized copying.** A PRIORITY-LESS (3-tuple)
  group is NOT copied into a PRIORITY-BASED (4-tuple) branch. `X` not
  re-copied into `X_<priority>`. This holds with proto: `X-tcp` not
  `X_<priority>-tcp`; `X_<priority>-tcp` not `X-tcp`.
* No proto cross-pollination. No fan-out across family, chain type, hook,
  priority, or proto. Only like-branch. (`X-tcp` -> `X-tcp`. Not `X-udp`.
  Not `X`. Not `X_<priority>-tcp`.)
* A rule hitting ALL priority in one direction/family/hook sits in the
  3-tuple dir. Not copied into prioritized branches.

EMPTY IS KEPT
-------------
**Empty selected branch is KEPT.** If the final selected rule-group dir
matches its pathway but is empty, it is still created under `build/`. No
reduction. Purpose: end user fills it with own rules.

**Empty 3-tuple + empty 4-tuple + empty proto kept.** An empty matching
**3-tuple** (`<family>-<type>-<hook>`), empty matching **4-tuple**
(`<family>-<type>-<hook>_<priority>`), and empty matching **proto**
subdirectory (`<family>-<type>-<hook>[_<priority>]-<proto>`) are kept under
`build/`. Not reduced. Selected empty branches are kept. Empty `X`, empty
`X_<priority>`, empty `X-tcp`, empty `X_<priority>-tcp`, each kept in its
own like-branch `X`. Not re-created in another. Only NON-selected targets
are not invented. (Only `README*` and editor artifacts are not emitted.)

`.disabled`
-----------
`.disabled` copied iff its branch is selected. `.disabled` in
`src/template-rules` is found in selected `rules/` branches under `build/`.
Never active. Not reduced away.

`build/template-rules` AS-IS
----------------------------
**`build/template-rules` is copied AS-IS.** Verbatim `src/template-rules`.
Matching does NOT filter it. It is NOT reduced. `nft-config.sh` does NOT
work on it. NOT read by nftables. Purpose: end-user edification;
user-selective-propagation ("shopping" for rules); restoration of
accidentally deleted rules; user can copy from it into `rules/`. (Only
editor artifacts `*.swp`/`*.swo`/`*.swn`/`*.swo~`/`*~`/`.#*` dropped.)
`src/template-rules` is archival. `src/.../rules` duplication is for
maintainer testing. `template-rules/*` is propagated to `build/.../rules`
by `refill_rules`. `build/template-rules/*` is NOT propagated by
`nft-config.sh`.

REDUCTION (and its limits)
--------------------------
Reduction does NOT drop any selected or empty branch, any policy file, or
`build/template-rules`. Reduced: non-selected targets, no invented branches,
no `README*`, no artifacts, no duplicate scattering, no cross-pollination.


NAMING NOTE — `nft-config.sh`
=============================

* git-root **`nft-config.sh`** — builder.
* **`tools/nft-config.sh`** renamed **`tools/discovery-report.sh`.**
  Read-only printer. Not builder. Not called by `nft-config.sh`.
* `nft-config.sh` sources `tools/discovery.sh`.
* `doc/DESIGN.nft-config.sh.md` — future `tools/{zones,hooks,rules,
  generation,validation,application,ui}.sh` split.


3. OVERVIEW
===========

`mensa-nftables` makes a Netfilter ruleset from files and directories.
**Presence of a file means inclusion.** Sole mechanic: `nft include
wildcard`. `.disabled` is never included.

Rules sit at DEVICE, ZONE, DEVICE-ZONE, ZONE-DEVICE, DEVICE-DEVICE,
DEVICE-DEVICE-ZONE, ZONE-DEVICE-DEVICE, etc. Rules sit at each `<family>-
<type>-<hook>[_<priority>]` branch in each **pathway**.

'nft comment'
=============

SSH:

    tcp dport 22 counter accept comment "Remote-to-local SSH/TCP/22 request"
    tcp sport 22 counter accept comment "Local-to-remote SSH/TCP/22 reply"

Words (`doc/FILENAME-CONVENTION.md`, `AGENT.md`): Direction
Remote-to-local / Local-to-remote. Application SSH. Transport TCP. Port
22. Traffic role Request / Reply. `<direction> <application>/<transport>/
<port> <request-or-reply>`. Omit "Allow"/"Accept".


Build area
==========

`build/` is `nft-config.sh` output. First `build/` is copied from `/src`.
Then all work happens in `build/`. One `nft-config.sh`. `build/template-
rules` AS-IS. `nft -I build -f build/nftables.nft`. `nft -c -I build -f
build/nftables.nft`. Policy is not compiled, translated, or preprocessed.
