"""LocalSend-style LAN Wi-Fi vault transfer (100% Python stdlib).

Transfers only the already-encrypted `vault.passguard` payload over the local
network with:
- UDP broadcast discovery (plus manual IP:Port fallback for AP-isolated Wi-Fi)
- Session-scoped 6-digit pairing PIN (constant-time comparison + 5-try limit)
- SHA-256 integrity verification and explicit receiver Accept/Reject approval
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import platform
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from src.version import APP_VERSION

DISCOVERY_PORT = 53318
DEFAULT_TRANSFER_PORT = 53319
PROTO_VERSION = 1
MAX_PAYLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PIN_ATTEMPTS = 5
MAX_PENDING_OFFERS = 1
PEER_TTL_SECONDS = 6.0
APPROVAL_TIMEOUT_SECONDS = 90.0
APP_TAG = "passguard-lan"


@dataclass(frozen=True)
class LanPeer:
    device_id: str
    name: str
    host: str
    port: int
    version: str
    last_seen: float = field(default_factory=time.monotonic)


@dataclass
class IncomingTransfer:
    transfer_id: str
    sender_name: str
    sender_ip: str
    payload: bytes
    sha256: str
    direction: str = "push"  # "push" (incoming vault) or "pull" (outgoing share request)
    received_at: float = field(default_factory=time.monotonic)
    decision_event: threading.Event = field(default_factory=threading.Event)
    accepted: bool = False


def get_device_name() -> str:
    """Return a friendly short device label for LAN discovery."""
    for env_key in ("PASSGUARD_DEVICE_NAME", "HOSTNAME"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return val[:32]
    host = (socket.gethostname() or "").strip()
    if host and host.lower() != "localhost":
        return host[:32]
    system = platform.system() or "Device"
    return f"PassGuard ({system})"[:32]


def get_local_ip() -> str:
    """Best-effort LAN IPv4 address without sending external traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def generate_pairing_pin() -> str:
    """Generate a random 6-digit pairing PIN string."""
    return f"{secrets.randbelow(1_000_000):06d}"


def build_pairing_uri(host: str, port: int, pin: str, name: str = "") -> str:
    """Build a compact offline pairing URI for QR codes and copy/paste."""
    params = {"h": host.strip(), "p": str(int(port)), "pin": pin.strip()}
    clean_name = (name or "").strip()[:32]
    if clean_name:
        params["n"] = clean_name
    return f"passguard://lan?{urllib.parse.urlencode(params)}"


def parse_pairing_uri(raw: str) -> tuple[str, int, str, str] | None:
    """Parse a `passguard://lan?...` pairing URI into (host, port, pin, name), or None."""
    text = (raw or "").strip()
    if not text.lower().startswith("passguard://lan"):
        return None
    parsed = urllib.parse.urlparse(text)
    qs = urllib.parse.parse_qs(parsed.query)
    host = (qs.get("h") or [""])[0].strip()
    port_raw = (qs.get("p") or [str(DEFAULT_TRANSFER_PORT)])[0].strip()
    pin = (qs.get("pin") or [""])[0].strip()
    name = (qs.get("n") or [""])[0].strip()[:32]
    if not host or any(ch.isspace() or ch in "/\\@?#" for ch in host):
        return None
    try:
        port = int(port_raw)
    except ValueError:
        return None
    if not (1 <= port <= 65535):
        return None
    return host, port, pin, name


