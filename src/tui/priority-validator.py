
from enum import IntEnum


#
# Family	Type	Hook	Priority	Result
# inet	filter	prerouting	-200	RECOMMENDED
# ip	filter	prerouting	-150	RECOMMENDED
# ip6	nat	prerouting	-100	RECOMMENDED
# bridge	filter	prerouting	-300	RECOMMENDED
# bridge	filter	output	100	RECOMMENDED
# inet	filter	input	0	RECOMMENDED
# inet	filter	input	-150	VALID
# inet	filter	input	123	VALID
# inet	route	forward	0	INVALID
# netdev	nat	ingress	0	INVALID
#

from dataclasses import dataclass
from collections.abc import Mapping


#: Kernel-supported base-chain combinations.
VALID_BASE_CHAIN_COMBINATIONS: Mapping[
    str, Mapping[str, tuple[str, ...]]
] = {
    "ip": {
        "filter": (
            "prerouting", "input", "forward",
            "output", "postrouting",
        ),
        "nat": (
            "prerouting", "input", "output", "postrouting",
        ),
        "route": ("output",),
    },
    "ip6": {
        "filter": (
            "prerouting", "input", "forward",
            "output", "postrouting",
        ),
        "nat": (
            "prerouting", "input", "output", "postrouting",
        ),
        "route": ("output",),
    },
    "inet": {
        "filter": (
            "prerouting", "input", "forward",
            "output", "postrouting", "ingress",
        ),
        "nat": (
            "prerouting", "input", "output", "postrouting",
        ),
        "route": ("output",),
    },
    "bridge": {
        "filter": (
            "prerouting", "input", "forward",
            "output", "postrouting",
        ),
    },
    "arp": {
        "filter": ("input", "output"),
    },
    "netdev": {
        "filter": ("ingress", "egress"),
    },
}


@dataclass(frozen=True)
class PriorityReference:
    """A documented foreign-component priority registration."""

    owner: str
    families: frozenset[str]
    chain_types: frozenset[str]
    hook: str
    priority: int
    keyword: str | None = None
    description: str = ""


IP_FAMILIES = frozenset({"ip", "ip6", "inet"})
IP6_FAMILIES = frozenset({"ip", "ip6"})
ALL_FAMILIES = frozenset(
    {"ip", "ip6", "inet", "bridge", "arp", "netdev"}
)

FILTER = frozenset({"filter"})
FILTER_NAT = frozenset({"filter", "nat"})
IP_NAT = frozenset({"nat"})
IP_ROUTE = frozenset({"route"})


#: Standard priority keywords and their documented contexts.
#: These are reference aliases, not an exhaustive list of valid
#: numeric priorities.
STANDARD_PRIORITY_REFERENCES = (
    # IP, IPv6 and INET.
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER,
        "prerouting", -300, "raw",
    ),
    PriorityReference(
        "Netfilter", frozenset({"inet"}), FILTER,
        "ingress", -300, "raw",
    ),
    PriorityReference(
        "Netfilter", frozenset({"netdev"}), FILTER,
        "ingress", -300, "raw",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "postrouting", 200, "filter",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER, "prerouting",
        -150, "mangle",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT, "prerouting",
        -150, "mangle",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT, "prerouting",
        -100, "dstnat",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, FILTER, "input",
        0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, FILTER, "forward",
        0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, FILTER, "output",
        0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_NAT, "input",
        0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_NAT, "output",
        0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_ROUTE, "output",
        0, "filter",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT, "postrouting",
        50, "security",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT, "postrouting",
        100, "srcnat",
    ),

    # Bridge namespace.
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "prerouting", -300, "dstnat",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "prerouting", -200, "filter",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "input", -200, "filter",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "forward", -200, "filter",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "output", 0, "brnf",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "output", 100, "out",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "postrouting", 200, "filter",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "postrouting", 300, "srcnat",
    ),

    # ARP and NETDEV.
    PriorityReference(
        "Other applications", frozenset({"arp"}), FILTER,
        "input", 0, "filter",
    ),
    PriorityReference(
        "Other applications", frozenset({"arp"}), FILTER,
        "output", 0, "filter",
    ),
    PriorityReference(
        "Other applications", frozenset({"netdev"}), FILTER,
        "ingress", 0, "filter",
    ),
    PriorityReference(
        "Other applications", frozenset({"netdev"}), FILTER,
        "egress", 0, "filter",
    ),
)


