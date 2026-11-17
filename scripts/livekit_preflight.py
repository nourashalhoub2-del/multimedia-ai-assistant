#!/usr/bin/env python3
"""LiveKit LAN preflight — WebSocket reachability + env checklist (Task 14).

Does not pull Docker images or change firewall rules. Exit 0 only when WS probe succeeds.
"""

from __future__ import annotations

import argparse
import ipaddress
import socket
import sys
import urllib.parse


def parse_ws_url(url: str) -> tuple[str, int, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("ws", "wss"):
        raise ValueError("URL must start with ws:// or wss://")
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "wss" else 80)
    return host, port, parsed.scheme


def tcp_open(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "tcp_connect_ok"
    except OSError as exc:
        return False, f"tcp_connect_failed:{exc.__class__.__name__}"


def ws_upgrade(host: str, port: int, use_tls: bool, path: str = "/rtc", timeout: float = 5.0) -> tuple[bool, str]:
    """Minimal WebSocket upgrade (stdlib). LiveKit serves signalling on /rtc."""
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        key = "dGhlIHNhbXBsZSBub25jZQ=="  # static test key
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        sock.sendall(req.encode("ascii"))
        sock.settimeout(timeout)
        data = sock.recv(4096)
        text = data.decode("latin-1", errors="replace")
        status_line = text.split("\r\n", 1)[0]
        if "101" in status_line:
            return True, "websocket_upgrade_ok"
        # LiveKit 1.8.x rejects unauthenticated WS upgrades with 401 on /rtc — still
        # proves the signalling server is listening (real clients send a JWT).
        if path.rstrip("/") == "/rtc" and "401" in status_line:
            return True, "signaling_auth_required"
        if "404" in text or "Not Found" in text:
            return False, "http_response_no_ws_101"
        return False, "unexpected_http_response"
    except OSError as exc:
        return False, f"ws_probe_failed:{exc.__class__.__name__}"
    finally:
        sock.close()


def classify_host(host: str) -> str:
    if host in ("localhost", "127.0.0.1", "::1"):
        return "loopback"
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_private:
            return "private_lan"
        if addr.is_loopback:
            return "loopback"
        return "public_or_non_private"
    except ValueError:
        return "hostname"


def main() -> int:
    parser = argparse.ArgumentParser(description="LiveKit LAN connectivity preflight")
    parser.add_argument("livekit_url", help="e.g. ws://192.168.1.119:7880")
    parser.add_argument("--phone-test", action="store_true", help="Fail if URL is loopback (mobile cannot use it)")
    args = parser.parse_args()
    try:
        host, port, scheme = parse_ws_url(args.livekit_url.strip())
    except ValueError as exc:
        print(f"CONFIG_ERROR {exc}")
        return 2
    kind = classify_host(host)
    print(f"host_class={kind} host={host} port={port}")
    if args.phone_test and kind == "loopback":
        print("FAIL phone_test: LIVEKIT_URL must be LAN IP, not loopback")
        return 3
    ok_tcp, tcp_note = tcp_open(host, port)
    print(f"tcp={tcp_note}")
    if not ok_tcp:
        return 1
    ok_ws, ws_note = ws_upgrade(host, port, scheme == "wss")
    print(f"websocket={ws_note}")
    return 0 if ok_ws else 1


if __name__ == "__main__":
    sys.exit(main())
