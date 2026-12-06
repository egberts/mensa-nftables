#!/usr/bin/env python3

import json
import subprocess
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Capabilities:
    requires_lower: Optional[bool]
    supports_lower: Optional[bool]
    supports_bridge_port: Optional[bool]
    supports_master: Optional[bool]


# rtnetlink IFLA_INFO_KIND capability registry.
CAPABILITIES = {
    # Physical Ethernet and related
    "ether":       Capabilities(False, False, True, True),
    "eether":      Capabilities(False, False, None, None),
    "infiniband":  Capabilities(False, False, None, None),
    "fddi":        Capabilities(False, False, None, None),
    "ieee1394":    Capabilities(False, False, None, None),
    "arcnet":      Capabilities(False, False, None, None),
    "hippi":       Capabilities(False, False, None, None),

    # Layer 2 stacking
    # Devices that require an underlying netdevice
    "vlan":        Capabilities(True, True, True, True),
    "macvlan":     Capabilities(True, True, True, True),
    "macvtap":     Capabilities(True, True, True, True),
    "ipvlan":      Capabilities(True, True, True, True),

    # Virtual Ethernet
    # Independent interfaces
    "veth":        Capabilities(False, False, True, True),
    "dummy":       Capabilities(False, False, True, True),

    # Master devices
    "bridge":      Capabilities(False, False, False, False),
    "bond":        Capabilities(False, False, True, True),
    "team":        Capabilities(False, False, True, True),

    # Ethernet tunnels
    # Devices with optional underlying devices
    "vxlan":       Capabilities(False, True, True, True),
    "geneve":      Capabilities(False, True, True, True),
    "gretap":      Capabilities(False, True, True, True),
    "ip6gretap":   Capabilities(False, True, True, True),
    "erspan":      Capabilities(False, True, True, True),

    # IP tunnels
    "tunnel":      Capabilities(False, True, False, True),
    "tunnel6":     Capabilities(False, True, False, True),
    "sit":         Capabilities(False, True, False, True),
    "gre":         Capabilities(False, True, False, True),
    "ipgre":       Capabilities(False, True, False, True),
    "ip6gre":      Capabilities(False, True, False, True),
    "ipip":        Capabilities(False, True, False, True),
    "ip6tnl":      Capabilities(False, True, False, True),
    "vti":         Capabilities(False, True, False, True),
    "vti6":        Capabilities(False, True, False, True),

    # Other tunnels / VPN
    "wireguard":   Capabilities(False, False, False, True),
    "gtp":         Capabilities(False, True, True, True),

    # Userspace / point-to-point
    "tun":         Capabilities(False, False, False, False),
    "tap":         Capabilities(False, False, True, True),  # independent interface
    "ppp":         Capabilities(False, False, False, False),
    "slip":        Capabilities(False, False, False, False),
    "cslip":       Capabilities(False, False, False, False),
    "slip6":       Capabilities(False, False, False, False),
    "cslip6":      Capabilities(False, False, False, False),

    # Serial / WAN
    "hdlc":        Capabilities(False, False, None, None),
    "rawhdlc":     Capabilities(False, False, None, None),
    "cisco":       Capabilities(False, False, None, None),
    "lapb":        Capabilities(False, False, None, None),
    "ddcmp":       Capabilities(False, False, None, None),
    "frad":        Capabilities(False, False, None, None),
    "dlci":        Capabilities(False, False, None, None),
    "atm":         Capabilities(False, False, None, None),
    "x25":         Capabilities(False, False, None, None),
    "hwx25":       Capabilities(False, False, None, None),
    "rose":        Capabilities(False, False, None, None),

    # Wireless / radio / specialized
    "ieee802":     Capabilities(False, False, None, None),
    "ieee802_tr":  Capabilities(False, False, None, None),
    "ieee80211":   Capabilities(False, False, None, None),
    "ieee80211_prism": Capabilities(False, False, None, None),
    "ieee80211_radiotap": Capabilities(False, False, None, None),
    "ieee802154":  Capabilities(False, False, None, None),
    "ieee802154_monitor": Capabilities(False, False, None, None),
    "ieee802154_phy": Capabilities(False, False, None, None),
    "6lowpan":     Capabilities(False, False, None, None),
    "can":         Capabilities(False, False, False, False),
    "irda":        Capabilities(False, False, None, None),
    "phonet":      Capabilities(False, False, None, None),
    "caif":        Capabilities(False, False, None, None),
    "econet":      Capabilities(False, False, None, None),
    "ash":         Capabilities(False, False, None, None),

    # Other legacy / specialized
    "ax25":        Capabilities(False, False, None, None),
    "pronet":      Capabilities(False, False, None, None),
    "chaos":       Capabilities(False, False, None, None),
    "appletlk":    Capabilities(False, False, None, None),
    "localtlk":    Capabilities(False, False, None, None),
    "ipddp":       Capabilities(False, False, None, None),
    "metricom":    Capabilities(False, False, None, None),
    "eui64":       Capabilities(False, False, None, None),
    "adapt":       Capabilities(False, False, None, None),
    "skip":        Capabilities(False, False, None, None),
    "bif":         Capabilities(False, False, None, None),
    "fcpp":        Capabilities(False, False, None, None),
    "fcal":        Capabilities(False, False, None, None),
    "fcfabric":    Capabilities(False, False, None, None),
    "pimreg":      Capabilities(False, False, False, False),
    "netlink":     Capabilities(False, False, False, False),
    "vsockmon":    Capabilities(False, False, False, False),

    # Built-in
    "loopback":    Capabilities(False, False, False, False),
    "void":        Capabilities(False, False, None, None),
    "rsrvd":       Capabilities(False, False, None, None),
}

