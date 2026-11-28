Filename convention


== Rule filename convention ==
----

Syntax:

    <sequence>-<application>-<transport>-<port>-<direction>-<role>-<verdict>.rule

Example:

    010-ssh-tcp-022-out-rep-accept.rule

Component	Value	Meaning
sequence	010	Administrator-assigned rule ordering
application	ssh	SSH service
transport	tcp	TCP transport protocol
port	022	SSH service port
direction	out	Outbound
role	rep	Server reply
verdict	accept	Accept packet



File type convention
===

* `.nft` - the standalone `nft` script
* `.table` - table declaration
* `.table_block` - statements for use within a table block (surrounded by curly brace delimiters)
* `.chain` - declaration of a regular chain
* `.base_chain` - declaration of a base chain
* `.rule` - rule statements for use within a chain block
* `.chain_block` - statements for use within a chain block

== Disabled policy convention ==
----
* `.disabled` - a policy file renamed to end in `.disabled` is COPIED (if its containing branch is selected to be copied) but is NEVER loaded as active policy; it matches no active `nft include`. Prefer `.disabled` over deleting; `src/template-rules` + `build/template-rules` exist for restoration. (`.disable*` artifacts likewise; current repo also uses `.disable`; never active.)
* rename `X.rule` -> `X.rule.disabled` to disable; rename back to `.rule` to enable.

File content indentation
---
Indentation are done in 4-space increment, no tab allowed.

For `.nft`, no indentation of nft commands.

For `.table`, 4-space indentation is used for nft base_cmd commands, and 2-indent for its table block declaration, 3-ident where as needed for inside non-table delimiter '{', '}'.

For `.table_block`, 2-ident for its table block content (already in '{', '}' by prior include file), 3-indent and 4-ident as needed for within first set and second set of block delimiters.

For `.chain`, 2-ident for its chain block declaration (both base or regular), 3-indent or 4-ident within 1st or 2nd set of block delimiter.

For `.base_chain`, same as `.chain` above.  Policy to be on same line as type/hook/priority[/device] line, separated by a semicolon (in accordance with nftables syntax)

For `.rule`, is always starts at 3-indent, followed by an additional indent for within each nested block pair-of-delimiters.
