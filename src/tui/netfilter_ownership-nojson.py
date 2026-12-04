#!/usr/bin/env python3
"""
Read-only Netfilter ownership registry and nftables inventory.

Purpose
-------
1. Maintain a declarative registry of independent software components that
   may own nftables tables, consume shared rulesets, or use Netfilter
   indirectly.
2. Inspect the currently visible nftables ruleset using native text output,
   base chains, hooks, priorities, policies, and regular chains.
3. Report matches between observed nftables objects and registry signatures.

The nft command is invoked without -j because the local nft binary may
have been built without JSON support. Python JSON is used only for the
optional --json report format.

Ownership contract
------------------
mensa-nftables owns only the tables it creates for itself. Tables belonging
to other software are external resources. This module is deliberately
read-only: it invokes nft only with "list" operations and provides no
mutation API.

Important
---------
A registered signature is an identification hint, not proof of ownership.
Some software changes table/chain names across versions or backends; some
components use iptables-nft and therefore appear in conventional ip/ip6
tables rather than a uniquely named table. Unknown signatures are reported
as unmatched rather than guessed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys

from dataclasses import asdict, dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Classification vocabulary
# ---------------------------------------------------------------------------

DEDICATED_TABLE_OWNER = "dedicated_table_owner"
SHARED_RULESET_CONSUMER = "shared_ruleset_consumer"
INDIRECT_NETFILTER_USER = "indirect_netfilter_user"

CLASSIFICATIONS = {
    DEDICATED_TABLE_OWNER,
    SHARED_RULESET_CONSUMER,
    INDIRECT_NETFILTER_USER,
}


# ---------------------------------------------------------------------------
# Declarative registry
# ---------------------------------------------------------------------------

@dataclass(frozen=True, order=True)
class TableSignature:
    """An exact nftables table identity: (family, table name)."""

    family: str
    name: str


@dataclass(frozen=True)
class SoftwareOwner:
    """
    Declarative description of a possible Netfilter participant.

    exact_tables:
        Table names commonly associated with the software. These are exact
        (family, name) matches and are only as reliable as the documented
        backend/version convention.

    table_name_patterns:
        Regexes applied to table names. Use sparingly; broad patterns can
        create false positives.

    chain_name_patterns:
        Regexes applied to chain names. A chain match is weaker evidence
        than an exact table match because chains can be shared or renamed.

    notes:
        Human-readable caveats about backend/version dependence.
    """

    software: str
    classification: str
    exact_tables: tuple[TableSignature, ...] = ()
    table_name_patterns: tuple[str, ...] = ()
    chain_name_patterns: tuple[str, ...] = ()
    notes: str = ""

    def __post_init__(self) -> None:
        if self.classification not in CLASSIFICATIONS:
            raise ValueError(
                f"Unsupported classification: {self.classification}"
            )


REGISTRY: tuple[SoftwareOwner, ...] = (
    # Dedicated table owners
    SoftwareOwner(
        software="Docker",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(
            TableSignature("ip", "docker-bridges"),
            TableSignature("ip6", "docker-bridges"),
        ),
        notes=(
            "Native nftables backend. The table names are associated with "
            "that backend; other Docker versions/configurations may use "
            "iptables-nft or iptables-legacy instead."
        ),
    ),
    SoftwareOwner(
        software="Libvirt",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(TableSignature("ip", "libvirt_network"),),
        notes=(
            "Common native nftables table used by libvirt network "
            "firewalling; backend and version dependent."
        ),
    ),
    SoftwareOwner(
        software="LXD",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(TableSignature("inet", "lxd"),),
        notes=(
            "Managed bridge firewalling. Treat this table name as a "
            "candidate signature, not a universal invariant."
        ),
    ),
    SoftwareOwner(
        software="Incus",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(TableSignature("inet", "incus"),),
        notes=(
            "Managed bridge firewalling. Treat this table name as a "
            "candidate signature, not a universal invariant."
        ),
    ),
    SoftwareOwner(
        software="Podman / Netavark",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(
            TableSignature("ip", "netavark"),
            TableSignature("ip6", "netavark"),
        ),
        notes=(
            "Netavark backend table convention; inspect the actual host "
            "ruleset because backend/version behavior can differ."
        ),
    ),
    SoftwareOwner(
        software="firewalld",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(TableSignature("inet", "firewalld"),),
        notes="Native nftables backend; other firewalld backends differ.",
    ),
    SoftwareOwner(
        software="Tailscale",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(
            TableSignature("inet", "tailscale"),
            TableSignature("ip", "tailscale"),
            TableSignature("ip6", "tailscale"),
        ),
        table_name_patterns=(r"^tailscale(?:[-_].*)?$", r"^ts(?:[-_].*)?$"),
        chain_name_patterns=(
            r"^ts-(?:input|forward|postrouting)$",
            r"^tailscale(?:[-_].*)$",
        ),
        notes=(
            "Names and implementation vary by Tailscale version and "
            "Netfilter mode. Chain-name matches are heuristic only."
        ),
    ),
    SoftwareOwner(
        software="Kubernetes kube-proxy",
        classification=DEDICATED_TABLE_OWNER,
        exact_tables=(
            TableSignature("ip", "kube-proxy"),
            TableSignature("ip6", "kube-proxy"),
        ),
        notes=(
            "Applies when kube-proxy uses its nftables mode; other proxy "
            "modes have different signatures."
        ),
    ),
    SoftwareOwner(
        software="Calico",
        classification=DEDICATED_TABLE_OWNER,
        table_name_patterns=(r"^cali(?:[-_].*)?$",),
        chain_name_patterns=(r"^cali(?:[-_].*)?$",),
        notes=(
            "Calico signatures depend on dataplane and release. A cali "
            "chain-name match is suggestive, not definitive ownership proof."
        ),
    ),

    # Shared-ruleset consumers
    SoftwareOwner(
        software="Fail2ban",
        classification=SHARED_RULESET_CONSUMER,
        table_name_patterns=(r"^f2b(?:[-_].*)?$",),
        chain_name_patterns=(r"^(?:f2b|fail2ban)(?:[-_].*)?$",),
        notes=(
            "May create chains or insert rules into tables managed by "
            "another firewall component. Exact layout depends on action "
            "and backend."
        ),
    ),
    SoftwareOwner(
        software="UFW",
        classification=SHARED_RULESET_CONSUMER,
        chain_name_patterns=(r"^ufw(?:[-_].*)?$",),
        notes=(
            "Usually manages rules through iptables-compatible commands; "
            "with iptables-nft, those rules are represented in nftables."
        ),
    ),

    # Indirect Netfilter users
    SoftwareOwner(
        software="OpenVPN",
        classification=INDIRECT_NETFILTER_USER,
        notes=(
            "May invoke administrator-supplied scripts or plugins that "
            "install firewall rules; no universal nftables table signature."
        ),
    ),
    SoftwareOwner(
        software="WireGuard / wg-quick",
        classification=INDIRECT_NETFILTER_USER,
        notes=(
            "wg-quick hooks such as PostUp and PostDown may install "
            "firewall rules. WireGuard itself does not require a dedicated "
            "nftables table."
        ),
    ),
    SoftwareOwner(
        software="systemd-networkd",
        classification=INDIRECT_NETFILTER_USER,
        notes=(
            "NFTSet= can populate elements in pre-existing nftables sets. "
            "It does not thereby own the containing table or rules."
        ),
    ),
    SoftwareOwner(
        software="iptables-nft / ip6tables-nft",
        classification=INDIRECT_NETFILTER_USER,
        notes=(
            "Compatibility frontend. Rules appear in nftables, commonly "
            "inside conventional ip/ip6 tables; table names alone do not "
            "identify which application requested the rules."
        ),
    ),
)


# ---------------------------------------------------------------------------
# Read-only nftables inspection
# ---------------------------------------------------------------------------


def run_read_only_nft_text(*arguments: str) -> str:
    """
    Run a native-text nft list operation.

    The helper intentionally accepts only the read-only 'list' verb.
    -a includes rule/chain handles where supported; it does not request
    nft's optional JSON output support.
    """
    if not arguments or arguments[0] != "list":
        raise ValueError("Only nft 'list' operations are permitted")

    nft = shutil.which("nft")
    if nft is None:
        raise RuntimeError("'nft' executable not found")

    command = [nft, "-a", *arguments]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Timed out running: {' '.join(command)}") from exc
    except OSError as exc:
        raise RuntimeError(f"Cannot execute nft: {exc}") from exc

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(
            f"Read-only nft command failed ({completed.returncode}): {detail}"
        )

    return completed.stdout


def _brace_delta(line: str) -> int:
    """
    Count structural braces, ignoring braces inside quoted strings/comments.

    nft list output is line-oriented, but expressions and quoted strings can
    contain punctuation. This small scanner is deliberately not a full nft
    lexer; it only tracks block boundaries.
    """
    delta = 0
    quote = False
    escaped = False

    for char in line:
        if escaped:
            escaped = False
            continue
        if quote and char == "\\":
            escaped = True
            continue
        if char == '"':
            quote = not quote
            continue
        if not quote and char == '#':
            break
        if not quote:
            if char == '{':
                delta += 1
            elif char == '}':
                delta -= 1

    return delta


def inventory_ruleset(text: str) -> list[dict[str, Any]]:
    """
    Parse the structural portions of `nft -a list ruleset` output.

    This is intentionally a conservative structural parser, not a complete
    nftables grammar. It inventories table/chain/set/map/flowtable blocks and
    base-chain metadata. Rule counts are counts of non-metadata, non-empty
    lines inside a chain; unusual multiline rule formatting can affect them.
    """
    tables: dict[tuple[str, str], dict[str, Any]] = {}

    table_re = re.compile(r"^\s*table\s+(\S+)\s+(\S+)\s*\{")
    chain_re = re.compile(r"^\s*chain\s+(\S+)\s*\{")
    object_res = {
        "sets": re.compile(r"^\s*set\s+(\S+)\s*\{"),
        "maps": re.compile(r"^\s*map\s+(\S+)\s*\{"),
        "flowtables": re.compile(r"^\s*flowtable\s+(\S+)\s*\{"),
    }
    type_re = re.compile(
        r"\btype\s+(\S+)\s+hook\s+(\S+)\s+"
        r"priority\s+([^;]+);"
    )
    policy_re = re.compile(r"\bpolicy\s+(\S+)\s*;")
    handle_re = re.compile(r"#\s*handle\s+(\d+)\b")

    depth = 0
    table_key: tuple[str, str] | None = None
    table_depth: int | None = None
    chain_record: dict[str, Any] | None = None
    chain_depth: int | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        # A closing brace ends the block at its current depth. Process
        # declarations/metadata before applying this line's brace delta.
        if chain_record is not None:
            metadata = type_re.search(line)
            if metadata:
                chain_record["type"] = metadata.group(1)
                chain_record["hook"] = metadata.group(2)
                chain_record["prio"] = metadata.group(3).strip()
            policy = policy_re.search(line)
            if policy:
                chain_record["policy"] = policy.group(1)
            handle = handle_re.search(line)
            if handle:
                chain_record["handle"] = int(handle.group(1))

            is_chain_header = bool(chain_re.match(line))
            is_chain_metadata = bool(metadata or policy)
            is_closing = line.startswith("}")
            if (
                depth == chain_depth
                and not is_chain_header
                and not is_chain_metadata
                and not is_closing
                and not line.startswith("comment ")
            ):
                # Native nft output normally emits one rule per line.
                # Keep this explicitly approximate rather than parsing rules.
                chain_record["_rule_count"] += 1

        table_match = table_re.match(line)
        if table_match:
            family, name = table_match.groups()
            table_key = (family, name)
            tables.setdefault(
                table_key,
                {
                    "family": family,
                    "name": name,
                    "handle": None,
                    "flags": [],
                    "chains": [],
                    "sets": [],
                    "maps": [],
                    "flowtables": [],
                    "rule_count": 0,
                },
            )
            table_depth = depth + 1
            handle = handle_re.search(line)
            if handle:
                tables[table_key]["handle"] = int(handle.group(1))

        elif table_key is not None and depth == table_depth:
            if line.startswith("flags "):
                tables[table_key]["flags"] = [
                    flag.strip() for flag in line[6:].rstrip(";").split(",")
                ]

            chain_match = chain_re.match(line)
            if chain_match:
                chain_record = {
                    "name": chain_match.group(1),
                    "type": None,
                    "hook": None,
                    "prio": None,
                    "policy": None,
                    "dev": None,
                    "handle": None,
                    "_rule_count": 0,
                }
                chain_depth = depth + 1
                handle = handle_re.search(line)
                if handle:
                    chain_record["handle"] = int(handle.group(1))
                tables[table_key]["chains"].append(chain_record)
            else:
                for field_name, pattern in object_res.items():
                    match = pattern.match(line)
                    if match:
                        tables[table_key][field_name].append(match.group(1))
                        break

        delta = _brace_delta(raw_line)
        new_depth = depth + delta

        if chain_record is not None and chain_depth is not None:
            if new_depth < chain_depth:
                tables[table_key]["rule_count"] += chain_record["_rule_count"]
                chain_record.pop("_rule_count", None)
                chain_record = None
                chain_depth = None

        if table_depth is not None and new_depth < table_depth:
            table_key = None
            table_depth = None

        depth = new_depth

    # Be tolerant of truncated output, preserving records parsed so far.
    if chain_record is not None and table_key is not None:
        tables[table_key]["rule_count"] += chain_record["_rule_count"]
        chain_record.pop("_rule_count", None)

    return sorted(
        tables.values(),
        key=lambda item: (item["family"], item["name"]),
    )


# ---------------------------------------------------------------------------
# Signature matching
# ---------------------------------------------------------------------------

def _matches_any_pattern(value: str, patterns: tuple[str, ...]) -> list[str]:
    matches = []
    for pattern in patterns:
        if re.search(pattern, value):
            matches.append(pattern)
    return matches


def match_registry(
    registry: tuple[SoftwareOwner, ...],
    tables: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Match registry entries to observed table/chain names.

    A match is evidence only. The caller must not infer that an unmatched
    table is safe to modify, or that a heuristic chain match proves owner
    identity.
    """
    findings = []

    for owner in registry:
        matched = []

        exact_signatures = {
            (signature.family, signature.name)
            for signature in owner.exact_tables
        }

        for table in tables:
            family = table["family"]
            table_name = table["name"]
            evidence = []

            if (family, table_name) in exact_signatures:
                evidence.append("exact_table_signature")

            table_pattern_matches = _matches_any_pattern(
                table_name, owner.table_name_patterns
            )
            if table_pattern_matches:
                evidence.append("table_name_pattern")

            chain_matches = []
            for chain in table["chains"]:
                chain_name = chain.get("name") or ""
                patterns = _matches_any_pattern(
                    chain_name, owner.chain_name_patterns
                )
                if patterns:
                    chain_matches.append(
                        {
                            "chain": chain_name,
                            "patterns": patterns,
                        }
                    )

            if chain_matches:
                evidence.append("chain_name_pattern")

            if evidence:
                matched.append(
                    {
                        "family": family,
                        "table": table_name,
                        "evidence": evidence,
                        "matching_chains": chain_matches,
                    }
                )

        findings.append(
            {
                "software": owner.software,
                "classification": owner.classification,
                "expected_tables": [
                    asdict(signature)
                    for signature in owner.exact_tables
                ],
                "matches": matched,
                "match_status": (
                    "matched" if matched else "no_signature_match"
                ),
                "notes": owner.notes,
            }
        )

    return findings


