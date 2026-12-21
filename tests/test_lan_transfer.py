"""Unit tests for LocalSend-style LAN Wi-Fi vault transfer."""

from __future__ import annotations

import hashlib
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from src.lan_transfer import (
    DEFAULT_TRANSFER_PORT,
    MAX_PIN_ATTEMPTS,
    LanTransferReceiver,
    build_pairing_uri,
    generate_pairing_pin,
    pairing_qr_svg_bytes,
    parse_host_port,
    parse_pairing_uri,
    pull_vault_payload,
    send_vault_payload,
)
from src.ui.lan_transfer_dialog import open_lan_transfer_dialog


def test_generate_pairing_pin_is_six_digits():
    for _ in range(10):
        pin = generate_pairing_pin()
        assert len(pin) == 6
        assert pin.isdigit()


def test_parse_host_port_variants():
    assert parse_host_port("192.168.1.5") == ("192.168.1.5", DEFAULT_TRANSFER_PORT)
    assert parse_host_port("192.168.1.5:60000") == ("192.168.1.5", 60000)
    with pytest.raises(ValueError):
        parse_host_port("")
    with pytest.raises(ValueError):
        parse_host_port("192.168.1.5:abc")
    with pytest.raises(ValueError):
        parse_host_port("192.168.1.5:70000")


def test_lan_transfer_accept_roundtrip():
    received: list[bytes] = []
    sample = b"encrypted-vault-payload-v1"
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        received.append(offer.payload)
        receiver.resolve_offer(offer.transfer_id, accepted=True)

    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="123456",
        on_offer=on_offer,
    )
    receiver.start()
    try:
        resp = send_vault_payload("127.0.0.1", receiver.port, "123456", sample, sender_name="Phone", timeout=5.0)
        assert resp["status"] == "accepted"
        assert received == [sample]
    finally:
        receiver.stop()


def test_lan_transfer_decline_raises_error():
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        receiver.resolve_offer(offer.transfer_id, accepted=False)

    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="654321",
        on_offer=on_offer,
    )
    receiver.start()
    try:
        with pytest.raises(RuntimeError, match="declined"):
            send_vault_payload("127.0.0.1", receiver.port, "654321", b"data", timeout=5.0)
    finally:
        receiver.stop()


def test_lan_transfer_wrong_pin_lockout():
    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="111222",
    )
    receiver.start()
    try:
        for _ in range(MAX_PIN_ATTEMPTS):
            with pytest.raises(RuntimeError, match="Invalid pairing PIN|Too many wrong"):
                send_vault_payload("127.0.0.1", receiver.port, "000000", b"data", timeout=5.0)
        assert receiver.is_locked_out() is True
        with pytest.raises(RuntimeError, match="Too many wrong"):
            send_vault_payload("127.0.0.1", receiver.port, "111222", b"data", timeout=5.0)
    finally:
        receiver.stop()


def test_lan_transfer_checksum_mismatch_rejected():
    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="333444",
    )
    receiver.start()
    try:
        bad_sha = hashlib.sha256(b"other").hexdigest()
        req = urllib.request.Request(
            f"http://127.0.0.1:{receiver.port}/transfer",
            data=b"actual",
            method="POST",
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Length": "6",
                "X-PassGuard-Pin": "333444",
                "X-PassGuard-Sha256": bad_sha,
            },
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=5.0)
        assert exc_info.value.code == 400
    finally:
        receiver.stop()


def test_lan_transfer_dialog_smoke_mobile_and_desktop(tmp_path):
    vault_file = tmp_path / "vault.passguard"
    vault_file.write_bytes(b"mock-encrypted")

    for width in (360, 1280):
        shown = []
        page = SimpleNamespace(width=width, update=lambda: None)
        open_lan_transfer_dialog(
            page,
            vault_filepath=str(vault_file),
            on_payload_received=lambda _payload: None,
            show_dialog=lambda d: shown.append(d),
            close_dialog=lambda d: shown.remove(d) if d in shown else None,
        )
        assert len(shown) == 1
        dialog = shown[0]
        assert dialog.scrollable is True
        assert dialog.content.width <= (width - 64 if width < 520 else 380)
        dialog.on_dismiss(None)
        assert shown == []


def test_lan_transfer_pull_accept_roundtrip(tmp_path):
    vault_file = tmp_path / "vault.passguard"
    sample = b"phone-encrypted-vault-bytes-v2"
    vault_file.write_bytes(sample)
    seen_directions: list[str] = []
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        seen_directions.append(offer.direction)
        receiver.resolve_offer(offer.transfer_id, accepted=True)

    receiver = LanTransferReceiver(
        vault_filepath=str(vault_file),
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="246810",
        on_offer=on_offer,
    )
    receiver.start()
    try:
        pulled = pull_vault_payload("127.0.0.1", receiver.port, "246810", requester_name="PC", timeout=5.0)
        assert pulled == sample
        assert seen_directions == ["pull"]
    finally:
        receiver.stop()


def test_lan_transfer_pull_decline_raises_error(tmp_path):
    vault_file = tmp_path / "vault.passguard"
    vault_file.write_bytes(b"encrypted")
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        receiver.resolve_offer(offer.transfer_id, accepted=False)

    receiver = LanTransferReceiver(
        vault_filepath=str(vault_file),
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="135790",
        on_offer=on_offer,
    )
    receiver.start()
    try:
        with pytest.raises(RuntimeError, match="declined"):
            pull_vault_payload("127.0.0.1", receiver.port, "135790", timeout=5.0)
    finally:
        receiver.stop()


def test_lan_transfer_pull_wrong_pin_rejected(tmp_path):
    vault_file = tmp_path / "vault.passguard"
    vault_file.write_bytes(b"encrypted")
    receiver = LanTransferReceiver(
        vault_filepath=str(vault_file),
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="999888",
    )
    receiver.start()
    try:
        with pytest.raises(RuntimeError, match="Invalid pairing PIN"):
            pull_vault_payload("127.0.0.1", receiver.port, "000111", timeout=5.0)
    finally:
        receiver.stop()


def test_lan_transfer_pull_missing_vault_returns_404(tmp_path):
    missing_file = tmp_path / "missing.passguard"
    receiver = LanTransferReceiver(
        vault_filepath=str(missing_file),
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="555666",
    )
    receiver.start()
    try:
        with pytest.raises(RuntimeError, match="No saved vault"):
            pull_vault_payload("127.0.0.1", receiver.port, "555666", timeout=5.0)
    finally:
        receiver.stop()


def test_pairing_uri_roundtrip_and_invalid():
    uri = build_pairing_uri("192.168.2.8", 53319, "482910", "Kyle Phone")
    assert uri.startswith("passguard://lan?")
    assert parse_pairing_uri(uri) == ("192.168.2.8", 53319, "482910", "Kyle Phone")
    assert parse_pairing_uri("192.168.2.8:53319") is None
    assert parse_pairing_uri("passguard://lan?h=&p=53319") is None
    assert parse_pairing_uri("passguard://lan?h=192.168.2.8&p=99999") is None


def test_pairing_qr_svg_bytes_returns_valid_svg():
    uri = build_pairing_uri("192.168.2.8", 53319, "123456", "Pixel")
    svg_bytes = pairing_qr_svg_bytes(uri)
    assert isinstance(svg_bytes, bytes)
    assert b"<svg" in svg_bytes
    assert b"</svg>" in svg_bytes