def pairing_qr_svg_bytes(uri: str, *, dark: str = "#0F172A", light: str = "#FFFFFF", scale: int = 5) -> bytes:
    """Generate crisp fill-based SVG QR code bytes using pure-Python segno.

    Uses filled horizontal run paths (no stroke/transform) so Flutter's SVG
    renderer displays solid square modules on both Windows and Android.
    """
    import segno

    border = 2
    qr = segno.make(uri, error="m")
    matrix = qr.matrix
    matrix_size = len(matrix)
    total = matrix_size + border * 2
    px_size = total * max(1, int(scale))

    commands: list[str] = []
    for r, row in enumerate(matrix):
        y = r + border
        c = 0
        while c < len(row):
            if row[c]:
                start = c
                while c < len(row) and row[c]:
                    c += 1
                run_len = c - start
                commands.append(f"M{start + border} {y}h{run_len}v1h-{run_len}z")
            else:
                c += 1

    path_d = "".join(commands)
    svg = (
        f'<?xml version="1.0" encoding="utf-8"?>'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{px_size}" height="{px_size}" '
        f'viewBox="0 0 {total} {total}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="{light}"/>'
        f'<path fill="{dark}" d="{path_d}"/>'
        f'</svg>'
    )
    return svg.encode("utf-8")


