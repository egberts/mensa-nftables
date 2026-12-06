
#!/usr/bin/env python3

"""
Interface-to-zone assignment UI.

Uses the dialog(1) utility for terminal interaction.

This module:
    - Accepts discovered network interfaces.
    - Requests one zone assignment per interface.
    - Displays a final assignment summary.
    - Returns a configuration dictionary.

It does NOT configure interfaces or manipulate nftables.
"""

import json
import shutil
import subprocess
import sys


# ------------------------------------------------------------
# Zone definitions
# ------------------------------------------------------------

ZONES = {
    "RED":      "External / untrusted network",
    "DMZ":      "Demilitarized network",
    "DOCKER":   "Docker-managed network",
    "LIBVIRT":  "Libvirt-managed network",
    "CLOSED":   "Isolated / closed network",
    "HOMENET":  "Trusted home network",
}


# ------------------------------------------------------------
# Faux discovery data
# ------------------------------------------------------------

INTERFACES = [
    {
        "name": "wlo1",
        "type": "wireless",
        "description": "Wi-Fi adapter",
    },
    {
        "name": "eno2",
        "type": "ethernet",
        "description": "Physical Ethernet",
    },
    {
        "name": "virbr0",
        "type": "bridge",
        "description": "Libvirt default bridge",
    },
    {
        "name": "virbr2",
        "type": "bridge",
        "description": "Private VM network",
    },
    {
        "name": "docker0",
        "type": "bridge",
        "description": "Docker bridge",
    },
    {
        "name": "vnet2",
        "type": "virtual",
        "description": "Debian 13 VM",
    },
]


# ------------------------------------------------------------
# Dialog interface
# ------------------------------------------------------------

class DialogUI:

    def __init__(self):
        if not shutil.which("dialog"):
            raise RuntimeError(
                "Required executable 'dialog' was not found."
            )

        if not sys.stdin.isatty():
            raise RuntimeError(
                "This program requires an interactive terminal."
            )

    @staticmethod
    def run_dialog(*args):
        """Execute dialog and return (exit_status, output)."""

        result = subprocess.run(
            ["dialog", "--stdout", *args],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )

        return result.returncode, result.stdout.strip()

    def assign_zone(self, interface):
        """Present a zone-selection menu for one interface."""

        menu_items = []

        for zone, description in ZONES.items():
            menu_items.extend([zone, description])

        status, selection = self.run_dialog(
            "--title",
            "Interface Zone Assignment",

            "--cancel-label",
            "Abort",

            "--menu",
            (
                f"Assign a network security zone to: "
                f"{interface['name']}\n\n"
                f"Device type: {interface['type']}\n"
                f"Description: {interface['description']}"
            ),

            "18", "76", "8",

            *menu_items,
        )

        if status == 0:
            return selection

        # Cancel or ESC aborts the assignment transaction.
        return None

    def confirm_assignments(self, assignments):
        """Display all assignments and request confirmation."""

        lines = [
            "Review network interface zone assignments:",
            "",
        ]

        for name, zone in assignments.items():
            lines.append(f"  {name:<12} -> {zone}")

        lines.extend([
            "",
            "Accept these assignments?",
        ])

        status, _ = self.run_dialog(
            "--title",
            "Zone Assignment Summary",

            "--yes-label",
            "Accept",

            "--no-label",
            "Reassign",

            "--yesno",
            "\n".join(lines),

            "20", "76",
        )

        if status == 0:
            return True

        if status == 1:
            return False

        # ESC
        return None


# ------------------------------------------------------------
# Assignment controller
# ------------------------------------------------------------

def assign_interfaces(interfaces):

    ui = DialogUI()

    while True:

        assignments = {}

        # Request one assignment per interface.
        for interface in interfaces:

            zone = ui.assign_zone(interface)

            if zone is None:
                return None

            assignments[interface["name"]] = zone

        # Review all assignments before accepting.
        confirmed = ui.confirm_assignments(assignments)

        if confirmed is True:
            break

        if confirmed is None:
            return None

        # User requested reassignment: start again.

    # Return a configuration object, not merely a list.
    return {
        "configuration": {
            "version": 1,
        },

        "interfaces": [
            {
                **interface,
                "zone": assignments[interface["name"]],
            }
            for interface in interfaces
        ],
    }


# ------------------------------------------------------------
# Main
# ------------------------------------------------------------

def main():

    try:
        configuration = assign_interfaces(INTERFACES)

        if configuration is None:
            print("Zone assignment aborted.", file=sys.stderr)
            return 1

        print(json.dumps(configuration, indent=4))

        return 0

    except (RuntimeError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())

