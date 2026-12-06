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


# Policy-based capability registry.
# None means unknown / not explicitly classified.
CAPABILITIES = {
    # Devices that require an underlying netdevice
    "vlan":    Capabilities(True, True, True, True),
    "macvlan": Capabilities(True, True, True, True),
    "ipvlan":  Capabilities(True, True, True, True),
    "macsec":  Capabilities(True, True, True, True),

    # Devices with optional underlying devices
    "vxlan":   Capabilities(False, True, True, True),
    "geneve":  Capabilities(False, True, True, True),
    "gre":     Capabilities(False, True, True, True),
    "gretap":  Capabilities(False, True, True, True),
    "ipip":    Capabilities(False, True, True, True),
    "sit":     Capabilities(False, True, True, True),
    "erspan":  Capabilities(False, True, True, True),

    # Independent interfaces
    "tun":     Capabilities(False, False, False, False),
    "tap":     Capabilities(False, False, True, True),
    "veth":    Capabilities(False, False, True, True),
    "dummy":   Capabilities(False, False, True, True),

    # Master devices
    "bridge":  Capabilities(False, False, False, False),
    "bond":    Capabilities(False, False, True, True),
    "team":    Capabilities(False, False, False, False),

    # Physical interfaces
    "ether":   Capabilities(False, False, True, True),
    "loopback": Capabilities(False, False, False, False),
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


