
Terminology and definitions are in doc/DESIGN-definitions.md

## Two-pass compiler design

I would split compilation into two passes.

Pass 1Generate the ruleset

- Read the directed graph.
- Resolve zones and devices.
- Optimize maps and vmaps.
- Minimize jumps, gotos, and chains.
- Apply pre/post priorities.
- Generate nftables configuration files.

Pass 2Read and optimize the ruleset

- Read the generated ruleset files.
- Examine filenames and their ordering.
- Examine `include` ordering.
- Reorganize rules where safe.
- Produce the final ordered configuration.


Given a direct-graph of zone/device from earlier mensa-nftables UX data entry,
we expect to perform the following steps:

- receive a direct-graph topology of zone/device from UX stages
- Table/chain handling
  - Identify foreign software components' nftables base chains.
  - Capture a list of foreign 3-tuple used
  - Capture a list of foreign 4-tuple used
  - Determine what prefix of table name and chain name for mensa-nftables to use without conflict with foreign tables/chains.
- Preparation of master list
  - Create a new master 3-tuple list of all 14 valid combination.
  - Create a list of priority used within the same 3-tuple
containing condense but essential data.
- Prioritization
  - priority offset for mensa-nftables base chains is -10/-9 for input/prerouting hooks.
  - priority offset for mensa-nftables base chains is 9/10 for output/postrouting hooks.


## Priority Wrapper boundaries

Priorities of foreign SW components' nftables need to be identified (src/tui/foreign_nftables.py).

For each base chain found associated with foreign nftables:

- Determine its priority name that fits closest to the standard priority name.

System/Linux priority name needs to be identified, most closely associated with each priority number.  Save its corresponding offset priority number associated with identified priority name.


Make a list of pre-existing 4-tuples (family, chain_type, hook, priority).

## Priority Wrapper

Given a list of identified priority number and priority name created by foreign nftables,
make a set list of identified priorities.

That adds an important dimension to the design. The compiler isn't simply translating the directed graph into nftables rules. It is also optimizing the graph and choosing the most efficient nftables representation.

I would make this a core design principle:

The UX describes intent. The compiler decides how to implement that intent efficiently.

Your three proposed compiler tasks fit together quite well.

## 1. Ruleset optimization

The compiler examines the size and structure of each ruleset.

It decides whether to use:

- Individual rules.
- Sets and maps.
- `map` or `vmap` for `inet_proto`.
- Minimized `jump` and `goto` operations.

The goal is to reduce generated rules while keeping the intended behavior.

For example, a small ruleset might use direct rules, while a larger ruleset might benefit from a map or vmap.

## 2. Device matching optimization

The compiler determines which network interfaces are needed by each ruleset.

It can then:

- Use basic interface matching where possible.
- Avoid repeating interface checks.
- Reduce the number of regular chains.
- Combine rules that share the same interface conditions.

The goal is to avoid creating separate chains when a simpler rule can do the job.

## 3. Zone elimination and device labels

This is particularly interesting.

A zone is useful during topology design because it gives the user a logical way to organize devices and rules.

However, a zone does not always need to survive into the generated nftables configuration.

The compiler could:

1. Examine the zone's ruleset.
2. Determine which devices the ruleset applies to.
3. Check whether the zone provides any useful grouping or processing.
4. Merge or eliminate the zone when it is redundant.
5. Use the user-defined device label in generated chain names where appropriate.

This means a logical zone can exist in the design without requiring a corresponding nftables chain or other generated object.

Important distinction: Eliminating a zone must not eliminate its rules or change its matching behavior. Its rules and relationships must be preserved when the compiler merges or replaces it.

## Proposed compiler architecture

I would organize the compiler into four steps:

1. Read directed graph

Read topology, subtopology, assignments, interfaces, and relationships.

2. Analyze and optimize

Ruleset size, interface matching, zone redundancy, chain structure.

3. Build nftables representation

Choose maps, vmaps, chains, jumps, gotos, and interface matches.

4. Generate nftables rules

Produce the final optimized configuration.

## One distinction I'd preserve in the data model

I would not delete zones from `_result.directed_graph` during compilation.

Instead, keep two representations:

| Representation | Purpose |
| --- | --- |
| Original directed graph | Preserves user intent and topology |
| Optimized compiler graph | Represents the simplified nftables implementation |

This gives you several benefits:

- You can inspect what the user designed.
- You can explain why a zone was eliminated.
- You can regenerate the configuration without losing information.
- You can compare optimization results.
- You can avoid modifying the original graph during compilation.

## A useful design principle for DESIGN-UX.md

I'd add something like this:

> ### Compiler Optimization
>
> The compiler is responsible for converting the user's topology into an efficient nftables configuration.
>
> The topology describes the user's intent. It does not dictate the final nftables structure.
>
> The compiler analyzes the graph and rulesets to:
>
> - Select between individual rules, maps, and vmaps.
> - Reduce unnecessary jump and goto operations.
> - Determine which interfaces are needed by each ruleset.
> - Reduce repeated interface matching.
> - Minimize the number of regular chains.
> - Merge or eliminate redundant zones.
> - Use user-defined device labels when generating chain names.
>
> The compiler must preserve the intended filtering behavior when optimizing the graph.
>
> The original directed graph remains unchanged. Compiler optimizations operate on a separate representation.

## My larger observation

There is a useful separation emerging here:

- Discovery: What interfaces exist?
- UX: What topology does the user want?
- Directed graph: What relationships did the user define?
- Compiler: What is the simplest way to implement those relationships?
- nftables: What rules actually get installed?

I particularly like the idea of allowing zones to disappear during compilation. It means zones can serve as a design-time organizational tool rather than forcing every logical grouping to become a runtime nftables object.

That could be one of the more important architectural decisions in Mensa Nftables.
