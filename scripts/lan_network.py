#!/usr/bin/env python3
"""Pick the host's LAN IPv4 for phone/dashboard testing (shared by the LAN setup scripts).

Selection rules (see ``choose_lan_ip``):

* ignore loopback ``127.*``, link-local ``169.254.*``,
  ``172.16.0.0/12`` (Hyper-V / WSL / Docker virtual switches) and ``192.168.56.*`` (VirtualBox);
* ignore adapters without a default gateway (e.g. VMware ``192.168.x.1`` host-only adapters);
* prefer the address the OS would route outbound traffic from, then a Wi-Fi-named adapter.

No packets are sent: the routing probe only ``connect()``s a UDP socket.
"""

from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess
from dataclasses import dataclass

_IPV4 = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
_FIELD = re.compile(r"^\s+(\S.*?)(?: ?\.)+ ?: ?(.*)$")
_WIFI_HINT = re.compile(r"wi-?fi|wireless|wlan", re.IGNORECASE)


@dataclass(frozen=True)
class Interface:
    name: str
    ipv4: str
    has_gateway: bool


def exclusion_reason(iface: Interface) -> str | None:
    """Why ``iface`` is not a usable LAN address, or None when it is a candidate."""
    try:
        addr = ipaddress.IPv4Address(iface.ipv4)
    except ValueError:
        return "not an IPv4 address"
    if addr.is_loopback:
        return "loopback"
    if addr.is_link_local:
        return "link-local (no DHCP)"
    if addr in ipaddress.IPv4Network("172.16.0.0/12"):
        return "172.16-31.* virtual switch (Hyper-V/WSL/Docker)"
    if addr in ipaddress.IPv4Network("192.168.56.0/24"):
        return "192.168.56.* VirtualBox host-only"
    if not iface.has_gateway:
        return "no default gateway (virtual/host-only adapter)"
    return None


def choose_lan_ip(interfaces: list[Interface], route_ip: str | None = None) -> Interface | None:
    """Best LAN candidate, or None when nothing qualifies."""
    usable = [i for i in interfaces if exclusion_reason(i) is None]
    if not usable:
        return None
    if route_ip:
        for iface in usable:
            if iface.ipv4 == route_ip:
                return iface
    for iface in usable:
        if _WIFI_HINT.search(iface.name):
            return iface
    return usable[0]


def parse_windows_ipconfig(text: str) -> list[Interface]:
    """Parse ``ipconfig`` (English output) into adapters with IPv4 + gateway flag.

    Field lines use dot leaders (``   IPv4 Address. . . : 192.168.1.20``); a gateway
    may continue on following lines without a label (IPv6 first, then IPv4).
    """
    out: list[Interface] = []
    name: str | None = None
    ipv4s: list[str] = []
    has_gateway = False
    in_gateway = False

    def flush() -> None:
        if name is not None:
            for ip in ipv4s:
                out.append(Interface(name=name, ipv4=ip, has_gateway=has_gateway))

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if not raw[:1].isspace():
            flush()
            name = line[:-1].strip() if line.endswith(":") else None
            ipv4s, has_gateway, in_gateway = [], False, False
            continue
        if name is None:
            continue
        field = _FIELD.match(line)
        if field is None:
            # Unlabelled continuation of the previous field.
            if in_gateway and _IPV4.search(line):
                has_gateway = True
            continue
        label, value = field.group(1), field.group(2)
        in_gateway = "Default Gateway" in label
        if in_gateway:
            if _IPV4.search(value):
                has_gateway = True
        elif "IPv4" in label:
            match = _IPV4.search(value)
            if match:
                ipv4s.append(match.group(1))
    flush()
    return out


def route_probe_ip() -> str | None:
    """Source IPv4 the OS would use for outbound traffic (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))  # TEST-NET-1; connect() on UDP sends nothing
            return sock.getsockname()[0]
    except OSError:
        return None


def list_interfaces() -> list[Interface]:
    """Host adapters. Windows: parsed from ``ipconfig``; elsewhere: the routed address only."""
    if platform.system() == "Windows":
        try:
            result = subprocess.run(
                ["ipconfig"], capture_output=True, text=True, timeout=10, check=False
            )
            return parse_windows_ipconfig(result.stdout)
        except (OSError, subprocess.SubprocessError):
            return []
    ip = route_probe_ip()
    return [Interface(name="default-route", ipv4=ip, has_gateway=True)] if ip else []


def resolve_lan_ip(
    explicit: str | None,
    *,
    interfaces: list[Interface] | None = None,
    route_ip: str | None = None,
    echo=print,
) -> str | None:
    """``--lan-ip`` if given (validated), else auto-detect and print the reasoning."""
    if explicit:
        try:
            ipaddress.IPv4Address(explicit)
        except ValueError:
            echo(f"ERROR --lan-ip {explicit!r} is not an IPv4 address")
            return None
        echo(f"LAN IP {explicit} (from --lan-ip)")
        return explicit
    if interfaces is None:
        interfaces = list_interfaces()
    if route_ip is None:
        route_ip = route_probe_ip()
    echo("Network adapters:")
    if not interfaces:
        echo("  (none found)")
    for iface in interfaces:
        reason = exclusion_reason(iface)
        status = "candidate" if reason is None else f"ignored: {reason}"
        echo(f"  {iface.ipv4:<15}  {iface.name}  [{status}]")
    chosen = choose_lan_ip(interfaces, route_ip)
    if chosen is None:
        echo("ERROR no usable LAN IPv4 found; pass --lan-ip <your Wi-Fi IPv4>")
        return None
    echo(f"LAN IP {chosen.ipv4} chosen ({chosen.name}); override with --lan-ip")
    return chosen.ipv4
