Mensa gives two distinct programs with different responsibilities:

- Program 1: Discover, design, compile, and generate the firewall.
- Program 2: Analyze the generated ruleset and optimize its ordering.

Formalize the architecture as follows.

# Mensa Architecture

## Program 1 – Discovery, UX, Compiler, and Ruleset Generation

The first program builds the firewall configuration from the discovered system and the topology defined by the user.

### 1\. Assumptions

The program starts with the following known information:

- The 14 known nftables priority 3-tuples have been identified.
  - Construct templates for Mensa-specific table and chain names.
- All known Linux devices have been identified.
- Known Linux system (built-in) priority names are available.

### 2\. Discovery

Discover foreign network interface devices and identify their properties and types.

Determine which nftables table and chain names are available for Mensa to use.

Avoid conflicts with existing foreign nftables objects.

### 3\. User Interface (UX)

Run the three UX stages to collect the topology that the end user wants.

The UX defines:

- Zones.
- Device entries.
- Topology.
- Subtopology.
- Assignments.
- Network interfaces.
- Parent-child relationships.

### 4\. Directed Graph

Build the complete directed graph from the three UX stages.

The graph represents the user's intended topology and preserves:

- Topology relationships.
- Subtopology relationships.
- Assignments.
- Interface references.
- Node ordering.
- Parent-child relationships.
- Original stage relationships.

Save the graph as JSON.

### 5\. Compiler

The compiler reads the directed graph and examines the existing nftables environment.

#### 5.1 Existing Ruleset Analysis

- Determine existing ruleset size.
- Examine existing chain structures.
- Identify existing base chains.
- Identify dead or redundant base chains for possible elimination.

#### 5.2 Device Optimization

- Determine which interfaces are needed by each ruleset.
- Optimize interface matching.
- Reduce repeated interface matching.
- Minimize unnecessary regular chains.

#### 5.3 Zone Optimization

- Identify redundant zones.
- Merge or eliminate zones where possible.
- Preserve the intended filtering behavior.
- Use user-defined device labels when generating chain names.

#### 5.4 Ruleset Optimization

- Select between individual rules, maps, and vmaps.
- Use maps or vmaps for `inet_proto` where appropriate.
- Reduce unnecessary `jump` and `goto` operations.
- Minimize the number of regular chains.
- Simplify the generated ruleset.

#### 5.5 Priority Management

Determine the appropriate priorities for Mensa's wrapper hooks.

The purpose is to surround foreign nftables base chains with Mensa `pre` and `post` processing.

- Identify the relevant foreign base chains.
- Use the 14 known priority 3-tuples.
- Determine the appropriate Mensa `pre` priority.
- Determine the appropriate Mensa `post` priority.
- Preserve the intended processing order.

### 6\. Ruleset Generation

Generate the initial nftables configuration.

The generated configuration must reflect:

- The optimized directed graph.
- The optimized device and zone structure.
- The selected rules, maps, and vmaps.
- The minimized chain structure.
- The required wrapper priorities.
- The intended firewall behavior.

---

## Program 2 – Traffic-Aware Ruleset Ordering

The second program analyzes the generated nftables configuration and determines whether its ordering can be improved.

It operates on the output of Program 1.

### 1\. Ruleset Analysis

- Read the generated nftables ruleset.
- Examine the generated filenames.
- Examine nftables `include` statements.
- Determine the current file and include ordering.
- Examine the rules and their dependencies.

### 2\. Traffic Analysis

Collect or analyze traffic information to determine which rules and conditions are used most often.

Use traffic patterns to identify possible ordering improvements.

### 3\. Ruleset Ordering

- Reorder generated files where appropriate.
- Optimize `include` ordering.
- Optimize rule ordering where safe.
- Give frequently matched rules efficient positions.
- Preserve rule dependencies and firewall behavior.

### 4\. Final Ruleset

Produce the final ordered nftables configuration.

The resulting configuration must preserve the firewall policy established by Program 1.

## A few architectural decisions worth making

There are four things I would explicitly settle before implementation.

1. Program 1 owns correctness. It must generate a correct firewall without Program 2. Program 2 only improves performance.

2. Dead base chains need careful handling. A base chain that appears unused may still have a hook, policy, or side effect. Elimination must be based on verified dependencies, not just apparent lack of references.

3. Priority management needs collision checks. The `pre` and `post` priorities must be valid for their hooks and must account for other base chains at the same priority.

4. Program 2 must preserve semantics. Traffic frequency alone cannot justify moving an `accept` or `drop` rule ahead of another rule. Rule dependencies and verdict behavior take precedence.

## One distinction I particularly like

Program 1

Correctness

What should the firewall do, and how should it be implemented?Program 2

Performance

Can the generated firewall do the same work more efficiently?

This is a good boundary. It means traffic collection, traffic statistics, and ordering experiments never need to complicate your three-stage UX or directed graph.

I'd keep the original directed graph and Program 1 output as reproducible inputs to Program 2. That will also make it much easier to compare optimized and unoptimized configurations.
