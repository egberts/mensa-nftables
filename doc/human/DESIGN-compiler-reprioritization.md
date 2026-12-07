That adds another compiler responsibility: priority management and isolation of foreign nftables rules.

I would make this a separate compiler optimization step because it deals with nftables hook priorities, not topology or ruleset size.

## 4. Foreign nftables priority management

The compiler must determine the correct wrapper priorities for foreign nftables rules.

Its job is to place Mensa-generated rules before and after foreign nftables rules by using `pre` and `post` priorities.

The compiler must:

- Recognize the 14 known nftables priority 3-tuples.
- Determine the appropriate wrapper priority for each known 3-tuple.
- Set the Mensa `pre` priority to run before the foreign rules.
- Set the Mensa `post` priority to run after the foreign rules.
- Preserve the intended ordering of foreign nftables processing.

The 14 known 3-tuples serve as the reference data for these decisions.

## Updated compiler responsibilities

I'd now organize the compiler into five responsibilities:

| Responsibility | Compiler task |
| --- | --- |
| Ruleset optimization | Choose rules, maps, vmaps, and minimize jumps/gotos. |
| Device optimization | Determine interface lists and minimize repeated matching and regular chains. |
| Zone optimization | Merge or eliminate redundant zones and use device labels where appropriate. |
| Priority management | Determine `pre` and `post` wrapper priorities for the 14 known 3-tuples. |
| Rule generation | Generate the final nftables configuration. |

## Suggested addition to DESIGN-UX.md

Writing

## Foreign nftables Priority Management

The compiler must account for existing foreign nftables rules.

It must determine the correct wrapper priorities to place Mensa-generated rules before and after foreign rules.

The compiler must:

- Recognize the 14 known nftables priority 3-tuples.
- Determine the correct `pre` and `post` wrapper priorities for each known 3-tuple.
- Place the `pre` wrapper before foreign nftables processing.
- Place the `post` wrapper after foreign nftables processing.
- Preserve the intended order of rule processing.

Priority selection is a compiler responsibility. The UX defines topology and user intent, while the compiler determines the required nftables priorities.

The original priority information must be preserved so the compiler can make consistent decisions.

One architectural point: I would keep the 14 known 3-tuples in a single authoritative definition rather than scattering priority calculations throughout the compiler. That makes priority handling easier to test and maintain.
