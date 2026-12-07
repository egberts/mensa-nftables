mensa-nftables

Audience is network engineers, firewall administrators, network QA, network cybersecurity specialists, and homelab hobbyists.

Master Axioms
===
- Allows user complete control on network topology
- Don't change foreign softwares' nftables ruleset; don't change its security/netflow.
- Builds the ruleset framework from its user's direct-graph
- generates the final `nft` command file containing a ruleset.

User Interface (UX)
===
- Allows user to construct a single direct-graph using TUI
- Miller-Columns UX design is the primary data-entry method for its direct-graph.
- Nesting of Miller-Columns allows additional levels to direct-graph.

Network Axioms
===

Netfilter Axions
===
- has a compiler to translate UX direct-graph into a `nft` ruleset.
- Adds at most two(2) added base chains per hook.
- Populate ruleset framework with pre-existing rules from its library.
- Use different priority offset to wrap around existing nftables made by foreign software.

Utility Axions
===
- has additional tools for `nft` ruleset optimization and enhancement based on actual performance.

Physical Axioms
===
- Must work within a closed network; no download, no API, no XaaS access.
- No secret; no password, no public key, no hash, no key exchange.

Historical
===
- Originally a (now-archived) 8,000-file pure-nft script program; no bash, no other language support
- Now a Python project due to poor support of preprocessing logic such that `nft` include statement cannot overcome