ARPHRD_TYPES = {
    0: "void",
    1: "ether",
    2: "eether",
    3: "ax25",
    4: "pronet",
    5: "chaos",
    6: "ieee802",
    7: "arcnet",
    8: "appletlk",
    15: "dlci",
    19: "atm",
    23: "metricom",
    24: "ieee1394",
    27: "eui64",
    32: "infiniband",
    256: "slip",
    257: "cslip",
    258: "slip6",
    259: "cslip6",
    260: "rsrvd",
    264: "adapt",
    272: "rose",
    273: "x25",
    274: "hwx25",
    275: "ppp",
    276: "cisco",
    280: "lapb",
    281: "ddcmp",
    282: "rawhdlc",
    283: "tunnel",
    284: "tunnel6",
    285: "frad",
    286: "skip",
    287: "loopback",
    288: "localtlk",
    289: "fddi",
    290: "bif",
    291: "sit",
    292: "ipddp",
    293: "ipgre",
    294: "pimreg",
    295: "hippi",
    296: "ash",
    297: "econet",
    298: "irda",
    299: "fcpp",
    300: "fcal",
    301: "hippiarp",
    302: "fcfabric",
    303: "ieee802_tr",
    304: "ieee80211",
    305: "ieee80211_prism",
    306: "ieee80211_radiotap",
    307: "ieee802154",
    308: "ieee802154_monitor",
    309: "phonet",
    310: "ieee802154_phy",
    311: "caif",
    312: "ip6gre",
    313: "netlink",
    314: "6lowpan",
    315: "vsockmon",
    772: "loopback",
}


