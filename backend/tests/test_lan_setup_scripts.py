"""Unit tests for the LAN setup scripts (no network, no Docker, tmp_path only)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import livekit_lan_setup as setup_mod  # noqa: E402
import sync_backend_livekit_env as sync_mod  # noqa: E402
from lan_network import (  # noqa: E402
    Interface,
    choose_lan_ip,
    exclusion_reason,
    parse_windows_ipconfig,
    resolve_lan_ip,
)

SECRET = "s3cr3t-" + "x" * 41  # 48 chars, distinctive


# --------------------------------------------------------------------------- IP selection

HOST_ADAPTERS = [
    Interface("Ethernet adapter Ethernet 3", "192.168.56.1", has_gateway=False),
    Interface("Ethernet adapter VMware Network Adapter VMnet1", "192.168.108.1", has_gateway=False),
    Interface("Ethernet adapter vEthernet (WSL)", "172.26.128.1", has_gateway=False),
    Interface("Ethernet adapter vEthernet (Default Switch)", "172.31.144.1", has_gateway=True),
    Interface("Loopback", "127.0.0.1", has_gateway=False),
    Interface("Ethernet adapter Unplugged", "169.254.10.4", has_gateway=False),
    Interface("Wireless LAN adapter Wi-Fi", "192.168.10.210", has_gateway=True),
]


def test_picks_wifi_with_gateway_and_ignores_virtual_adapters() -> None:
    chosen = choose_lan_ip(HOST_ADAPTERS)
    assert chosen is not None and chosen.ipv4 == "192.168.10.210"


@pytest.mark.parametrize(
    ("ip", "gateway", "excluded"),
    [
        ("127.0.0.1", True, True),
        ("169.254.1.2", True, True),
        ("172.16.0.5", True, True),
        ("172.31.255.1", True, True),
        ("172.32.0.5", True, False),  # outside 172.16/12
        ("192.168.56.1", True, True),
        ("192.168.108.1", False, True),  # VMware host-only: no gateway
        ("10.0.0.23", True, False),
        ("192.168.1.119", True, False),
    ],
)
def test_exclusion_rules(ip: str, gateway: bool, excluded: bool) -> None:
    assert (exclusion_reason(Interface("x", ip, gateway)) is not None) is excluded


def test_route_ip_preferred_over_name_hint() -> None:
    ifaces = [
        Interface("Wireless LAN adapter Wi-Fi", "192.168.10.210", True),
        Interface("Ethernet adapter Ethernet", "10.0.0.5", True),
    ]
    assert choose_lan_ip(ifaces, route_ip="10.0.0.5").ipv4 == "10.0.0.5"
    # A route IP that is itself excluded is ignored.
    assert choose_lan_ip(ifaces, route_ip="172.20.0.1").ipv4 == "192.168.10.210"


def test_no_candidate_returns_none_and_asks_for_flag() -> None:
    lines: list[str] = []
    assert resolve_lan_ip(None, interfaces=HOST_ADAPTERS[:6], route_ip="", echo=lines.append) is None
    assert any("--lan-ip" in line for line in lines)


def test_resolve_prints_candidates_and_choice() -> None:
    lines: list[str] = []
    ip = resolve_lan_ip(None, interfaces=HOST_ADAPTERS, route_ip="", echo=lines.append)
    assert ip == "192.168.10.210"
    text = "\n".join(lines)
    assert "192.168.56.1" in text and "VirtualBox" in text
    assert "no default gateway" in text
    assert "chosen" in text and "192.168.10.210" in text


def test_explicit_lan_ip_wins_and_is_validated() -> None:
    lines: list[str] = []
    assert resolve_lan_ip("10.1.2.3", interfaces=[], echo=lines.append) == "10.1.2.3"
    assert resolve_lan_ip("not-an-ip", interfaces=[], echo=lines.append) is None


IPCONFIG_SAMPLE = """
Windows IP Configuration


