"""Zero-dependency HTTP + RFC 6455 WebSocket bridge for mobile & browser clients."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from net.server import GameServer

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_WS_PAYLOAD = 65536


def _encode_ws_text(payload: dict[str, Any]) -> bytes:
    """Encode a JSON dict as an unmasked RFC 6455 server text frame."""
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    length = len(data)
    if length <= 125:
        header = bytes([0x81, length])
    elif length <= 65535:
        header = struct.pack("!BBH", 0x81, 126, length)
    else:
        header = struct.pack("!BBQ", 0x81, 127, length)
    return header + data


def _encode_ws_control(opcode: int, payload: bytes = b"") -> bytes:
    return bytes([0x80 | opcode, len(payload)]) + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("Socket closed")
        buf.extend(chunk)
    return bytes(buf)


def _read_ws_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Read a single RFC 6455 frame from a client socket."""
    b0, b1 = _recv_exact(sock, 2)
    opcode = b0 & 0x0F
    masked = (b1 & 0x80) != 0
    length = b1 & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _recv_exact(sock, 8))
    if length > _MAX_WS_PAYLOAD:
        raise ValueError(f"WebSocket payload too large: {length}")
    mask_key = _recv_exact(sock, 4) if masked else b""
    payload = _recv_exact(sock, length) if length else b""
    if masked:
        payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return opcode, payload


class WebBridge:
    """Serves web/index.html over HTTP and bridges /ws WebSocket clients into GameServer."""

    def __init__(self, game_server: GameServer, host: str = "0.0.0.0", port: int = 8080) -> None:
        self.game_server = game_server
        self.host = host
        self.port = port
        self.actual_port = port
        self._listen_sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._html_path = Path(__file__).resolve().parent.parent / "web" / "index.html"

    def start(self) -> None:
        if self._running:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(16)
        sock.settimeout(0.25)
        self._listen_sock = sock
        self.actual_port = int(sock.getsockname()[1])
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True, name="TagWebBridge")
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._listen_sock is not None:
            try:
                self._listen_sock.close()
            except OSError:
                pass
            self._listen_sock = None
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _accept_loop(self) -> None:
        assert self._listen_sock is not None
        while self._running:
            try:
                conn, _addr = self._listen_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(5.0)
            t = threading.Thread(target=self._handle_conn, args=(conn,), daemon=True)
            t.start()

    def _read_http_request(self, conn: socket.socket) -> Optional[tuple[str, dict[str, str]]]:
        data = bytearray()
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                return None
            data.extend(chunk)
            if len(data) > 16384:
                return None
        header_block = data.split(b"\r\n\r\n", 1)[0].decode("latin-1")
        lines = header_block.split("\r\n")
        if not lines:
            return None
        parts = lines[0].split(" ")
        if len(parts) < 2:
            return None
        path = parts[1].split("?", 1)[0]
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return path, headers

    def _send_http_response(
        self, conn: socket.socket, status: str, content_type: str, body: bytes
    ) -> None:
        hdr = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n"
        ).encode("ascii")
        conn.sendall(hdr + body)

    def _handle_conn(self, conn: socket.socket) -> None:
        try:
            req = self._read_http_request(conn)
            if req is None:
                return
            path, headers = req
            if path == "/ws" and headers.get("upgrade", "").lower() == "websocket":
                self._handle_ws(conn, headers)
                return

            if path in ("/", "/index.html"):
                if self._html_path.exists():
                    body = self._html_path.read_bytes()
                    self._send_http_response(conn, "200 OK", "text/html; charset=utf-8", body)
                else:
                    self._send_http_response(conn, "404 Not Found", "text/plain", b"index.html not found")
            elif path == "/api/maps":
                from game.maps import MAPS
                maps_data = [
                    {
                        "id": m.id,
                        "name": m.name,
                        "description": m.description,
                        "width": m.width,
                        "height": m.height,
                        "floor_color": list(m.floor_color),
                        "grid_color": list(m.grid_color),
                        "wall_color": list(m.wall_color),
                        "wall_highlight": list(m.wall_highlight),
                        "walls": [list(w) for w in m.walls],
                    }
                    for m in MAPS
                ]
                body = json.dumps(maps_data, separators=(",", ":")).encode("utf-8")
                self._send_http_response(conn, "200 OK", "application/json", body)
            elif path in ("/manifest.json", "/sw.js", "/icon-192.png", "/icon-512.png"):
                static_map = {
                    "/manifest.json": ("manifest.json", "application/manifest+json; charset=utf-8"),
                    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
                    "/icon-192.png": ("icon-192.png", "image/png"),
                    "/icon-512.png": ("icon-512.png", "image/png"),
                }
                fname, ctype = static_map[path]
                fpath = self._html_path.parent / fname
                if fpath.exists():
                    self._send_http_response(conn, "200 OK", ctype, fpath.read_bytes())
                else:
                    self._send_http_response(conn, "404 Not Found", "text/plain", b"Not Found")
            elif path == "/favicon.ico":
                icon_path = self._html_path.parent / "icon-192.png"
                if icon_path.exists():
                    self._send_http_response(conn, "200 OK", "image/png", icon_path.read_bytes())
                else:
                    self._send_http_response(conn, "204 No Content", "image/x-icon", b"")
            else:
                self._send_http_response(conn, "404 Not Found", "text/plain", b"Not Found")
        except (OSError, ValueError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _handle_ws(self, conn: socket.socket, headers: dict[str, str]) -> None:
        key = headers.get("sec-websocket-key")
        if not key:
            return
        accept = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("ascii")
        conn.sendall(handshake)
        conn.settimeout(0.5)

        send_lock = threading.Lock()
        player_id: Optional[str] = None

        def send_fn(payload: dict[str, Any]) -> None:
            frame = _encode_ws_text(payload)
            with send_lock:
                conn.sendall(frame)

        def close_fn() -> None:
            try:
                conn.close()
            except OSError:
                pass

        try:
            while self._running:
                try:
                    opcode, raw = _read_ws_frame(conn)
                except socket.timeout:
                    continue
                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping
                    with send_lock:
                        conn.sendall(_encode_ws_control(0xA, raw[:125]))
                    continue
                if opcode != 0x1:  # Only handle text frames
                    continue
                msg = json.loads(raw.decode("utf-8"))
                if not isinstance(msg, dict):
                    continue
                player_id = self.game_server.handle_message(player_id, msg, send_fn, close_fn)
                if player_id == "__REJECTED__":
                    player_id = None
                    break
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        finally:
            if player_id is not None:
                self.game_server.disconnect_client(player_id)
