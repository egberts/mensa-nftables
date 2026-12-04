
from collections.abc import Mapping

#: Kernel-supported base-chain combinations.
#: Mapping[family, Mapping[chain_type, hooks]]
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
    "arp": {
        "filter": ("input", "output"),
    },
    "bridge": {
        "filter": (
            "prerouting", "input", "forward",
            "output", "postrouting",
        ),
    },
    "netdev": {
        "filter": ("ingress", "egress"),
    },
}

def valid_base_chain(family: str, chain_type: str, hook: str) -> bool:
    return hook in VALID_BASE_CHAIN_COMBINATIONS.get(
        family, {}
    ).get(chain_type, ())
