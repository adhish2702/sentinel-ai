"""The place of this computer in its home network."""

from __future__ import annotations

import ipaddress
import socket


def lan_address() -> str | None:
    """The address that other devices in the network use for this computer, None outside a home network.

    Ask again instead of keeping the answer: it changes when the computer joins another Wi-Fi.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # sends nothing: it only makes the system choose an interface
            address = ipaddress.ip_address(probe.getsockname()[0])
        except OSError:
            return None
    return str(address) if address.is_private and not (address.is_loopback or address.is_link_local) else None
