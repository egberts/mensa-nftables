
I think I finally perfected the framework of the DEFAULT-DENY nft/nftables where it has the following attributes:

* FASTEST (fewesst step to the rule, minimal nf\_tables kernel IR code)
* PORTABLE, only in nft script language (well, ok, we have this bash-based (ONE-TIME) configurator)
* EXTENSIBLE, by protocol (rename a file to add/disable)
* EXTENSIBLE, by interface (rename a file to add/disable)
* PRIORITIZED correctly by packet-processing functionality
* no rule-generation preprocessor (no Ninja, no C++ preproc, no `sed`)
* no compiler, and
* no external firewall-management framework.
* state-less policy or connection tracking
* shared regular chain, with conntrack handling the reply direction automatically.
* dispatch lookup using `map`/`vmap` for interfaces, layer 4 protocols, and (TODO layer 7 protocols).
* perfectly CO-EXISTS with but prioritize over Docker, Libvirt, LXC, containerd (not sure about systemd-container, yet); you remove mensa, Ruleset by Docker and Libvirt, et. al., still intact (thanks 'nft' for the `table destroy`).
* user-definable scoping (DEVICE-only, ZONE-only, DEVICE-DEVICE, DEVICE-ZONE, ZONE-DEVICE, DEVICE-DEVICE-ZONE ...)

It builds the (near) perfect pathway to your rules and ties it to the hook, in a direct-graph manner; you do not worry about priority, applicability of rules to hook, nor breakage of default-deny concept.

Audience/End-user
====

This tool is for network analyst/engineer, firewall designer/builder/manager, or simply the one-man sysadmin team.

Ones that doesn't want to mess with nor craft the bindings between hooks and its rules of the vaunted Netfilter/nftables/`nft`/`nf_tables`... in a DEFAULT-DENY manner.

`mensa-nftables` supplies the organized set of rules, its bindings, and a configurator script tool.


Philosophy
====

The filesystem represents the policy architecture; `nftables` remains the ONLY execution engine.

'nft' tool is all you need.

And top-level directory name represent the binding between zone, family, chain type, chain hook, hook priority (if applicable), and layer-4 protocol (if given).


In short,

* kernel-defined architecture, defines capability
* filesystem-defined composition, defines intent and pathway to a rule or a group of like-rules.
* native nftables execution, defines enforcement.

Foremostly, `mensa-nftable` carefully laid out each pathway from each
base chain out downward to each rulessuch thats Linux nf\_tables kernel does:

- Interface-first dispatch: iif/oif selection avoids traversing rules for unrelated interfaces.
- Zone isolation: RED, DMZ, Docker, and libvirt policies remain separate, reducing the active rule working set.
- Protocol-specific chains: dispatch by protocol narrows subsequent service-rule traversal.
- Compact executable paths: nftables compacts each chain's packet-path representation; shorter, frequently traversed chains can improve instruction and data cache locality.
- Verdict maps: direct dispatch can replace long linear rule searches, subject to lookup overhead.
- Deterministic ordering: placing common matches early reduces expression execution and can improve branch predictability.
- Maintainable generation: separate rule files and explicit chain topology preserve policy clarity without inserting comment metadata into the executable expression sequence.

The advantage is a smaller, more predictable packet-processing path; still not a guarantee that the entire graph occupies contiguous memory or that cache misses are minimized (but I see those L1/L2 improvements already).

That is, fewest steps to the rule.

Downside is the rules are infuriatingly oppressive by the virtue of these multipliers:

* in BOTH directions
* for each of 9 Linux network hooks
* for any number of zones that you set (YOUR naming convention; red, dmz, green; public, dmz, private; INTERNET, homelan, bastards).
* for any and all interfaces, even all form of device-in-a-device (e.g., tunneling) devices.
* and for each interface types (PPP, anyone? Bond, name is Bond. MACVLAN? Sure.)

And this framework licks them all into any single rule file for your simple editing.

This requires:

* familiarize of ephemeral port numbering
* corresponding rules to allow reply/responses
* intimacy of all network protocols

This is not a Sniffer that can monitor traffic; only the 'nft' add ruleset approach.

This gets you more than compliance with Common Core, DoD, CISecurity, PMCIA, HIPAA and other common cycbersecurity standards for networked firewall.

Configuration Tool (TODO)
====
Need a `nft-config.sh` to create the `nft-common.sh`

Tweaking rules
====
This gives you the desired activation model:

Operation	Result

* Create .rule file	Enable rule
* Delete .rule file	Disable rule
* Rename .rule to .disabled	Disable rule
* Rename .disabled to .rule	Enable rule
* Create another matching file	Extend ruleset