class NetDevice:
    def __init__(self, name):
        self.name = name
        self._info = self._get_info()
        self.kind = self._get_kind()
        self.capabilities = CAPABILITIES.get(
            self.kind,
            Capabilities(None, None, None, None)
        )


    def get_capabilities(kind, arphrd=None):
        if kind:
            result = CAPABILITIES.get(kind.lower())
            if result is not None:
                return result

        if arphrd is not None:
            arphrd_name = ARPHRD_TYPES.get(arphrd)
            if arphrd_name:
                return CAPABILITIES.get(arphrd_name)

        return Capabilities(None, None, None, None)


    def _get_info(self):
        """Retrieve interface information using rtnetlink via iproute2."""
        result = subprocess.run(
            ["ip", "-j", "-d", "link", "show", "dev", self.name],
            capture_output=True,
            text=True,
            check=True
        )

        devices = json.loads(result.stdout)

        if not devices:
            raise ValueError(f"Interface not found: {self.name}")

        return devices[0]

    def _get_kind(self):
        """Get IFLA_INFO_KIND, or infer basic built-in device types."""
        linkinfo = self._info.get("linkinfo", {})
        kind = linkinfo.get("info_kind")
        if kind == "tun":
            info_data = linkinfo.get("info_data", {})
            return info_data.get("type", "tun")

        if kind:
            return kind

        # iproute2 does not always report a kind for built-in devices.
        link_type = self._info.get("link_type", "")

        if link_type == "ether":
            return "ether"

        if link_type == "loopback":
            return "loopback"

        return "unknown"

    def requires_lower(self):
        return self.capabilities.requires_lower

    def supports_lower(self):
        return self.capabilities.supports_lower

    def supports_bridge_port(self):
        return self.capabilities.supports_bridge_port

    def supports_master(self):
        return self.capabilities.supports_master

    def has_lower(self):
        """Check whether a lower device is currently associated."""
        return bool(self._info.get("link"))

    def has_master(self):
        """Check whether the device currently has a master."""
        return "master" in self._info

    def lower_device(self):
        """Return the configured lower device name, if reported."""
        return self._info.get("link")

    def master_device(self):
        """Return the configured master device name, if reported."""
        return self._info.get("master")

    def __repr__(self):
        return (
            f"NetDevice(name={self.name!r}, "
            f"kind={self.kind!r}, "
            f"capabilities={self.capabilities})"
        )


def device(name):
    """Convenience constructor."""
    return NetDevice(name)


if __name__ == "__main__":
    import sys

    for name in sys.argv[1:]:
        try:
            x = device(name)

            print(f"\nInterface: {x.name}")
            print(f"Kind: {x.kind}")
            print(f"Requires lower: {x.requires_lower()}")
            print(f"Supports lower: {x.supports_lower()}")
            print(f"Supports bridge port: {x.supports_bridge_port()}")
            print(f"Supports master: {x.supports_master()}")
            print(f"Has lower: {x.has_lower()}")
            print(f"Has master: {x.has_master()}")

        except (ValueError, subprocess.CalledProcessError) as e:
            print(f"{name}: {e}")


    try:
        result = subprocess.run(
            ["ip", "-j", "-d", "link", "show"],
            capture_output=True,
            text=True,
            check=True
        )

        interfaces = json.loads(result.stdout)

    except FileNotFoundError:
        print("Error: iproute2 (ip command) is not installed.")
        sys.exit(1)

    except subprocess.CalledProcessError as e:
        print(f"Error scanning interfaces: {e.stderr}")
        sys.exit(1)

    except json.JSONDecodeError:
        print("Error: invalid JSON returned by iproute2.")
        sys.exit(1)

    print(f"Found {len(interfaces)} network interfaces\n")

    header = (
        f"{'INTERFACE':<16}"
        f"{'KIND':<12}"
        f"{'REQ_LOWER':<12}"
        f"{'SUP_LOWER':<12}"
        f"{'BR_PORT':<12}"
        f"{'MASTER':<12}"
        f"{'LOWER_DEV':<16}"
        f"{'MASTER_DEV':<16}"
    )

    print(header)
    print("-" * len(header))

    for info in interfaces:
        name = info.get("ifname")

        try:
            x = NetDevice(name)

            def fmt(value):
                if value is None:
                    return "UNKNOWN"
                return "YES" if value else "NO"

            print(
                f"{x.name:<16}"
                f"{x.kind:<12}"
                f"{fmt(x.requires_lower()):<12}"
                f"{fmt(x.supports_lower()):<12}"
                f"{fmt(x.supports_bridge_port()):<12}"
                f"{fmt(x.supports_master()):<12}"
                f"{str(x.lower_device() or '-'): <16}"
                f"{str(x.master_device() or '-'): <16}"
            )

        except Exception as e:
            print(f"{name:<16} ERROR: {e}")


