Given a direct-graph of zone/device from earlier mensa-nftables UX data entry,
we expect to perform the following steps:

- receive a direct-graph topology of zone/device from UX stages
- Table/chain handling
  - Identify foreign software components' nftables base chains.
  - Determine what prefix of table name and chain name for mensa-nftables to use without conflict with foreign tables/chains.
  - priority offset for mensa-nftables base chains is -10/-9 for input/prerouting hooks.
  - priority offset for mensa-nftables base chains is 9/10 for output/postrouting hooks.
- Create a new master 4-tuple list containing condense but essential data.
- 

## Definition

All definitions are based on Netfilter terminology

- 3-tuple - family/chain_type/hook
- 4-tuple - family/chain_type/hook/priority_number
- base chain - Netfilter nftables chain that have a hook/priority/policy[/device].
- foreign SW components - other software who handles nftables.
- foreign nftables - other software components' creation of nftables.
- standard priority name - standard/Linux names for well-known priorities. Baked into 'nft'/'nftables'.
- priority name - well-known priorities, may include additional names commonly used by foreign nftables. (TBD)


## Priority Wrapper boundaries

Priorities of foreign SW components' nftables need to be identified (src/tui/foreign_nftables.py).

For each base chain found associated with foreign nftables:

- Determine its priority name that fits closest to the standard priority name.

System/Linux priority name needs to be identified, most closely associated with each priority number.  Save its corresponding offset priority number associated with identified priority name.


Make a list of pre-existing 4-tuples (family, chain_type, hook, priority).

## Priority Wrapper

Given a list of identified priority number and priority name created by foreign nftables,
make a set list of identified priorities.