#: Known foreign-component registrations.
#: Sysadmin-owned entries are intentionally excluded.
FOREIGN_PRIORITY_REFERENCES = (
    # Netfilter: IPv4, IPv6 and INET.
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER,
        "prerouting", -225,
        description="SELinux first",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER,
        "prerouting", -200,
        description="Connection tracking",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT,
        "prerouting", -150,
        "mangle",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT,
        "postrouting", 50,
        "security",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT,
        "postrouting", 225,
        description="SELinux last",
    ),
    PriorityReference(
        "Netfilter", IP_FAMILIES, FILTER_NAT,
        "postrouting", 300,
        description="Connection-tracking helper",
    ),

    # Netfilter: bridge.
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "prerouting", -300, "dstnat",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "output", 100, "out",
    ),
    PriorityReference(
        "Netfilter", frozenset({"bridge"}), FILTER,
        "postrouting", 300, "srcnat",
    ),

    # Docker: IPv4 and IPv6.
    PriorityReference(
        "Docker", IP6_FAMILIES, FILTER,
        "prerouting", -300, "raw",
        "Raw priority where registered",
    ),
    PriorityReference(
        "Docker", IP6_FAMILIES, FILTER_NAT,
        "prerouting", -100, "dstnat",
    ),
    PriorityReference(
        "Docker", IP6_FAMILIES, FILTER_NAT,
        "postrouting", 100, "srcnat",
    ),

    # Libvirt: IPv4 and IPv6.
    PriorityReference(
        "Libvirt", IP6_FAMILIES, FILTER_NAT,
        "prerouting", -100, "dstnat",
    ),
    PriorityReference(
        "Libvirt", IP6_FAMILIES, FILTER_NAT,
        "postrouting", 100, "srcnat",
    ),

    # Other applications: generic filter chains.
    PriorityReference(
        "Other applications", ALL_FAMILIES, FILTER,
        "input", 0, "filter",
    ),
    PriorityReference(
        "Other applications", ALL_FAMILIES, FILTER,
        "forward", 0, "filter",
    ),
    PriorityReference(
        "Other applications", ALL_FAMILIES, FILTER,
        "output", 0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_NAT,
        "input", 0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_NAT,
        "output", 0, "filter",
    ),
    PriorityReference(
        "Other applications", IP_FAMILIES, IP_ROUTE,
        "output", 0, "filter",
    ),
)



class PriorityStatus(IntEnum):
    INVALID = 0
    VALID = 1
    RECOGNIZED = 2
    RECOMMENDED = 3


def is_valid_base_chain(
    family: str,
    chain_type: str,
    hook: str,
) -> bool:
    """Check kernel family/type/hook compatibility."""
    return hook in VALID_BASE_CHAIN_COMBINATIONS.get(
        family, {}
    ).get(chain_type, ())


