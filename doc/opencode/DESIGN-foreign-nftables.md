# Foreign nftables co-existence

**Axiom (COEXISTANCE):** mensa-nftables shall **not modify** foreign SW components' nftables. mensa remains **superior** via **lower priority** of its neighborhood base chains.

Foreign software:

    Owns its rules.

    Controls its rules.

    Can impose additional restrictions.

mensa-nftables:

    Owns its framework.

    Defines its network-policy architecture.

    Understands the topology.

    Tracks observable traffic effects.

    Coordinates its own security policy.



**Primary goal:** **no overlapping table names** + **auto-generate new table/chain names** for mensa-nftables.

Implementation: `src/tui/foreign_nftables.py`, `src/tui/netfilter_ownership.py`, `src/discovery.py`. Read-only.

## Steps
**Inputs**
1. **All existing table/chains** via `nft list ruleset`.
2. **Known / installed / active** foreign SW components:
   - identify foreign table/chain names if possible;
   - obtain their **nftables/iptables ruleset** via controller or configuration file.
3. Read currently-defined **mensa-nftables JSON** config for its own table/chain naming.

**After identifying all foreign nftables:** **report any conflict before going any further** (`ok=false`/`ConflictError`, non-zero exit, no generated names on conflict). Well-known tables/chains; base-chain **priorities**; **masquerade/SNAT/DNAT**; auto-gen `mensa_…` names non-overlapping.
