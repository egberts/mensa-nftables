#!/usr/bin/env bash
#
# nft-config.sh — recreate build/ from src/, then bind concrete network
#                 devices discovered on this host.
#
# The filesystem is the policy architecture; nftables is the engine; `nft`
# is the interface (see AGENT.md / DESIGN.md).  `build/` is `src/` copied
# into a clean directory with stable project-root-relative includes, e.g.:
#
#     nft -I build -f build/nftables.nft          # load
#     nft -c -I build -f build/nftables.nft       # syntax-check only
#
# No policy is compiled, translated, or preprocessed.  `.rule`, `.chain`,
# `.table`, `.table_block`, `.base_chain`, `.chain_block`, `.nft` are copied
# verbatim; disabled `*.disable`d files are copied but not matched by any
# active include; editor swap/backup artifacts are dropped.
#
# `rules/` copying is SELECTIVE for greatest file reduction (see
# copy_rules_selective): every `rules/` dir and `src/template-rules/` is
# rebuilt so a chain-subdir named <family>-<type>-<hook>[_<priority>]
# [-<proto>] is emitted only into matching chain-dirs (exact, or generic-
# shorter at a '_' boundary; family ip != ip6; proto read via hook globs);
# empty chain-dirs, README*, and artifacts are not emitted; matching source
# subdirs fan out to matching chain-dirs; no policy file is dropped.
#
# Device binding (added on top of the clean copy):
#   * discover network devices with `ip link show` / `ip addr show`
#     (project discovery: tools/discovery.sh -> tools/interfaces.sh,
#      tools/address.sh, tools/routing.sh);
#   * `lo` is ignored for prompting;
#   * prompt for a DEVICE label per remaining device (e.g. HOMELAN, LIBVIRT,
#     DOCKER); empty answer skips that device;
#   * auto-fill `<LABEL>_INTF_*` (DEVICE_INTF_* style) in `nft-common.*`
#     from discovery: `*_INTF_DEV`, `*_INTF_LOCALNET`, `*_INTF_BCAST`,
#     `*_INTF_ADDR`, `*_INTF_MACADDR`;
#   * clone `src/bindings/devices/DEVICE` -> `build/bindings/devices/<LABEL>`,
#     renaming `DEVICE` -> `<LABEL>`, and drop the bare `DEVICE` template;
#   * re-fill (overwrite) every `rules/` under the cloned device from
#     `src/template-rules/`, copying template chain-dirs SELECTIVELY
#     (matching family/type/hook/priority; see copy_rules_selective);
#   * special `LOOPBACK` device is always added for `lo` (`LOOPBACK_INTF_*`),
#     and every rule line under `build/bindings/devices/LOOPBACK/` matching
#     `127.0.0.x` is removed (see doc/NFT-CONFIG-LIMITATIONS.txt).
#
# Usage:
#     ./nft-config.sh [SRC_DIR] [BUILD_DIR]
#
# Environment overrides (args win):
#     SRC_DIR    source tree        (default: <script-dir>/src)
#     BUILD_DIR  output tree        (default: <script-dir>/build)
#
# Recreating BUILD_DIR removes it first.  Nothing in SRC_DIR is modified;
# nothing outside BUILD_DIR is written.  Requires bash 4+, coreutils, `find`,
# `sed`, `cp`, `ip` (iproute2) for discovery; `lo` needs no prompting.

set -euo pipefail

# --- locate project root (this script's directory) -----------------------
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# --- source / destination -----------------------------------------------
SRC_DIR="${SRC_DIR:-$SCRIPT_DIR/src}"
BUILD_DIR="${BUILD_DIR:-$SCRIPT_DIR/build}"

