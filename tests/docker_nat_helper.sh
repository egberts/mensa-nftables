#!/usr/bin/env bash
#
# docker_nat_helper.sh
#
# Standalone Docker NAT helper (MASQUERADE), extracted verbatim from
# setup_nft_firewall.sh :: detect_docker_and_offer_nat().
#
# WHAT THIS DOES (logic preserved from the original):
#   1. Skip gracefully if `docker` is not installed.
#   2. Skip gracefully if `iptables` is not installed.
#   3. Skip gracefully if the Docker daemon is not running / not accessible
#      (`docker info` fails).
#   4. Auto-detect the default Docker bridge subnet:
#         docker network inspect bridge -f '{{ (index .IPAM.Config 0).Subnet }}'
#      If detection fails/empty: default to 172.17.0.0/16 and prompt the user
#      to confirm/override the subnet.
#   5. Offer to add an iptables NAT (MASQUERADE) rule so containers can reach
#      LAN hosts and get replies back (source rewritten to the host LAN IP):
#         iptables -t nat -I POSTROUTING 1 -s <docker-subnet> ! -o docker0 -j MASQUERADE
#      Prompt [Y/n] (default YES). First check with `iptables -t nat -C` to
#      avoid adding a duplicate; skip if already present.
#   6. If the rule is added, optionally persist it [y/N] (default no):
#      install `iptables-persistent` via apt-get (non-interactive, best-effort)
#      and `iptables-save > /etc/iptables/rules.v4`. Requires apt-get;
#      otherwise prints a manual-persistence hint.
#
# Must be run as root (it modifies kernel NAT tables).
#
set -euo pipefail

#--- Helpers (copied unchanged from setup_nft_firewall.sh) --------------------

require_root() {
  if [[ $EUID -ne 0 ]]; then
    echo "This script must be run as root (sudo)." >&2
    exit 1
  fi
}

#--- Docker NAT helper (copied unchanged from setup_nft_firewall.sh) ----------

detect_docker_and_offer_nat() {
  echo
  echo "=== Docker / NAT Helper (optional) ==="

  if ! command -v docker >/dev/null 2>&1; then
    echo "Docker not detected (docker command not found). Skipping Docker NAT helper."
    return 0
  fi

  if ! command -v iptables >/dev/null 2>&1; then
    echo "iptables not found. Cannot manage Docker NAT rules automatically."
    echo "If you use Docker containers that talk to LAN hosts, consider adding a MASQUERADE rule manually."
    return 0
  fi

  # Probe Docker availability
  if ! docker info >/dev/null 2>&1; then
    echo "Docker appears to be installed but not running or not accessible. Skipping Docker NAT helper."
    return 0
  fi

  # Try to detect the default bridge subnet
  local docker_subnet
  docker_subnet="$(docker network inspect bridge -f '{{ (index .IPAM.Config 0).Subnet }}' 2>/dev/null || true)"

  if [[ -z "$docker_subnet" ]]; then
    docker_subnet="172.17.0.0/16"
    echo
    echo "Could not auto-detect Docker bridge subnet; defaulting to: ${docker_subnet}"
    read -rp "Enter Docker bridge subnet to use for NAT [${docker_subnet}]: " USER_DOCKER_SUBNET
    docker_subnet="${USER_DOCKER_SUBNET:-$docker_subnet}"
  else
    echo
    echo "Detected Docker bridge subnet: ${docker_subnet}"
  fi

  echo
  echo "If Docker containers (e.g. Traefik) need to talk to LAN hosts (e.g. Node-RED at 192.168.x.x),"
  echo "you should have a MASQUERADE rule so replies can find their way back."
  echo
  echo "Proposed iptables NAT rule:"
  echo "  iptables -t nat -I POSTROUTING 1 -s ${docker_subnet} ! -o docker0 -j MASQUERADE"
  echo
  read -rp "Add this Docker MASQUERADE rule now? [Y/n]: " ADD_NAT
  ADD_NAT="${ADD_NAT:-Y}"

  if [[ "$ADD_NAT" =~ ^[Yy]$ ]]; then
    # Only add if not already present
    if iptables -t nat -C POSTROUTING -s "$docker_subnet" ! -o docker0 -j MASQUERADE 2>/dev/null; then
      echo "MASQUERADE rule for ${docker_subnet} already exists. Skipping."
    else
      echo "Adding MASQUERADE rule for Docker subnet ${docker_subnet}..."
      iptables -t nat -I POSTROUTING 1 -s "$docker_subnet" ! -o docker0 -j MASQUERADE
      echo "Rule added."
    fi

    echo
    read -rp "Persist this NAT rule using iptables-persistent? [y/N]: " PERSIST_NAT
    PERSIST_NAT="${PERSIST_NAT:-n}"

    if [[ "$PERSIST_NAT" =~ ^[Yy]$ ]]; then
      if command -v apt-get >/dev/null 2>&1; then
        echo "Installing iptables-persistent (if needed) and saving rules..."
        DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent >/dev/null 2>&1 || true
        iptables-save >/etc/iptables/rules.v4
        echo "iptables NAT rules saved to /etc/iptables/rules.v4"
      else
        echo "apt-get not found. Please save iptables rules manually for persistence."
      fi
    fi
  else
    echo "Skipping Docker MASQUERADE rule."
  fi
}

#--- Main ---------------------------------------------------------------------

require_root
detect_docker_and_offer_nat
