Dead chain detector belongs only in the optimization stage,

Dead chain detector does not belong in:
- during UX stage
- during compiler stage
- during performance stage.

Dead chain detector
====

Traverse to each of the leaf-node of the direct-graph:

- map out the root-to-leaf path

At each leaf-node, and identify if this is a dead chain using the following criteria:

- has zero ruleset

or

- has rules that are in conflict with prior ascendant nodes.
  - device names in any ascendant nodes are in conflict with leaf-node device.
  - has a IP subnet that are different from ascendant nodes having a filter IP subnet.
  - has a protocol identifier that are different from ascendant nodes having a filter protocol identifier.