Ethernet adapter Ethernet 3:

   Connection-specific DNS Suffix  . :
   Link-local IPv6 Address . . . . . : fe80::1a2b:3c4d:5e6f:7a8b%9
   IPv4 Address. . . . . . . . . . . : 192.168.56.1
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Default Gateway . . . . . . . . . :

Ethernet adapter VMware Network Adapter VMnet1:

   IPv4 Address. . . . . . . . . . . : 192.168.108.1
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Default Gateway . . . . . . . . . :

Wireless LAN adapter Wi-Fi:

   Connection-specific DNS Suffix  . : home
   IPv6 Address. . . . . . . . . . . : 2a02:1234::5
   IPv4 Address. . . . . . . . . . . : 192.168.10.210(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Default Gateway . . . . . . . . . : fe80::1%12
                                       192.168.10.1

Wireless LAN adapter Local Area Connection* 1:

   Media State . . . . . . . . . . . : Media disconnected
"""


def test_parse_windows_ipconfig_detects_gateway_on_continuation_line() -> None:
    ifaces = parse_windows_ipconfig(IPCONFIG_SAMPLE)
    by_ip = {i.ipv4: i for i in ifaces}
    assert set(by_ip) == {"192.168.56.1", "192.168.108.1", "192.168.10.210"}
    assert by_ip["192.168.10.210"].has_gateway is True
    assert by_ip["192.168.10.210"].name == "Wireless LAN adapter Wi-Fi"
    assert by_ip["192.168.56.1"].has_gateway is False
    assert by_ip["192.168.108.1"].has_gateway is False
    assert choose_lan_ip(ifaces).ipv4 == "192.168.10.210"


# --------------------------------------------------------------------------- env sync


def _lk_env(tmp_path: Path) -> Path:
    path = tmp_path / "livekit" / ".env"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"LIVEKIT_API_KEY=devkey\nLIVEKIT_API_SECRET={SECRET}\n", encoding="utf-8")
    return path


def _run_sync(tmp_path: Path, *, streaming: bool, lan_ip: str = "192.168.10.210") -> tuple[int, str]:
    lines: list[str] = []
    code = sync_mod.sync(
        lan_ip=lan_ip,
        streaming=streaming,
        lk_env=_lk_env(tmp_path) if not (tmp_path / "livekit" / ".env").exists()
        else tmp_path / "livekit" / ".env",
        root_env=tmp_path / ".env",
        dashboard_env=tmp_path / "frontend" / "dashboard" / ".env.local",
        lk_config=tmp_path / "livekit" / "config" / "livekit.lan.yaml",
        echo=lines.append,
    )
    return code, "\n".join(lines)


def test_sync_updates_only_managed_keys_and_keeps_other_lines(tmp_path: Path) -> None:
    root = tmp_path / ".env"
    root.write_text(
        "# my notes\n"
        "APP_ENV=development\n"
        "VLM_PROVIDER=local_smol\n"
        "LIVEKIT_URL=ws://192.168.1.119:7880\n"
        "MEDIA_STREAMING_ENABLED=false\n"
        "CORS_ORIGINS=http://localhost:5173,http://example.test\n"
        "SMOL_VLM_MODEL_PATH=C:/models/smol\n"
        "LIVEKIT_URL=ws://duplicate:7880\n",
        encoding="utf-8",
    )
    code, _ = _run_sync(tmp_path, streaming=True)
    assert code == 0
    text = root.read_text(encoding="utf-8")
    lines = text.splitlines()
    # Untouched lines survive in order.
    for kept in ("# my notes", "APP_ENV=development", "VLM_PROVIDER=local_smol",
                 "SMOL_VLM_MODEL_PATH=C:/models/smol"):
        assert kept in lines
    assert lines.index("# my notes") < lines.index("VLM_PROVIDER=local_smol")
    # Managed keys updated in place, duplicates collapsed.
    assert lines.count("LIVEKIT_URL=ws://192.168.10.210:7880") == 1
    assert not any("192.168.1.119" in line or "duplicate" in line for line in lines)
    assert "MEDIA_STREAMING_ENABLED=true" in lines
    assert "FRAME_INGESTION_ENABLED=false" in lines
    assert "LIVEKIT_FRAME_SAMPLER_ENABLED=false" in lines
    assert f"LIVEKIT_API_SECRET={SECRET}" in lines
    assert (
        "CORS_ORIGINS=http://localhost:5173,http://example.test,http://192.168.10.210:5173"
        in lines
    )


def test_sync_streaming_off_and_idempotent(tmp_path: Path) -> None:
    _run_sync(tmp_path, streaming=True)
    _run_sync(tmp_path, streaming=False)
    first = (tmp_path / ".env").read_text(encoding="utf-8")
    _run_sync(tmp_path, streaming=False)
    second = (tmp_path / ".env").read_text(encoding="utf-8")
    assert first == second
    assert "MEDIA_STREAMING_ENABLED=false" in second.splitlines()
    assert second.count("http://192.168.10.210:5173") == 1


def test_sync_creates_env_with_safe_defaults(tmp_path: Path) -> None:
    code, _ = _run_sync(tmp_path, streaming=False)
    assert code == 0
    lines = (tmp_path / ".env").read_text(encoding="utf-8").splitlines()
    assert "APP_ENV=development" in lines
    assert "SESSION_AUTH_MODE=enforced" in lines
    assert "MEDIA_STREAMING_ENABLED=false" in lines
    assert "CORS_ORIGINS=http://localhost:5173,http://localhost:8081,http://192.168.10.210:5173" in lines


def test_streaming_on_enables_backend_room_control(tmp_path: Path) -> None:
    # room.auto_create is false in livekit.lan.yaml: without backend room control the
    # phone fails with "requested room does not exist".
    root = tmp_path / ".env"
    root.write_text("LIVEKIT_ROOM_CONTROL=none\nOTHER=1\n", encoding="utf-8")
    _run_sync(tmp_path, streaming=True)
    lines = root.read_text(encoding="utf-8").splitlines()
    assert "LIVEKIT_ROOM_CONTROL=livekit" in lines
    assert "LIVEKIT_ROOM_CONTROL=none" not in lines
    assert "OTHER=1" in lines


def test_streaming_off_leaves_room_control_unchanged(tmp_path: Path) -> None:
    root = tmp_path / ".env"
    root.write_text("LIVEKIT_ROOM_CONTROL=livekit\n", encoding="utf-8")
    _run_sync(tmp_path, streaming=False)
    assert "LIVEKIT_ROOM_CONTROL=livekit" in root.read_text(encoding="utf-8").splitlines()

    root.write_text("LIVEKIT_ROOM_CONTROL=none\n", encoding="utf-8")
    _run_sync(tmp_path, streaming=False)
    assert "LIVEKIT_ROOM_CONTROL=none" in root.read_text(encoding="utf-8").splitlines()


def test_new_env_with_streaming_on_uses_room_control_livekit(tmp_path: Path) -> None:
    _run_sync(tmp_path, streaming=True)
    lines = (tmp_path / ".env").read_text(encoding="utf-8").splitlines()
    assert lines.count("LIVEKIT_ROOM_CONTROL=livekit") == 1
    assert "LIVEKIT_ROOM_CONTROL=none" not in lines


def test_sync_writes_dashboard_env_local_and_keeps_other_vite_keys(tmp_path: Path) -> None:
    dash = tmp_path / "frontend" / "dashboard" / ".env.local"
    dash.parent.mkdir(parents=True)
    dash.write_text("VITE_API_BASE_URL=http://old:8000/api/v1/\nVITE_OTHER=1\n", encoding="utf-8")
    _run_sync(tmp_path, streaming=False)
    lines = dash.read_text(encoding="utf-8").splitlines()
    assert "VITE_API_BASE_URL=http://192.168.10.210:8000/api/v1/" in lines
    assert "VITE_OTHER=1" in lines


def test_sync_never_prints_secret(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / ".env").write_text(f"LIVEKIT_API_SECRET=old-{SECRET}\n", encoding="utf-8")
    _, output = _run_sync(tmp_path, streaming=True)
    captured = capsys.readouterr()
    assert SECRET not in output and SECRET not in captured.out + captured.err
    assert "LIVEKIT_API_SECRET=<redacted>" in output


def test_sync_main_cli_never_prints_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sync_mod, "LK_ENV", _lk_env(tmp_path))
    monkeypatch.setattr(sync_mod, "ROOT_ENV", tmp_path / ".env")
    monkeypatch.setattr(sync_mod, "DASHBOARD_ENV", tmp_path / "dash" / ".env.local")
    monkeypatch.setattr(sync_mod, "LK_CONFIG", tmp_path / "missing.yaml")
    assert sync_mod.main(["--lan-ip", "10.0.0.7", "--streaming", "on"]) == 0
    out = capsys.readouterr().out
    assert SECRET not in out
    assert "MEDIA_STREAMING_ENABLED=true" in out
    assert "LIVEKIT_URL=ws://10.0.0.7:7880" in (tmp_path / ".env").read_text(encoding="utf-8")


def test_sync_warns_when_livekit_node_ip_differs(tmp_path: Path) -> None:
    cfg = tmp_path / "livekit" / "config" / "livekit.lan.yaml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('rtc:\n  node_ip: "192.168.1.119"\n', encoding="utf-8")
    _, output = _run_sync(tmp_path, streaming=False)
    assert "WARNING" in output and "192.168.1.119" in output


def test_sync_missing_livekit_env_fails_without_writing(tmp_path: Path) -> None:
    lines: list[str] = []
    code = sync_mod.sync(
        lan_ip="10.0.0.7",
        streaming=False,
        lk_env=tmp_path / "nope.env",
        root_env=tmp_path / ".env",
        dashboard_env=tmp_path / ".env.local",
        lk_config=tmp_path / "x.yaml",
        echo=lines.append,
    )
    assert code == 1
    assert not (tmp_path / ".env").exists()


def test_update_env_text_preserves_crlf() -> None:
    text, changed, added = sync_mod.update_env_text("A=1\r\nB=2\r\n", {"B": "3", "C": "4"})
    assert text.startswith("A=1\r\nB=3\r\n")
    assert changed == ["B"] and added == ["C"]
    assert "\n" not in text.replace("\r\n", "")


# --------------------------------------------------------------------------- livekit_lan_setup

_REPO_LIVEKIT = Path(__file__).resolve().parents[2] / "livekit"


def _livekit_dir(tmp_path: Path) -> Path:
    lk = tmp_path / "livekit"
    (lk / "config").mkdir(parents=True)
    (lk / "docker-compose.example.yml").write_text(
        (_REPO_LIVEKIT / "docker-compose.example.yml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (lk / "config" / "livekit.lan.example.yaml").write_text(
        (_REPO_LIVEKIT / "config" / "livekit.lan.example.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return lk


def test_setup_creates_all_files_with_node_ip_and_secret(tmp_path: Path) -> None:
    lk = _livekit_dir(tmp_path)
    lines: list[str] = []
    assert setup_mod.setup(lan_ip="192.168.10.210", livekit_dir=lk, echo=lines.append) == 0

    config = (lk / "config" / "livekit.lan.yaml").read_text(encoding="utf-8")
    assert re.search(r'^\s*node_ip:\s*"192\.168\.10\.210"\s*$', config, re.M)
    assert "REPLACE_WITH_LAN_IPV4" not in config
    assert "udp_port: 7882" in config

    assert (lk / "docker-compose.yml").read_text(encoding="utf-8") == (
        lk / "docker-compose.example.yml"
    ).read_text(encoding="utf-8")

    env = sync_mod.parse_env((lk / ".env").read_text(encoding="utf-8"))
    assert env["LIVEKIT_API_KEY"] == "devkey"
    assert len(env["LIVEKIT_API_SECRET"]) == 48 and env["LIVEKIT_API_SECRET"].isalnum()
    assert env["LIVEKIT_NODE_IP"] == "192.168.10.210"
    assert env["LIVEKIT_API_SECRET"] not in "\n".join(lines)


def test_setup_never_overwrites_without_force(tmp_path: Path) -> None:
    lk = _livekit_dir(tmp_path)
    (lk / ".env").write_text("LIVEKIT_API_SECRET=keep-me\n", encoding="utf-8")
    (lk / "config" / "livekit.lan.yaml").write_text("custom: true\n", encoding="utf-8")
    lines: list[str] = []
    setup_mod.setup(lan_ip="10.0.0.7", livekit_dir=lk, echo=lines.append)
    assert (lk / ".env").read_text(encoding="utf-8") == "LIVEKIT_API_SECRET=keep-me\n"
    assert (lk / "config" / "livekit.lan.yaml").read_text(encoding="utf-8") == "custom: true\n"
    assert (lk / "docker-compose.yml").is_file()  # missing one is still created
    assert sum("KEEP" in line for line in lines) == 2


def test_setup_force_regenerates(tmp_path: Path) -> None:
    lk = _livekit_dir(tmp_path)
    (lk / ".env").write_text("LIVEKIT_API_SECRET=old\n", encoding="utf-8")
    setup_mod.setup(
        lan_ip="10.0.0.7", force=True, livekit_dir=lk,
        secret_factory=lambda: SECRET, echo=lambda _: None,
    )
    env = sync_mod.parse_env((lk / ".env").read_text(encoding="utf-8"))
    assert env["LIVEKIT_API_SECRET"] == SECRET
    assert 'node_ip: "10.0.0.7"' in (lk / "config" / "livekit.lan.yaml").read_text(encoding="utf-8")


def test_setup_main_cli_with_explicit_ip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lk = _livekit_dir(tmp_path)
    monkeypatch.setattr(setup_mod, "LIVEKIT_DIR", lk)
    assert setup_mod.main(["--lan-ip", "10.0.0.7"]) == 0
    secret = sync_mod.parse_env((lk / ".env").read_text(encoding="utf-8"))["LIVEKIT_API_SECRET"]
    out = capsys.readouterr().out
    assert secret not in out and "<redacted" in out


def test_generated_secrets_are_random() -> None:
    assert setup_mod.generate_secret() != setup_mod.generate_secret()


def test_render_lan_config_requires_single_node_ip() -> None:
    with pytest.raises(ValueError):
        setup_mod.render_lan_config("rtc:\n  tcp_port: 7881\n", "10.0.0.7")


# --------------------------------------------------------------------------- committed examples


def test_examples_use_single_udp_port_without_windows_reserved_range() -> None:
    compose = (_REPO_LIVEKIT / "docker-compose.example.yml").read_text(encoding="utf-8")
    config = (_REPO_LIVEKIT / "config" / "livekit.lan.example.yaml").read_text(encoding="utf-8")
    mappings = re.findall(r'^\s*-\s*"(\d[^"]*)"', compose, re.M)
    assert not any("-" in m.split(":")[0] for m in mappings), mappings  # no port ranges
    assert not any(m.startswith("50") for m in mappings), mappings
    for mapping in ('"7880:7880"', '"7881:7881"', '"7881:7881/udp"', '"7882:7882/udp"'):
        assert mapping in compose
    assert "port_range_start" not in config and "port_range_end" not in config
    assert re.search(r"^\s*udp_port:\s*7882\s*$", config, re.M)