def is_valid_priority(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> bool:
    """Check a base chain and its numeric priority.

    Any integer priority is accepted. Recognition and
    recommendation are handled by separate validators.
    """
    return (
        is_valid_base_chain(family, chain_type, hook)
        and isinstance(priority, int)
        and not isinstance(priority, bool)
    )


def get_standard_priority_keywords(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> tuple[str, ...]:
    """Return standard priority keywords matching this context.

    An empty tuple means the numeric priority has no matching
    standard keyword in the reference inventory.
    """
    if not is_valid_priority(
        family, chain_type, hook, priority
    ):
        return ()

    return tuple(dict.fromkeys(
        ref.keyword
        for ref in STANDARD_PRIORITY_REFERENCES
        if (
            family in ref.families
            and chain_type in ref.chain_types
            and hook == ref.hook
            and priority == ref.priority
            and ref.keyword is not None
        )
    ))


def is_recognized_priority(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> bool:
    """Check whether the priority has a standard keyword."""
    return bool(get_standard_priority_keywords(
        family, chain_type, hook, priority
    ))


def get_foreign_priority_references(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> tuple[PriorityReference, ...]:
    """Return matching foreign-component registrations."""
    if not is_valid_priority(
        family, chain_type, hook, priority
    ):
        return ()

    return tuple(
        ref
        for ref in FOREIGN_PRIORITY_REFERENCES
        if (
            family in ref.families
            and chain_type in ref.chain_types
            and hook == ref.hook
            and priority == ref.priority
        )
    )


def is_recommended_priority(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> bool:
    """Check whether a foreign component commonly uses it."""
    return bool(get_foreign_priority_references(
        family, chain_type, hook, priority
    ))


def validate_priority(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> PriorityStatus:
    """Classify a numeric priority from invalid to recommended."""
    if not is_valid_priority(
        family, chain_type, hook, priority
    ):
        return PriorityStatus.INVALID

    if is_recommended_priority(
        family, chain_type, hook, priority
    ):
        return PriorityStatus.RECOMMENDED

    if is_recognized_priority(
        family, chain_type, hook, priority
    ):
        return PriorityStatus.RECOGNIZED

    return PriorityStatus.VALID

# example call: describe_priority("inet", "filter", "prerouting", -200)
def describe_priority(
    family: str,
    chain_type: str,
    hook: str,
    priority: int,
) -> tuple[str, ...]:
    """Return descriptions of matching foreign registrations."""
    return tuple(
        f"{ref.owner}: {ref.description or ref.keyword or 'priority'}"
        for ref in get_foreign_priority_references(
            family, chain_type, hook, priority
        )
    )


# Foreign software component priorities.
#
# Tuple format:
#   (family, chain_type, hook, priority)
#
# "any" is used only for family-varying entries explicitly identified
# as such in PRIORITY.md.

_FOREIGN_PRIORITY_TUPLES = (
    # Netfilter
    ("bridge", "filter", "prerouting", -300),

    ("ip",   "filter", "prerouting", -225),
    ("ip6",  "filter", "prerouting", -225),
    ("inet", "filter", "prerouting", -225),

    ("ip",   "filter", "prerouting", -200),
    ("ip6",  "filter", "prerouting", -200),
    ("inet", "filter", "prerouting", -200),

    ("ip",   "filter", "prerouting", -150),
    ("ip6",  "filter", "prerouting", -150),
    ("inet", "filter", "prerouting", -150),
    ("ip",   "nat",    "prerouting", -150),
    ("ip6",  "nat",    "prerouting", -150),
    ("inet", "nat",    "prerouting", -150),

    ("ip",   "filter", "postrouting", 50),
    ("ip6",  "filter", "postrouting", 50),
    ("inet", "filter", "postrouting", 50),
    ("ip",   "nat",    "postrouting", 50),
    ("ip6",  "nat",    "postrouting", 50),
    ("inet", "nat",    "postrouting", 50),

    ("bridge", "filter", "output", 100),

    ("ip",   "filter", "postrouting", 225),
    ("ip6",  "filter", "postrouting", 225),
    ("inet", "filter", "postrouting", 225),
    ("ip",   "nat",    "postrouting", 225),
    ("ip6",  "nat",    "postrouting", 225),
    ("inet", "nat",    "postrouting", 225),

    ("bridge", "filter", "postrouting", 300),

    ("ip",   "filter", "postrouting", 300),
    ("ip6",  "filter", "postrouting", 300),
    ("inet", "filter", "postrouting", 300),
    ("ip",   "nat",    "postrouting", 300),
    ("ip6",  "nat",    "postrouting", 300),
    ("inet", "nat",    "postrouting", 300),

    # Docker
    ("ip",  "filter", "prerouting", -300),
    ("ip6", "filter", "prerouting", -300),

    ("ip",   "filter", "prerouting", -100),
    ("ip6",  "filter", "prerouting", -100),
    ("ip",   "nat",    "prerouting", -100),
    ("ip6",  "nat",    "prerouting", -100),

    ("ip",   "filter", "postrouting", 100),
    ("ip6",  "filter", "postrouting", 100),
    ("ip",   "nat",    "postrouting", 100),
    ("ip6",  "nat",    "postrouting", 100),

    # Libvirt shares the Docker priority positions.
    # Duplicate values are removed by get_foreign_priorities().

    # Third-party components: generic priority 0.
    *(
        (family, "filter", hook, 0)
        for family in ("ip", "ip6", "inet", "bridge", "arp")
        for hook in ("input", "forward", "output")
        if not (family == "arp" and hook == "forward")
    ),

    # Third-party IP-family NAT input/output and route output.
    *(
        (family, chain_type, hook, 0)
        for family in ("ip", "ip6", "inet")
        for chain_type, hook in (
            ("nat", "input"),
            ("nat", "output"),
            ("route", "output"),
        )
    ),
)


def get_foreign_priorities(family: str,
                           chain_type: str,
                           hook: str) -> tuple[int, ...]:
    """Return sorted, distinct foreign priority values for a 3-tuple."""
    return tuple(sorted({
        priority
        for ref_family, ref_type, ref_hook, priority
        in _FOREIGN_PRIORITY_TUPLES
        if (
            ref_family == family
            and ref_type == chain_type
            and ref_hook == hook
        )
    }))


# Standard priority names:
#
# Tuple format:
#   (family, chain_type, hook, priority, name)
#
# Entries are deliberately family/type/hook-specific.

STANDARD_PRIORITY_NAMES = (
    # IP, IPv6 and INET
    *(
        (family, chain_type, hook, priority, name)
        for family in ("ip", "ip6", "inet")
        for chain_type, hook, priority, name in (
            ("filter", "prerouting", -225, "SELinux first"),
            ("filter", "prerouting", -200, "conntrack"),
            ("filter", "prerouting", -150, "mangle"),
            ("nat",    "prerouting", -150, "mangle"),
            ("filter", "prerouting", -100, "dstnat"),
            ("nat",    "prerouting", -100, "dstnat"),

            ("filter", "input", 0, "filter"),
            ("filter", "forward", 0, "filter"),
            ("filter", "output", 0, "filter"),
            ("nat",    "input", 0, "filter"),
            ("nat",    "output", 0, "filter"),
            ("route",  "output", 0, "filter"),

            ("filter", "postrouting", 50, "security"),
            ("nat",    "postrouting", 50, "security"),
            ("filter", "postrouting", 100, "srcnat"),
            ("nat",    "postrouting", 100, "srcnat"),
            ("filter", "postrouting", 225, "SELinux last"),
            ("nat",    "postrouting", 225, "SELinux last"),
            ("filter", "postrouting", 300, "conntrack helper"),
            ("nat",    "postrouting", 300, "conntrack helper"),
        )
    ),

    # Bridge priority namespace
    ("bridge", "filter", "prerouting", -300, "dstnat"),
    ("bridge", "filter", "prerouting", -200, "filter"),
    ("bridge", "filter", "input", -200, "filter"),
    ("bridge", "filter", "forward", -200, "filter"),
    ("bridge", "filter", "output", -200, "filter"),
    ("bridge", "filter", "postrouting", -200, "filter"),

    ("bridge", "filter", "prerouting", 0, "brnf"),
    ("bridge", "filter", "input", 0, "brnf"),
    ("bridge", "filter", "forward", 0, "brnf"),
    ("bridge", "filter", "output", 0, "brnf"),
    ("bridge", "filter", "postrouting", 0, "brnf"),

    ("bridge", "filter", "output", 100, "out"),

    ("bridge", "filter", "prerouting", 200, "filter"),
    ("bridge", "filter", "input", 200, "filter"),
    ("bridge", "filter", "forward", 200, "filter"),
    ("bridge", "filter", "output", 200, "filter"),
    ("bridge", "filter", "postrouting", 200, "filter"),

    ("bridge", "filter", "postrouting", 300, "srcnat"),

    # Netdev priority namespace
    ("netdev", "filter", "ingress", 0, "filter"),
    ("netdev", "filter", "egress", 0, "filter"),
)


def get_priority_name(family: str,
                      chain_type: str,
                      hook: str,
                      priority: int,
                      max_offset: int = 10) -> str | None:
    """Resolve a priority to 'name' or 'name +/- offset'.

    Returns None when no standard priority name is within max_offset.
    """
    candidates = (
        (base_priority, name)
        for ref_family, ref_type, ref_hook, base_priority, name
        in STANDARD_PRIORITY_NAMES
        if (
            ref_family == family
            and ref_type == chain_type
            and ref_hook == hook
            and abs(priority - base_priority) <= max_offset
        )
    )

    matches = sorted(
        candidates,
        key=lambda item: (abs(priority - item[0]), item[0])
    )

    if not matches:
        return None

    base_priority, name = matches[0]
    offset = priority - base_priority

    if offset == 0:
        return name

    sign = "+" if offset > 0 else "-"
    return f"{name} {sign} {abs(offset)}"


def build_linux_priority_names() -> tuple[tuple[str, int, str], ...]:
    """Recreate the family-wide priority table from STANDARD_PRIORITY_NAMES.

    Keeps a single source of truth and removes duplicate
    (family, priority, name) anchors while preserving their order.
    """
    return tuple(dict.fromkeys(
        (family, priority, name)
        for (family, chain_type, hook, priority, name)
        in STANDARD_PRIORITY_NAMES
    ))


LINUX_PRIORITY_NAMES = build_linux_priority_names()


def get_linux_priority_anchors(family: str) -> tuple[tuple[int, str], ...]:
    """Return sorted (anchor, name) pairs for a family."""
    return tuple(sorted(
        (anchor, name)
        for ref_family, anchor, name in LINUX_PRIORITY_NAMES
        if ref_family == family
    ))


def format_priority_reference(
    family: str,
    priority: int,
    max_outside_offset: int = 10,
) -> str:
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("priority must be an integer")

    if (
        isinstance(max_outside_offset, bool)
        or not isinstance(max_outside_offset, int)
        or max_outside_offset < 0
    ):
        raise ValueError("max_outside_offset must be a non-negative integer")

    anchors = get_linux_priority_anchors(family)

    if not anchors:
        return str(priority)

    lowest, highest = anchors[0][0], anchors[-1][0]

    # Outside the outermost anchors, enforce the configured offset limit.
    if priority < lowest:
        anchor, name = anchors[0]
        if anchor - priority > max_outside_offset:
            return str(priority)

    elif priority > highest:
        anchor, name = anchors[-1]
        if priority - anchor > max_outside_offset:
            return str(priority)

    else:
        # Select the nearest anchor; ties favor the lower numeric anchor.
        anchor, name = min(
            anchors,
            key=lambda item: (abs(priority - item[0]), item[0]),
        )

    offset = priority - anchor

    if offset == 0:
        return f"({name}({anchor}))"

    sign = "+" if offset > 0 else "-"
    return f"({name}({anchor}){sign}{abs(offset)})"


def main():
    print("Valid('ip','filter','input'): %s" % is_valid_base_chain('ip','filter','input'))
    print("Valid('ip','filter','junk'): %s" % is_valid_base_chain('ip','filter','junk'))
    print("Valid('netdev','filter','ingress'): %s" % is_valid_base_chain('netdev','filter','ingress'))
    print("Valid('ip','route','output'): %s" % is_valid_base_chain('ip','route','output'))
    print("Valid('ip6','nat','input'): %s" % is_valid_base_chain('ip6','nat','input'))
    print("Valid('ip','filter','input'): %s" % is_valid_base_chain('ip','filter','input'))
    print("Valid('ip','filter','input'): %s" % is_valid_base_chain('ip','filter','input'))
    print("Valid('arp','filter','input'): %s" % is_valid_base_chain('arp','filter','input'))
    print("Valid('inet','filter','ingress'): %s" % is_valid_base_chain('inet','filter','ingress'))
    print("Valid('ip6','filter','ingress'): %s" % is_valid_base_chain('ip6','filter','ingress'))

    print("Valid('ip6','filter','prerouting',300): %s" % is_valid_priority('ip6','filter','prerouting',300))

    print("Pretty('ip6',300): %s" % format_priority_reference('ip6',300,10))

    print("Foreign('bridge','filter','output',201): %s" % str(get_foreign_priority_references('bridge','filter','output',101)))

    print("str(ip,100): %s\n" % format_priority_reference( 'ip', 100 ))

if __name__ == "__main__":
    raise SystemExit(main())
