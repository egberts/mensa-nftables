# Co-existence (mensa-nftables + foreign nftables)

**Axiom (COEXISTANCE):** mensa-nftables shall **not modify** foreign SW components' nftables; it remains **superior** via a **lower priority** than nearby foreign base chains.

Definitions: `doc/DESIGN-terminology.md` (`co-existence`, `dedicated table owner`, `shared-ruleset consumer`, `indirect Netfilter user`, `conflict-first`).

- `src/tui/foreign_nftables.py`, `src/tui/netfilter_ownership.py`, `src/discovery.py`.
- Read-only; `nft list ruleset`; nothing applied/flushed/deleted.

## Known foreign components
Each `Software` / `Dedicated table|ownership`, classified as **dedicated table owner**, **shared-ruleset consumer**, **indirect Netfilter user**:

| Software | Dedicated table / ownership |
|---|---|
| Docker | `ip docker-bridges`, `ip6 docker-bridges`, `inet docker` (native nftables) or iptables-nft/legacy; `DOCKER*` |
| Libvirt | `ip libvirt_network`; `guest_*`/`LIBVIRT_*`; `nwfilter` |
| LXD | own nftables namespace `inet lxd` |
| Incus | own nftables namespace `inet incus` |
| Podman / Netavark | `ip netavark`, `ip6 netavark` |
| firewalld | `inet firewalld` |
| Tailscale | own table |
| Kubernetes kube-proxy | `ip kube-proxy`, `ip6 kube-proxy` |
| Calico | own nftables tables |
| UFW | iptables-nft `ufw-*` |
| Fail2ban | `f2b-*` shared |
| iptables-nft / legacy | conventional `ip`/`ip6` tables |

## Required identification
- `nft list ruleset` inventory; known/installed/active foreign; controller/config ruleset; **conflict-first**; **no foreign modification**; **superior via lower priority**; no name overlap + auto-gen. See `doc/opencode/DESIGN-foreign-nftables.md`, `doc/human/DESIGN-prioritization.md`.
