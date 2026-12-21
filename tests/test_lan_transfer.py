"""Unit tests for LocalSend-style LAN Wi-Fi vault transfer."""

from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from src import lan_transfer
from src.lan_transfer import (
    APP_TAG,
    DEFAULT_TRANSFER_PORT,
    MAX_PIN_ATTEMPTS,
    PROTO_VERSION,
    LanPeerDiscovery,
    LanTransferReceiver,
    IncomingTransfer,
    build_pairing_uri,
    generate_pairing_pin,
    pairing_qr_svg_bytes,
    parse_host_port,
    parse_pairing_uri,
    ping_receiver,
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
    assert b'viewBox="' in svg_bytes
    assert b'<path fill="#0F172A"' in svg_bytes
    assert b"stroke=" not in svg_bytes
    assert b"qrline" not in svg_bytes


class _FakeUdpSocket:
    def __init__(self, packets: list[tuple[bytes, tuple[str, int]]]) -> None:
        self._packets = list(packets)
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    def setsockopt(self, *_args, **_kwargs) -> None:
        pass

    def bind(self, _addr) -> None:
        pass

    def settimeout(self, _timeout) -> None:
        pass

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        self.sent.append((data, addr))
        return len(data)

    def recvfrom(self, _bufsize: int) -> tuple[bytes, tuple[str, int]]:
        if not self._packets:
            raise OSError("no more packets")
        return self._packets.pop(0)

    def close(self) -> None:
        self.closed = True


_MALFORMED_DISCOVERY_PAYLOADS = [
    b"[]",
    b"null",
    b'"x"',
    json.dumps({"app": APP_TAG, "mode": "receive", "id": "1", "port": "bad"}).encode("utf-8"),
]


def test_listen_loop_ignores_malformed_json_and_discovers_valid_peer():
    valid_beacon = json.dumps(
        {
            "app": APP_TAG,
            "mode": "receive",
            "id": "peer-valid",
            "name": "Pixel",
            "port": 53319,
            "version": "1.0",
        }
    ).encode("utf-8")
    packets = [(payload, ("192.168.1.10", 53318)) for payload in _MALFORMED_DISCOVERY_PAYLOADS]
    packets.append((valid_beacon, ("192.168.1.25", 53318)))

    discovery = LanPeerDiscovery(discovery_port=53318)
    fake_sock = _FakeUdpSocket(packets)
    discovery._sock = fake_sock

    discovery._listen_loop()

    peers = discovery.list_peers()
    assert len(peers) == 1
    assert peers[0].device_id == "peer-valid"
    assert peers[0].host == "192.168.1.25"
    assert peers[0].port == 53319
    assert fake_sock.closed is True


def test_probe_reply_loop_ignores_malformed_json_and_replies_to_valid_probe(monkeypatch):
    valid_probe = json.dumps(
        {"app": APP_TAG, "proto": PROTO_VERSION, "mode": "probe"}
    ).encode("utf-8")
    packets = [(payload, ("192.168.1.10", 53318)) for payload in _MALFORMED_DISCOVERY_PAYLOADS]
    packets.append((valid_probe, ("192.168.1.30", 54321)))

    fake_sock = _FakeUdpSocket(packets)
    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=53319,
        enable_broadcast=False,
        pairing_pin="123456",
    )
    receiver.port = 53319
    monkeypatch.setattr(lan_transfer.socket, "socket", lambda *_args, **_kwargs: fake_sock)
    receiver._probe_reply_loop()

    assert len(fake_sock.sent) == 1
    reply_bytes, reply_addr = fake_sock.sent[0]
    assert reply_addr == ("192.168.1.30", 54321)
    reply_msg = json.loads(reply_bytes.decode("utf-8"))
    assert reply_msg["app"] == APP_TAG
    assert reply_msg["mode"] == "receive"
    assert reply_msg["port"] == 53319
    assert fake_sock.closed is True