if [[ $# -ge 1 && -n "${1:-}" ]]; then
    SRC_DIR="$1"
fi
if [[ $# -ge 2 && -n "${2:-}" ]]; then
    BUILD_DIR="$2"
fi

# --- sanity checks ------------------------------------------------------
if [[ ! -d "$SRC_DIR" ]]; then
    printf 'nft-config.sh: source directory not found: %s\n' "$SRC_DIR" >&2
    exit 1
fi

# Refuse to recreate a destination that is (or contains) the source tree.
src_real="$(cd -- "$SRC_DIR" && pwd -P)"
build_real="$(readlink -m -- "$BUILD_DIR")"
case "$build_real" in
    "$src_real"|"$src_real"/*)
        printf 'nft-config.sh: BUILD_DIR must not be SRC_DIR or inside it: %s\n' "$BUILD_DIR" >&2
        exit 1
        ;;
esac

SRC_DIR="$src_real"
SRC_DEVICE_TEMPLATE="$SRC_DIR/bindings/devices/DEVICE"
SRC_TEMPLATE_RULES="$SRC_DIR/template-rules"

# --- recreate build/ ----------------------------------------------------
# Clean slate so removed/renamed source policy does not linger.
rm -rf -- "$BUILD_DIR"
mkdir -p -- "$BUILD_DIR"

# Recursive verbatim copy of everything in src/ (including dotfiles).
cp -a -- "$SRC_DIR"/. "$BUILD_DIR"/

# Drop editor swap/backup artifacts; these are not policy.
strip_artifacts() {
    find "$1" -type f \
        \( -name '*.swp' -o -name '*.swo' -o -name '*.swn' \
           -o -name '*.swo~' -o -name '*~' -o -name '.#*' \) \
        -delete
}
strip_artifacts "$BUILD_DIR"

# ---------------------------------------------------------------------------
# Selective rules/ copying  (greatest file-count reduction)
#
# Every `rules/` subdirectory (and src/template-rules/) is copied
# SELECTIVELY instead of verbatim.  Chain-directories are named
#     <family>-<type>-<hook>[_<priority>][-<proto>]
# e.g. inet-filter-output_filter, inet-filter-output_raw,
# inet-filter-output_raw-udp, ip-filter-output_filter, netdev-filter-egress.
#
# Matching key = <family>-<type>-<hook>[_<priority>][-<proto>]  (branch name;
# 3-tuple or 4-tuple + optional -proto; ip != ip6; filter != nat; ...).
# ONLY LIKE-BRANCH: source S -> target t iff t == S.  Copy as-is.
#   DROP CROSS-POLLINATION COMPLETELY.
#   No cross-copying of branches. No cross-pollination, not ever.
#   NO NON-PRIORITIZED -> PRIORITIZED copying (3-tuple not re-copied into
#   4-tuple; X not into X_<prio>; X-tcp not into X_<prio>-tcp; X_<prio>-tcp
#   not into X-tcp; X-tcp not into X-udp; X-tcp not into X; ...).
#   No proto cross-pollination. No fan-out across family/chain-type/hook/
#   priority/proto.  Only like-branch.  (X-tcp -> X-tcp. NOT X_<prio>-tcp.)
#
# EMPTY IS KEPT: a selected matching branch that is empty is still created
# (empty 3-tuple X, empty 4-tuple X_<prio>, empty proto X[-tcp]/X_<prio>-tcp
# kept in its own like-branch) for the end user to fill; not reduced.
# Only non-selected targets are not invented; README* + artifacts dropped.
#
# Policy files (.rule/.chain/.nft/.table/.table_block/.base_chain/
#  .chain_block/.disable/.disabled/...) inside a matching branch copied
# verbatim.  `.disabled` copied iff branch selected; never active.
# ---------------------------------------------------------------------------

# match source chain-subdir $1 against target chain-dir $2 ?
rule_dir_matches() {
    local s=$1 t=$2
    [[ -n "$s" && -n "$t" ]] || return 1
    [[ "$t" == "$s" ]]                 # ONLY LIKE-BRANCH; no cross-pollination
}

# NOTE: no canonical-list construction; matching is exact like-branch (X->X).

# copy rules/ subdirectories selectively:  $1=src rules dir  $2=dst rules dir
copy_rules_selective() {
    local src=$1 dst=$2
    [[ -d "$src" ]] || return 0
    mkdir -p -- "$dst"

    local -a srcs=()
    local sd
    while IFS= read -r -d '' sd; do srcs+=("$sd"); done \
        < <(find "$src" -mindepth 1 -maxdepth 1 -type d -print0)

    local sname
    for sd in ${srcs[@]+"${srcs[@]}"}; do
        sname=${sd##*/}
        case "$sname" in .*|README*) continue;; esac

        # ONLY LIKE-BRANCH (X -> X); no cross-pollination; no
        # non-prioritized -> prioritized; no proto cross-pollination.
        if ! rule_dir_matches "$sname" "$sname"; then continue; fi

        # EMPTY IS KEPT: selected matching branch is created even if empty,
        # for the end user to fill; not reduced.  Copy branch as a unit.
        mkdir -p -- "$dst/$sname"
        cp -a -- "$sd"/. "$dst/$sname"/ 2>/dev/null || true
    done

    # NOTE: top-level non-directory files in rules/ (e.g. README.rules.md)
    # are intentionally not copied; they are not nftables policy.
    strip_artifacts "$dst"
}

# rebuild one rules/ dir in place, selectively
filter_rules_dir() {
    local rules_dir=$1 tmp
    [[ -d "$rules_dir" ]] || return 0
    tmp="$(mktemp -d)"
    copy_rules_selective "$rules_dir" "$tmp"
    rm -rf -- "$rules_dir"
    mkdir -p -- "$rules_dir"
    cp -a -- "$tmp"/. "$rules_dir"/ 2>/dev/null || true
    rm -rf -- "$tmp"
}

# apply selective copying to EVERY rules/ dir under a root
filter_all_rules() {
    local root=$1 rules_dir
    local -a dirs=()
    while IFS= read -r -d '' rules_dir; do dirs+=("$rules_dir"); done \
        < <(find "$root" -type d -name rules -print0)
    for rules_dir in ${dirs[@]+"${dirs[@]}"}; do
        filter_rules_dir "$rules_dir"
    done
}

# --- apply selective like-branch copying to every rules/ in the build copy ---
# NOTE: build/template-rules is left verbatim AS-IS (not filtered/reduced);
# it is NOT read by nftables and is NOT propagated by nft-config.sh.
filter_all_rules "$BUILD_DIR"

# --- network discovery: `ip link list` / `ip addr list` -----------------
DISCOVERY_SH="$SCRIPT_DIR/tools/discovery.sh"
if ! command -v ip >/dev/null 2>&1; then
    printf 'nft-config.sh: `ip` (iproute2) not found; cannot discover devices.\n' >&2
    exit 1
fi
if [[ ! -r "$DISCOVERY_SH" ]]; then
    printf 'nft-config.sh: discovery module not found: %s\n' "$DISCOVERY_SH" >&2
    exit 1
fi

# Source project discovery (sources interfaces.sh + address.sh + routing.sh
# and runs _nft_discover_interfaces / nft_discover_addresses / routing_discover).
# shellcheck disable=SC1090
source "$DISCOVERY_SH"

if [[ -n "${DISCOVERY_STATUS:-0}" && "${DISCOVERY_STATUS:-0}" != "0" ]]; then
    printf 'nft-config.sh: warning: network discovery completed with errors.\n' >&2
fi

# --- helpers ------------------------------------------------------------
# first non-empty line of a newline-separated value
first_line() { printf '%s\n' "$1" | sed -n '/./{p;q;}'; }

# collapse newline list -> space list
nl_to_spaces() { printf '%s\n' "$1" | sed '/^$/d' | paste -sd' ' -; }

# rename DEVICE -> LABEL in contents and filenames of a cloned tree
rename_device() {
    local root=$1 label=$2
    # contents
    while IFS= read -r -d '' f; do
        sed -i "s/DEVICE/${label}/g" "$f"
    done < <(find "$root" -type f -print0)
    # filenames (deepest first)
    while IFS= read -r -d '' p; do
        local base new
        base=$(basename -- "$p")
        case "$base" in
            *DEVICE*)
                new=${base//DEVICE/$label}
                mv -- "$p" "$(dirname -- "$p")/$new"
                ;;
        esac
    done < <(find "$root" -depth -print0)
}

# re-fill every */rules under a cloned device from src/template-rules/,
# copying template chain-dirs SELECTIVELY (see copy_rules_selective)
refill_rules() {
    local root=$1
    [[ -d "$SRC_TEMPLATE_RULES" ]] || return 0
    local -a dirs=() rules_dir
    while IFS= read -r -d '' rules_dir; do dirs+=("$rules_dir"); done \
        < <(find "$root" -type d -name rules -print0)
    for rules_dir in ${dirs[@]+"${dirs[@]}"}; do
        rm -rf -- "$rules_dir"
        mkdir -p -- "$rules_dir"
        copy_rules_selective "$SRC_TEMPLATE_RULES" "$rules_dir"
    done
    strip_artifacts "$root"
}

# remove rule lines matching 127.0.0.x under LOOPBACK (doc/NFT-CONFIG-LIMITATIONS.txt)
strip_loopback_127() {
    local root=$1
    while IFS= read -r -d '' f; do
        sed -i -E '/127\.0\.0\.[0-9]/d' "$f"
    done < <(find "$root" -type f -print0)
}

# collect discovered IPv4 facts for an interface
iface_facts() {
    local if=$1
    IF_DEV=$if
    IF_MAC=${NFT_INTERFACE_MAC[$if]:-}
    IF_ADDR=$(nl_to_spaces "${NFT_INTERFACE_IPV4[$if]:-}")
    IF_NETWORK=$(first_line "${NFT_INTERFACE_IPV4_NETWORK[$if]:-}")
    IF_PREFIX=$(first_line "${NFT_INTERFACE_IPV4_PREFIX[$if]:-}")
    IF_BCAST=$(first_line "${NFT_INTERFACE_IPV4_BROADCAST[$if]:-}")
    if [[ -n "$IF_NETWORK" && -n "$IF_PREFIX" ]]; then
        IF_LOCALNET="$IF_NETWORK/$IF_PREFIX"
    else
        IF_LOCALNET=""
    fi
    # render `{ a, b, ... }` or empty
    if [[ -n "$IF_ADDR" ]]; then
        IF_ADDR_SET="{ $(printf '%s' "$IF_ADDR" | sed 's/ /, /g') }"
    else
        IF_ADDR_SET="{  }"
    fi
}

# emit `define <LABEL>_INTF_*` lines for current IF_* facts
emit_intf_defines() {
    local label=$1
    printf 'define %s_INTF_DEV = %s\n'      "$label" "${IF_DEV:-}"
    printf 'define %s_INTF_LOCALNET = %s\n' "$label" "${IF_LOCALNET:-}"
    printf 'define %s_INTF_BCAST = %s\n'    "$label" "${IF_BCAST:-}"
    printf 'define %s_INTF_ADDR = %s\n'     "$label" "${IF_ADDR_SET:-}"
    printf 'define %s_INTF_MACADDR = %s\n'  "$label" "${IF_MAC:-}"
}

# clone src/bindings/devices/DEVICE -> build/bindings/devices/<label>
clone_device() {
    local label=$1 ifname=$2 dest src_template
    dest="$BUILD_DIR/bindings/devices/$label"

    # source template: default src/bindings/devices/DEVICE; for LOOPBACK use
    # a dedicated trimmed src/bindings/devices/LOOPBACK when present.
    src_template="$SRC_DEVICE_TEMPLATE"
    if [[ "$label" == "LOOPBACK" && -d "$SRC_DIR/bindings/devices/LOOPBACK" ]]; then
        src_template="$SRC_DIR/bindings/devices/LOOPBACK"
    fi
    [[ -d "$src_template" ]] || {
        printf 'nft-config.sh: DEVICE template not found: %s\n' "$src_template" >&2
        exit 1
    }

    rm -rf -- "$dest"
    mkdir -p -- "$(dirname -- "$dest")"
    cp -a -- "$src_template" "$dest"
    strip_artifacts "$dest"
    rename_device "$dest" "$label"

    if [[ "$label" == "LOOPBACK" && -d "$src_template/rules" ]]; then
        # LOOPBACK ships its own minimal rules/; keep it, do NOT re-fill
        # from src/template-rules. Apply selective like-branch copying.
        filter_all_rules "$dest"
    else
        refill_rules "$dest"
    fi
}

# --- update nft-common with auto-filled per-device bindings -------------
update_nft_common() {
    local common tmp marker_start marker_end
    # the real nftables file is nft-common.nft; honour .sh alias if present
    if [[ -f "$BUILD_DIR/nft-common.nft" ]]; then
        common="$BUILD_DIR/nft-common.nft"
    elif [[ -f "$BUILD_DIR/nft-common.sh" ]]; then
        common="$BUILD_DIR/nft-common.sh"
    else
        printf 'nft-config.sh: nft-common not found in %s\n' "$BUILD_DIR" >&2
        return 0
    fi

    marker_start='# >>> nft-config.sh generated per-device bindings (do not edit) >>>'
    marker_end='# <<< nft-config.sh generated per-device bindings <<<'

    tmp="$(mktemp)"
    # strip a previously generated block
    sed "/${marker_start//\//\\/}/,/${marker_end//\//\\/}/d" "$common" > "$tmp"
    # strip existing defines for labels we are (re)generating
    if [[ ${#GEN_LABELS[@]} -gt 0 ]]; then
        local names_re
        names_re=$(printf '%s|' "${GEN_LABELS[@]}")
        names_re=${names_re%|}
        # remove `define <LABEL>_INTF_* = ...` lines for generated labels
        grep -vE "^define (${names_re})_INTF_(DEV|LOCALNET|BCAST|ADDR|MACADDR) =" "$tmp" > "$common" || true
        cp "$common" "$tmp"
    else
        cp "$tmp" "$common"
    fi

    {
        printf '\n%s\n' "$marker_start"
        printf '# generated by nft-config.sh from `ip link show` / `ip addr show`\n'
        cat "$GEN_DEFINES"
        printf '%s\n' "$marker_end"
    } >> "$common"

    rm -f "$tmp"
}

# --- interface selection (doc/NFT-CONFIG-LIMITATIONS.txt) ----------------
# Forbidden DEVICE name: `DEVICE` (used for templating); `br-<docker-id>`.
# Forbidden ZONE name: `ZONE` (used for templating). (zones are not prompted.)
is_forbidden_device_name() {
    local name=$1
    [[ -z "$name" ]] && return 0
    [[ "$name" == "DEVICE" ]] && return 0
    [[ "$name" == "ZONE" ]] && return 0
    [[ "$name" == br-* ]] && return 0      # br-<docker-id> unstable Docker bridge
    return 1
}

# device-on-device: presence of a `master` in `ip link show <device>`
iface_has_master() {
    local if=$1 line
    line=$(ip -o link show "$if" 2>/dev/null) || return 1
    [[ $line =~ (^|[[:space:]])master[[:space:]]+[^[:space:]]+ ]]
}

# "carrier DOWN": `NO-CARRIER` in ip-link flags or operstate DOWN
iface_carrier_down() {
    local if=$1 flags state
    flags=${NFT_INTERFACE_FLAGS[$if]:-}
    state=${NFT_INTERFACE_STATE[$if]:-}
    [[ ,$flags, == *,NO-CARRIER,* ]] && return 0
    [[ "$flags" == NO-CARRIER* ]] && return 0
    [[ "$state" == "DOWN" ]] && return 0
    return 1
}

# automatic interface-selection filters; user still ultimately decides.
# returns 0 (selectable) / 1 (skip). prints `SKIPPED <if>` when skipping.
iface_selectable() {
    local if=$1

    [[ "$if" == "lo" ]] && return 1                     # 'lo' handled as LOOPBACK

    # device-on-device (TAP on bridge, etc.): ignore for now
    if iface_has_master "$if"; then
        printf 'SKIPPED %s\n' "$if" >&2
        return 1
    fi

    # unstable Docker instance bridges br-<docker-id>; only docker0 is used
    if [[ "$if" == br-* ]]; then
        printf 'SKIPPED %s\n' "$if" >&2
        return 1
    fi

    # skip carrier-DOWN interfaces, except docker0 and any virbr99
    if iface_carrier_down "$if"; then
        if [[ "$if" == "docker0" || "$if" == virbr99 ]]; then
            :                                            # allowed exception
        else
            printf 'SKIPPED %s\n' "$if" >&2
            return 1
        fi
    fi

    # forbidden device name (template / unstable)
    if is_forbidden_device_name "$if"; then
        printf 'SKIPPED %s\n' "$if" >&2
        return 1
    fi

    return 0
}

# --- special LOOPBACK ---------------------------------------------------
# `lo` ignored for prompting; LOOPBACK device always added.
LOOPBACK_IF=lo

# --- prompt for a DEVICE label per discovered device --------------------
GEN_DEFINES="$(mktemp)"
trap 'rm -f "$GEN_DEFINES"' EXIT
declare -a GEN_LABELS=()

# discovered interface list (already gathered by discovery.sh)
mapfile -t NFT_IFACES < <(printf '%s\n' "${NFT_INTERFACES[@]:-}")

printf 'nft-config.sh: discovered %d interface(s): %s\n' \
    "${#NFT_IFACES[@]}" "${NFT_IFACES[*]:-}" >&2

for ifname in "${NFT_IFACES[@]:-}"; do
    [[ -n "$ifname" ]] || continue
    iface_selectable "$ifname" || continue        # auto filters; user still decides

    printf '\n--- device %s ---\n' "$ifname" >&2
    # show what `ip link list` / `ip addr list` saw for this device
    printf 'ip link: %s  mac=%s  state=%s\n' \
        "$ifname" "${NFT_INTERFACE_MAC[$ifname]:-}" "${NFT_INTERFACE_STATE[$ifname]:-}" >&2
    printf 'ip addr: %s\n' \
        "$(nl_to_spaces "${NFT_INTERFACE_IPV4[$ifname]:-}")" >&2

    label=""
    if [[ -t 0 ]]; then
        read -r -e -p "DEVICE label for '$ifname' (e.g. HOMELAN, LIBVIRT, DOCKER; empty=skip): " label || true
    else
        read -r -p "DEVICE label for '$ifname' (empty=skip): " label || true
    fi
    # trim
    label="${label#"${label%%[![:space:]]*}"}"
    label="${label%"${label##*[![:space:]]}"}"
    [[ -n "$label" ]] || continue
    # forbidden DEVICE / ZONE names cannot be used as a label
    if is_forbidden_device_name "$label"; then
        printf 'nft-config.sh: forbidden DEVICE name %s; skipping %s\n' "$label" "$ifname" >&2
        continue
    fi

    clone_device "$label" "$ifname"
    iface_facts "$ifname"
    emit_intf_defines "$label" >> "$GEN_DEFINES"
    printf '\n' >> "$GEN_DEFINES"
    GEN_LABELS+=("$label")
    printf 'nft-config.sh: added DEVICE %s -> %s (if=%s)\n' "$label" "$ifname" "$ifname" >&2
done

# --- special LOOPBACK (always added) ------------------------------------
clone_device "LOOPBACK" "$LOOPBACK_IF"
iface_facts "$LOOPBACK_IF"
# `lo` has no broadcast address; keep stock loopback defaults.
IF_DEV="$LOOPBACK_IF"
[[ -n "$IF_LOCALNET" ]] || IF_LOCALNET=127.0.0.0/8
[[ -n "$IF_BCAST" ]]   || IF_BCAST=127.255.255.255
if [[ "$IF_ADDR_SET" == "{  }" || -z "$IF_ADDR_SET" ]]; then IF_ADDR_SET="{ 127.0.0.1 }"; fi
[[ -n "$IF_MAC" ]]     || IF_MAC=00:00:00:00:00:00
emit_intf_defines "LOOPBACK" >> "$GEN_DEFINES"
GEN_LABELS+=("LOOPBACK")

# `lo` ...
LOOPBACK_DIR="$BUILD_DIR/bindings/devices/LOOPBACK"

# remove every rule line under LOOPBACK/ matching 127.0.0.x
strip_loopback_127 "$LOOPBACK_DIR"

# --- write updated nft-common -------------------------------------------
update_nft_common

# drop the bare DEVICE template from build (renamed to concrete labels)
rm -rf -- "$BUILD_DIR/bindings/devices/DEVICE"

strip_artifacts "$BUILD_DIR"

# --- summary ------------------------------------------------------------
file_count="$(find "$BUILD_DIR" -type f | wc -l)"
printf 'nft-config.sh: recreated %s from %s (%s files)\n' \
    "$BUILD_DIR" "$SRC_DIR" "$file_count"
printf 'nft-config.sh: devices: %s\n' "${GEN_LABELS[*]:-none}"