# ---------------------------------------------------------------------------
# Report assembly and presentation
# ---------------------------------------------------------------------------

def discover() -> dict[str, Any]:
    """Build the static ownership registry and dynamic table inventory."""
    nft_text = run_read_only_nft_text("list", "ruleset")
    tables = inventory_ruleset(nft_text)

    return {
        "schema_version": 1,
        "ownership_policy": {
            "foreign_tables_are_read_only": True,
            "mensa_must_not_modify_foreign_tables": True,
            "software_presence_assumed": True,
        },
        "registry": [
            {
                "software": owner.software,
                "classification": owner.classification,
                "expected_tables": [
                    asdict(signature)
                    for signature in owner.exact_tables
                ],
                "table_name_patterns": list(owner.table_name_patterns),
                "chain_name_patterns": list(owner.chain_name_patterns),
                "notes": owner.notes,
            }
            for owner in REGISTRY
        ],
        "inventory": {
            "table_count": len(tables),
            "tables": tables,
        },
        "matches": match_registry(REGISTRY, tables),
    }


def print_report(report: dict[str, Any]) -> None:
    print("Netfilter ownership inventory")
    print("=" * 78)
    print("Policy: foreign tables are inspection-only; no mutation is performed.")
    print()

    print("Observed nftables tables")
    print("-" * 78)
    if not report["inventory"]["tables"]:
        print("  No tables found.")
    for table in report["inventory"]["tables"]:
        print(
            f"  {table['family']:<8} {table['name']:<28} "
            f"chains={len(table['chains']):<3} "
            f"rules={table['rule_count']}"
        )
        for chain in table["chains"]:
            if chain["hook"] is not None:
                print(
                    "      base chain "
                    f"{chain['name']}: type={chain['type']} "
                    f"hook={chain['hook']} prio={chain['prio']} "
                    f"policy={chain['policy']}"
                )

    print()
    print("Registered software participants")
    print("-" * 78)

    for finding in report["matches"]:
        print(
            f"  {finding['software']}: "
            f"{finding['classification']}"
        )
        if finding["matches"]:
            for match in finding["matches"]:
                evidence = ", ".join(match["evidence"])
                print(
                    f"      MATCH {match['family']} "
                    f"{match['table']} [{evidence}]"
                )
                for chain in match["matching_chains"]:
                    print(f"          chain: {chain['chain']}")
        else:
            print("      No registered signature observed.")
        print(f"      {finding['notes']}")

    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only registry and inventory of independent "
            "Netfilter participants."
        )
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the complete registry and inventory as JSON.",
    )
    args = parser.parse_args()

    try:
        report = discover()
    except (RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
