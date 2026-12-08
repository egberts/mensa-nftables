mensa-nftables

DOMINATE FIREWALL.
Own your topology. Own your policy. Observe everything.

Introduction
===
mensa-nftables concept is each level introduces a smaller universe of firewalling.

- Each successive level introduces a smaller universe of permitted network relationships and traffic.
- Descendant levels inherit the restrictions established by their ancestors.
- Descendant levels may further restrict their inherited universe but cannot expand beyond it.

Audience is network engineers, firewall administrators, network QA, network cybersecurity specialists, and homelab hobbyists.

Master Axioms
===
- Allows the user complete control over network topology.
- Compiler accepts a direct graph and determines how to implement it efficiently using the nftables framework.
- Never modifies rules belonging to foreign software. Foreign software retains exclusive ownership and control of its own rules.
- Framework comprises base chains with appropriate filtering rules.
- Builds the ruleset framework from the user's direct graph.
- Generates the final `nft` command file containing the ruleset and its framework.


User Interface (UX)
===
- UX describes intent, in form of a direct graph.
- TUI is used to construct a direct graph.
- Miller-Columns UX design is the primary data-entry method for its direct graph.
- Nesting of Miller-Columns allows additional levels of data entry to construct a full direct graph.
- Zone traits may be defined using filtering attributes such as IP subnet, protocol, port, and device relationships.
- Provides a device list, starting with discovered or user-supplied device list.
- Displays that device list during data-entry.
  - Devices already selected by ancestor nodes at the same hierarchical level are excluded from the available device list.
  - At the next hierarchical level, display only directly related lower-level (slave) devices associated with any upper-level (ancestor) device previously selected.

Netfilter Axioms
===
  - Has a compiler to translate the UX direct graph into an nft ruleset.
  - Adds at most two additional base chains per hook.
  - Populates the ruleset framework with pre-existing rules from its library.
  - Identifies existing base chains created by foreign software.
  - An added base chain may have a built-in device filtering attribute.
  - An added base chain may have an associated zone trait.
  - Creates a `pre` and `post` base chain as wrappers around each foreign base chain.
  - Uses different priority offsets in pre and post wrapper chains to establish ordering relative to existing foreign base chains.
  - A pre wrapper base chain has a slightly lower numerical priority than its wrapped foreign base chain.
  - A post wrapper base chain has a slightly higher numerical priority than its wrapped foreign base chain.

Foreign Software Nftables
===
- mensa-nftables does not modify foreign rules.
- Foreign software retains ownership and control of its own ruleset.
- Foreign software remains free to modify its own rules whenever it wants.
- mensa-nftables does not attempt to control foreign software's behavior.
- Foreign rules may affect traffic outside mensa-nftables' own policy framework.
- Foreign software may deny traffic that would otherwise be permitted by mensa-nftables.
- mensa-nftables tracks the effects of foreign rules through appropriate nftables counters.
- However, mensa-nftables retains dominance over its own firewall policy and overall firewall architecture.


Compiler Axioms
===
  - Leverages a hierarchical restrictor-sieve method to constrain filtering criteria declared at deeper levels of the UX direct graph.
  - Filtering criteria declared at an ancestor level become restrictors for all subsequent descendant levels.
  - Descendant levels may introduce additional filtering criteria, which become restrictors for their own descendants.
  - Rejects descendant filtering criteria that contradict inherited restrictors.
  - Enforces restrictor-sieve constraints at the UX level.
  - Reports restrictor-sieve violations during optimization and linting.
  - Recognizes filtering-path relationships established through field matching, map/vmap, and goto.
  - Restrictor-sieve enforcement applies to base chains. Support for regular chains is deferred to a future task.
  - The restrictor-sieve evaluates the effective inherited filtering context, not merely locally declared filtering criteria (full path of restrictions).

Utility Axioms
===
- has additional tools for `nft` ruleset optimization and enhancement based on actual performance.

Physical Axioms
===
- Must work within a closed network; no download, no API, no XaaS access.
- No secrets; no password, no public key, no hash, no key exchange.
- MIT License.

Historical
===
- Originally a (now-archived) 8,000-file pure-nft script program; no bash, no other language support
- Now a Python project due to poor support of preprocessing logic such that `nft` include statement cannot overcome

Overall Axiom
===
The direct graph expresses policy intent; the sieve validates policy consistency; the compiler translates valid intent into Netfilter mechanics.