def test_lan_transfer_non_ascii_device_name_roundtrip(tmp_path):
    seen_names: list[str] = []
    unicode_name = "Máy tính Kyle 🔐"
    vault_file = tmp_path / "vault.passguard"
    vault_file.write_bytes(b"encrypted-data")
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        seen_names.append(offer.sender_name)
        receiver.resolve_offer(offer.transfer_id, accepted=True)

    receiver = LanTransferReceiver(
        vault_filepath=str(vault_file),
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="777888",
        on_offer=on_offer,
    )
    receiver.start()
    try:
        resp = send_vault_payload(
            "127.0.0.1",
            receiver.port,
            "777888",
            b"push-payload",
            sender_name=unicode_name,
            timeout=5.0,
        )
        assert resp["status"] == "accepted"

        pulled = pull_vault_payload(
            "127.0.0.1",
            receiver.port,
            "777888",
            requester_name=unicode_name,
            timeout=5.0,
        )
        assert pulled == b"encrypted-data"
        assert seen_names == [unicode_name, unicode_name]
    finally:
        receiver.stop()


@pytest.mark.parametrize(
    "bad_host",
    [
        "192.168.1.10 bad",
        "192.168.1.10\tbad",
        "192.168.1.10/path",
        "192.168.1.10\\path",
        "user@192.168.1.10",
        "192.168.1.10?x=1",
        "192.168.1.10#frag",
    ],
)
def test_parse_pairing_uri_rejects_malformed_host(bad_host):
    uri = build_pairing_uri(bad_host, 53319, "123456", "Phone")
    assert parse_pairing_uri(uri) is None


def test_lan_transfer_pending_offer_cap_returns_503():
    assert lan_transfer.MAX_PENDING_OFFERS == 1
    offers_seen: list[str] = []
    offer_pending = threading.Event()
    receiver: LanTransferReceiver | None = None

    def on_offer(offer):
        offers_seen.append(offer.transfer_id)
        if len(offers_seen) >= 1:
            offer_pending.set()

    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="444555",
        on_offer=on_offer,
    )
    receiver.start()
    threads: list[threading.Thread] = []
    try:
        def send_hold():
            try:
                send_vault_payload(
                    "127.0.0.1",
                    receiver.port,
                    "444555",
                    b"hold",
                    sender_name="Sender",
                    timeout=5.0,
                    preflight=False,
                )
            except Exception:
                pass

        t = threading.Thread(target=send_hold, daemon=True)
        t.start()
        threads.append(t)

        assert offer_pending.wait(timeout=3.0)
        assert len(offers_seen) == 1

        with pytest.raises(RuntimeError, match="busy"):
            send_vault_payload(
                "127.0.0.1",
                receiver.port,
                "444555",
                b"overflow",
                sender_name="Extra",
                timeout=5.0,
                preflight=False,
            )
    finally:
        for offer_id in list(offers_seen):
            receiver.resolve_offer(offer_id, accepted=False)
        for t in threads:
            t.join(timeout=2.0)
        receiver.stop()


@pytest.mark.parametrize(
    "body",
    [
        b'{"app": "other-app"}',
        b"[]",
        b"not-valid-json",
    ],
)
def test_ping_receiver_rejects_non_passguard_or_invalid_json(monkeypatch, body):
    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return body

    monkeypatch.setattr(lan_transfer.urllib.request, "urlopen", lambda *_args, **_kwargs: _FakeResp())
    with pytest.raises(RuntimeError, match="Target did not respond as a PassGuard LAN host."):
        ping_receiver("127.0.0.1", 53319, timeout=1.0)


def test_register_offer_clears_slot_when_callback_raises():
    def bad_callback(_offer):
        raise RuntimeError("ui callback failed")

    receiver = LanTransferReceiver(
        bind_host="127.0.0.1",
        transfer_port=0,
        enable_broadcast=False,
        pairing_pin="123456",
        on_offer=bad_callback,
    )
    offer = IncomingTransfer(
        transfer_id="offer-1",
        sender_name="Sender",
        sender_ip="127.0.0.1",
        payload=b"data",
        sha256="abc",
    )
    with pytest.raises(RuntimeError, match="ui callback failed"):
        receiver.register_offer(offer)

    assert receiver._pending_offers == {}
