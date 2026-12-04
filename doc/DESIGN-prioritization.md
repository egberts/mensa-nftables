# Priority

mensa-nftables should **win** over other nftables. The way to win: use a **lower priority number** for its base chains than nearby foreign base chains. 

## Steps
After interfaces are found and foreign software is known:
1. Get every priority number used by foreign software. Tag it `<family>-<chain_type>-<hook>`.
2. Use nftables names (`doc/PRIORITY.md`; `sysadmin` = `mensa-nftables`).
3. Build list `(<family>, <chain_type>, <hook>)`.
4. **pre/post**: put mensa before/after; **offset 5** (`priority ∓ 5`). Build `(<family>,<chain_type>,<hook>,<priority>)`. Keep a named list. JSON. 

## Order
nftables: `<family>, <chain-type>, <hook>, <priority_name>, <pre|post>, <protocol>, <port>`. `doc/DESIGN.md`. 

**Can't change security meaning.** (no foreign change; no `nft list ruleset` modification.) 

Code `src/discovery.py` + `src/tui/foreign_nftables.py`. 
