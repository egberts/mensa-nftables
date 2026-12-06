Old mensa-nftables design was a pure filesystem-based using `nft` include statement as its sole preprocessor logic.

Turns out to be untenable with 8,130+ `*.nft` files.  Doable, but a navigational nightmare.  However, during the design course of this 8,100+ files, enormous insights to Netfilter/nf_tables mechanics were gained and new requirements appeared.

What new requirements did we learn?

- Wrapper tables can be made around foreign nftables; we should be the master, afterall.
- Pre and Post rulesets can wrap each foreign base chains effectively.
- Different priorities can exists within the same hook
- A single hook with nearly zero jumps/gotos.
- stackable network interface devices can have separate ruleset (VXLAN/VLAN/TUN/TAP/Bond/PPP)
- 

## Mission

We just want the nftables framework done for us.  Populate it, let us fill it with our rules.  And be done with it.

## Target Audience

Network administrators and firewall administrators shouldn't have to handcraft ruleset this each and everytime, and for each machine.

## New Design

Zones are user-definable.

Zones are nestable topology.

Complete list of network interface devices are constructed from its current OS platform.  Additional devices can be supplied as well.

Valid devices are stackable.

Stackable devices may be a bridge, VLAN, VXLAN, MACVLAN, TAP, tunnel, or bond devices. All ports are devices. All ports are mapped to its parent device and respectively marked 'lower'/'upper'.

mensa-nftables is now a ruleset framework of ONLY the valid combination of family-chain_type-hook-priority.

There are 14 valid combination of family-type-hook.

14 directory files, one for each family-type-hook.

mensa-nftables supplies a ruleset library of those 14 combination.

mensa-nftables framework also populates the glue connectors of your zones and devices together in which use each of those rulesets.

You decide the arrangement of zones and devices.  3-stage UX provides this TUI-based direct-graph construction entirely.

During data-entry, mensa-nftables will assist you with a list of valid devices.

A dynamic list of valid devicess are precomputed based on its 'upper'/'lower' status of device. You can stack devices .

Non-applicable devices are excluded from drop-down-list based on their prior topology.