def parse_host_port(raw: str, default_port: int = DEFAULT_TRANSFER_PORT) -> tuple[str, int]:
    """Parse '192.168.1.10' or '192.168.1.10:53319' into (host, port)."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("Please enter an IP address.")
    if ":" in text:
        host_part, port_part = text.rsplit(":", 1)
        host = host_part.strip()
        try:
            port = int(port_part.strip())
        except ValueError as exc:
            raise ValueError("Port must be a number.") from exc
        if not (1 <= port <= 65535):
            raise ValueError("Port must be between 1 and 65535.")
    else:
        host = text
        port = default_port
    if not host:
        raise ValueError("Invalid IP address.")
    return host, port


def _subnet_broadcast_targets(local_ip: str) -> list[str]:
    """Return limited broadcast plus /24 directed broadcast for reliable LAN discovery."""
    targets = ["255.255.255.255"]
    parts = (local_ip or "").split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts) and not local_ip.startswith("127."):
        directed = ".".join((*parts[:3], "255"))
        if directed not in targets:
            targets.append(directed)
    return targets


def _is_valid_sha256(payload: bytes, expected_hex: str) -> bool:
    actual = hashlib.sha256(payload).hexdigest()
    return hmac.compare_digest(actual.lower(), (expected_hex or "").strip().lower())


def _make_handler(receiver: "LanTransferReceiver"):
    class TransferHandler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return  # Keep stdout/stderr clean

        def _send_json(self, status: int, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)
            try:
                self.wfile.flush()
            except OSError:
                pass

        def _drain_body(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return
            if 0 < length <= 256 * 1024:
                try:
                    self.rfile.read(length)
                except OSError:
                    pass

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/ping":
                self._send_json(
                    200,
                    {
                        "app": APP_TAG,
                        "proto": PROTO_VERSION,
                        "name": receiver.device_name,
                        "version": APP_VERSION,
                        "id": receiver.device_id,
                    },
                )
                return
            if self.path == "/vault":
                if receiver.is_locked_out():
                    self._send_json(429, {"error": "Too many wrong PIN attempts. Restart Host mode."})
                    return
                provided_pin = (self.headers.get("X-PassGuard-Pin") or "").strip()
                if not receiver.verify_pin(provided_pin):
                    remaining = receiver.remaining_attempts()
                    self._send_json(
                        401,
                        {
                            "error": f"Invalid pairing PIN ({remaining} attempt(s) left)."
                            if remaining > 0
                            else "Too many wrong PIN attempts. Restart Host mode."
                        },
                    )
                    return
                vault_bytes = receiver.read_vault_payload()
                if not vault_bytes:
                    self._send_json(404, {"error": "No saved vault.passguard found on host device."})
                    return
                if len(vault_bytes) > MAX_PAYLOAD_BYTES:
                    self._send_json(413, {"error": "Vault payload exceeds 10 MB limit."})
                    return

                requester_name = (
                    urllib.parse.unquote(self.headers.get("X-PassGuard-Device") or "Unknown device").strip()[:48]
                    or "Unknown device"
                )
                requester_ip = self.client_address[0] if self.client_address else ""
                sha256_hex = hashlib.sha256(vault_bytes).hexdigest()
                offer = IncomingTransfer(
                    transfer_id=secrets.token_hex(8),
                    sender_name=requester_name,
                    sender_ip=requester_ip,
                    payload=vault_bytes,
                    sha256=sha256_hex,
                    direction="pull",
                )
                if not receiver.register_offer(offer):
                    self._send_json(503, {"error": "Host is busy with another transfer request."})
                    return
                decided = offer.decision_event.wait(timeout=APPROVAL_TIMEOUT_SECONDS)
                if not decided:
                    receiver.clear_offer(offer.transfer_id)
                    self._send_json(408, {"error": "Host did not respond in time."})
                    return
                if not offer.accepted:
                    self._send_json(403, {"error": "Pull request declined by host."})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(vault_bytes)))
                self.send_header("X-PassGuard-Sha256", sha256_hex)
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(vault_bytes)
                try:
                    self.wfile.flush()
                except OSError:
                    pass
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/transfer":
                self._send_json(404, {"error": "Not found"})
                return

            if receiver.is_locked_out():
                self._drain_body()
                self._send_json(429, {"error": "Too many wrong PIN attempts. Restart Receive mode."})
                return

            provided_pin = (self.headers.get("X-PassGuard-Pin") or "").strip()
            if not receiver.verify_pin(provided_pin):
                self._drain_body()
                remaining = receiver.remaining_attempts()
                self._send_json(
                    401,
                    {
                        "error": f"Invalid pairing PIN ({remaining} attempt(s) left)."
                        if remaining > 0
                        else "Too many wrong PIN attempts. Restart Receive mode."
                    },
                )
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length."})
                return

            if content_length <= 0:
                self._send_json(400, {"error": "Empty vault payload."})
                return
            if content_length > MAX_PAYLOAD_BYTES:
                self._send_json(413, {"error": "Vault payload exceeds 10 MB limit."})
                return

            try:
                payload = self.rfile.read(content_length)
            except (socket.timeout, TimeoutError):
                self._send_json(408, {"error": "Upload timed out."})
                return
            except OSError:
                self._send_json(400, {"error": "Incomplete upload."})
                return
            if len(payload) != content_length:
                self._send_json(400, {"error": "Incomplete upload."})
                return

            expected_sha = (self.headers.get("X-PassGuard-Sha256") or "").strip()
            if expected_sha and not _is_valid_sha256(payload, expected_sha):
                self._send_json(400, {"error": "Checksum mismatch. Please try again."})
                return

            sender_name = (
                urllib.parse.unquote(self.headers.get("X-PassGuard-Device") or "Unknown device").strip()[:48]
                or "Unknown device"
            )
            sender_ip = self.client_address[0] if self.client_address else ""
            offer = IncomingTransfer(
                transfer_id=secrets.token_hex(8),
                sender_name=sender_name,
                sender_ip=sender_ip,
                payload=payload,
                sha256=hashlib.sha256(payload).hexdigest(),
            )
            if not receiver.register_offer(offer):
                self._send_json(503, {"error": "Host is busy with another transfer request."})
                return

            decided = offer.decision_event.wait(timeout=APPROVAL_TIMEOUT_SECONDS)
            if not decided:
                receiver.clear_offer(offer.transfer_id)
                self._send_json(408, {"error": "Receiver did not respond in time."})
                return
            if not offer.accepted:
                self._send_json(403, {"error": "Transfer declined by receiver."})
                return
            self._send_json(200, {"status": "accepted", "transfer_id": offer.transfer_id})

    return TransferHandler


class LanTransferReceiver:
    """Hosts a temporary LAN HTTP endpoint and broadcasts UDP presence."""

    def __init__(
        self,
        *,
        on_offer: Callable[[IncomingTransfer], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        vault_filepath: str | None = None,
        device_name: str | None = None,
        bind_host: str = "0.0.0.0",
        transfer_port: int = DEFAULT_TRANSFER_PORT,
        discovery_port: int = DISCOVERY_PORT,
        enable_broadcast: bool = True,
        pairing_pin: str | None = None,
    ) -> None:
        self.device_id = secrets.token_hex(6)
        self.device_name = (device_name or get_device_name())[:32]
        self.vault_filepath = vault_filepath
        self.bind_host = bind_host
        self.requested_port = transfer_port
        self.discovery_port = discovery_port
        self.enable_broadcast = enable_broadcast
        self.pin = pairing_pin or generate_pairing_pin()
        self.local_ip = get_local_ip()
        self.on_offer = on_offer
        self.on_status = on_status

        self._lock = threading.Lock()
        self._pin_failures = 0
        self._stop_event = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._broadcast_thread: threading.Thread | None = None
        self._probe_thread: threading.Thread | None = None
        self._probe_sock: socket.socket | None = None
        self._pending_offers: dict[str, IncomingTransfer] = {}
        self.port: int = 0

    def read_vault_payload(self) -> bytes:
        path = self.vault_filepath
        if not path or not os.path.exists(path):
            return b""
        try:
            with open(path, "rb") as fh:
                return fh.read(MAX_PAYLOAD_BYTES + 1)
        except OSError:
            return b""

    def is_locked_out(self) -> bool:
        with self._lock:
            return self._pin_failures >= MAX_PIN_ATTEMPTS

    def remaining_attempts(self) -> int:
        with self._lock:
            return max(0, MAX_PIN_ATTEMPTS - self._pin_failures)

    def verify_pin(self, provided_pin: str) -> bool:
        with self._lock:
            if self._pin_failures >= MAX_PIN_ATTEMPTS:
                return False
            if hmac.compare_digest(self.pin, provided_pin):
                return True
            self._pin_failures += 1
            return False

    def register_offer(self, offer: IncomingTransfer) -> bool:
        with self._lock:
            if len(self._pending_offers) >= MAX_PENDING_OFFERS:
                return False
            self._pending_offers[offer.transfer_id] = offer
        if self.on_offer:
            try:
                self.on_offer(offer)
            except Exception:
                self.clear_offer(offer.transfer_id)
                raise
        return True

    def clear_offer(self, transfer_id: str) -> None:
        with self._lock:
            self._pending_offers.pop(transfer_id, None)

    def resolve_offer(self, transfer_id: str, accepted: bool) -> IncomingTransfer | None:
        with self._lock:
            offer = self._pending_offers.pop(transfer_id, None)
        if offer is None:
            return None
        offer.accepted = accepted
        offer.decision_event.set()
        return offer

    def start(self) -> None:
        if self._server is not None:
            return
        self._stop_event.clear()
        handler_cls = _make_handler(self)
        try:
            server = ThreadingHTTPServer((self.bind_host, self.requested_port), handler_cls)
        except OSError:
            server = ThreadingHTTPServer((self.bind_host, 0), handler_cls)
        server.daemon_threads = True
        self._server = server
        self.port = int(server.server_address[1])

        self._server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        self._server_thread.start()

        if self.enable_broadcast:
            self._broadcast_thread = threading.Thread(target=self._broadcast_loop, daemon=True)
            self._broadcast_thread.start()
            self._probe_thread = threading.Thread(target=self._probe_reply_loop, daemon=True)
            self._probe_thread.start()

        if self.on_status:
            self.on_status(f"Listening on {self.local_ip}:{self.port}")

    def _beacon_bytes(self) -> bytes:
        return json.dumps(
            {
                "app": APP_TAG,
                "proto": PROTO_VERSION,
                "id": self.device_id,
                "name": self.device_name,
                "port": self.port,
                "version": APP_VERSION,
                "mode": "receive",
            }
        ).encode("utf-8")

    def _broadcast_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.5)
            beacon = self._beacon_bytes()
            targets = _subnet_broadcast_targets(self.local_ip)
            while not self._stop_event.is_set():
                for target in targets:
                    try:
                        sock.sendto(beacon, (target, self.discovery_port))
                    except OSError:
                        pass
                self._stop_event.wait(1.2)
        finally:
            sock.close()

    def _probe_reply_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self.discovery_port))
            sock.settimeout(0.5)
            self._probe_sock = sock
            beacon = self._beacon_bytes()
            while not self._stop_event.is_set():
                try:
                    data, addr = sock.recvfrom(1024)
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    msg = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("app") == APP_TAG and msg.get("mode") == "probe":
                    try:
                        sock.sendto(beacon, addr)
                    except OSError:
                        pass
        except OSError:
            pass
        finally:
            self._probe_sock = None
            sock.close()

    def stop(self) -> None:
        self._stop_event.set()
        probe_sock = self._probe_sock
        if probe_sock is not None:
            try:
                probe_sock.close()
            except OSError:
                pass
        with self._lock:
            offers = list(self._pending_offers.values())
            self._pending_offers.clear()
        for offer in offers:
            offer.accepted = False
            offer.decision_event.set()

        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass


class LanPeerDiscovery:
    """Listens for UDP broadcast beacons from PassGuard receivers on LAN."""

    def __init__(
        self,
        *,
        discovery_port: int = DISCOVERY_PORT,
        on_peers_changed: Callable[[list[LanPeer]], None] | None = None,
    ) -> None:
        self.discovery_port = discovery_port
        self.on_peers_changed = on_peers_changed
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._peers: dict[str, LanPeer] = {}
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def list_peers(self) -> list[LanPeer]:
        now = time.monotonic()
        with self._lock:
            expired = [pid for pid, peer in self._peers.items() if now - peer.last_seen > PEER_TTL_SECONDS]
            for pid in expired:
                self._peers.pop(pid, None)
            return sorted(self._peers.values(), key=lambda p: (p.name.lower(), p.host))

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        sock.bind(("", self.discovery_port))
        sock.settimeout(0.5)
        self._sock = sock
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def _listen_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        probe_payload = json.dumps(
            {"app": APP_TAG, "proto": PROTO_VERSION, "mode": "probe"}
        ).encode("utf-8")
        targets = _subnet_broadcast_targets(get_local_ip())
        last_probe = 0.0
        last_snapshot: tuple | None = None

        def _emit_if_changed(peers: list[LanPeer]) -> None:
            nonlocal last_snapshot
            snapshot = tuple((p.device_id, p.name, p.host, p.port, p.version) for p in peers)
            if snapshot != last_snapshot:
                last_snapshot = snapshot
                if self.on_peers_changed:
                    self.on_peers_changed(peers)

        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now - last_probe >= 2.0:
                    last_probe = now
                    for target in targets:
                        try:
                            sock.sendto(probe_payload, (target, self.discovery_port))
                        except OSError:
                            pass
                try:
                    data, addr = sock.recvfrom(2048)
                except socket.timeout:
                    _emit_if_changed(self.list_peers())
                    continue
                except OSError:
                    break

                try:
                    msg = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("app") != APP_TAG or msg.get("mode") != "receive":
                    continue
                device_id = str(msg.get("id") or "").strip()
                try:
                    port = int(msg.get("port") or 0)
                except (ValueError, TypeError):
                    continue
                if not device_id or not (1 <= port <= 65535):
                    continue
                peer = LanPeer(
                    device_id=device_id,
                    name=str(msg.get("name") or "PassGuard")[:32],
                    host=addr[0],
                    port=port,
                    version=str(msg.get("version") or ""),
                )
                with self._lock:
                    self._peers[device_id] = peer
                _emit_if_changed(self.list_peers())
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self._sock = None

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        self._thread = None


def ping_receiver(host: str, port: int, *, timeout: float = 4.0) -> dict:
    """Quick connectivity preflight so blocked ports fail fast instead of hanging 95s."""
    url = f"http://{host}:{port}/ping"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw else {}
    except (http.client.HTTPException, json.JSONDecodeError) as exc:
        raise RuntimeError("Target did not respond as a PassGuard LAN host.") from exc
    except socket.timeout as exc:
        raise RuntimeError(
            f"Connection to {host}:{port} timed out. Check Windows Firewall (Private network) or Wi-Fi AP isolation."
        ) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, socket.timeout) or "timed out" in str(exc).lower():
            raise RuntimeError(
                f"Connection to {host}:{port} timed out. Check Windows Firewall (Private network) or Wi-Fi AP isolation."
            ) from exc
        if isinstance(reason, ConnectionRefusedError) or "refused" in str(exc).lower():
            raise RuntimeError(f"{host}:{port} refused the connection. Make sure Receive mode is open.") from exc
        raise RuntimeError(f"Could not reach {host}:{port} on Wi-Fi ({reason or exc}).") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not reach {host}:{port} on Wi-Fi ({exc}).") from exc
    if raw and (not isinstance(data, dict) or data.get("app") != APP_TAG):
        raise RuntimeError("Target did not respond as a PassGuard LAN host.")
    return data


def send_vault_payload(
    host: str,
    port: int,
    pin: str,
    payload: bytes,
    *,
    sender_name: str | None = None,
    timeout: float = APPROVAL_TIMEOUT_SECONDS + 5.0,
    preflight: bool = True,
) -> dict:
    """Send an encrypted `vault.passguard` payload to a LAN receiver."""
    clean_pin = (pin or "").strip()
    if len(clean_pin) != 6 or not clean_pin.isdigit():
        raise ValueError("Pairing PIN must be 6 digits.")
    if not payload:
        raise ValueError("Vault payload is empty.")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ValueError("Vault payload exceeds 10 MB limit.")

    if preflight:
        ping_receiver(host, port, timeout=4.0)

    sha256_hex = hashlib.sha256(payload).hexdigest()
    url = f"http://{host}:{port}/transfer"
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(payload)),
            "X-PassGuard-Pin": clean_pin,
            "X-PassGuard-Device": urllib.parse.quote((sender_name or get_device_name())[:32], safe=""),
            "X-PassGuard-Sha256": sha256_hex,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"status": "accepted"}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("error") or body
        except json.JSONDecodeError:
            detail = body or f"HTTP {exc.code}"
        raise RuntimeError(detail) from exc
    except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
        raise RuntimeError(f"Transfer to {host}:{port} failed ({exc}).") from exc


def pull_vault_payload(
    host: str,
    port: int,
    pin: str,
    *,
    requester_name: str | None = None,
    timeout: float = APPROVAL_TIMEOUT_SECONDS + 5.0,
    preflight: bool = True,
) -> bytes:
    """Pull an encrypted `vault.passguard` payload from a LAN host (zero inbound firewall needed)."""
    clean_pin = (pin or "").strip()
    if len(clean_pin) != 6 or not clean_pin.isdigit():
        raise ValueError("Pairing PIN must be 6 digits.")

    if preflight:
        ping_receiver(host, port, timeout=4.0)

    url = f"http://{host}:{port}/vault"
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "X-PassGuard-Pin": clean_pin,
            "X-PassGuard-Device": urllib.parse.quote((requester_name or get_device_name())[:32], safe=""),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read(MAX_PAYLOAD_BYTES + 1)
            if not payload:
                raise RuntimeError("Host returned an empty vault payload.")
            if len(payload) > MAX_PAYLOAD_BYTES:
                raise RuntimeError("Vault payload exceeds 10 MB limit.")
            expected_sha = (resp.headers.get("X-PassGuard-Sha256") or "").strip()
            if expected_sha and not _is_valid_sha256(payload, expected_sha):
                raise RuntimeError("Checksum mismatch on received vault. Please try again.")
            return payload
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("error") or body
        except json.JSONDecodeError:
            detail = body or f"HTTP {exc.code}"
        raise RuntimeError(detail) from exc
    except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
        raise RuntimeError(f"Pull from {host}:{port} failed ({exc}).") from exc
