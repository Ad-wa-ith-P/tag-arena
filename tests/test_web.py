"""Integration tests for the HTTP + RFC 6455 WebSocket mobile/web bridge."""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import time
import unittest
import urllib.request

from net.client import NetClient
from net.server import GameServer


def _send_masked_ws_text(sock: socket.socket, payload: dict) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    mask = os.urandom(4)
    length = len(body)
    if length <= 125:
        header = bytes([0x81, 0x80 | length])
    else:
        header = struct.pack("!BBH", 0x81, 0x80 | 126, length)
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(body))
    sock.sendall(header + mask + masked)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("closed")
        buf.extend(chunk)
    return bytes(buf)


def _recv_ws_json(sock: socket.socket) -> dict:
    b0, b1 = _recv_exact(sock, 2)
    assert (b0 & 0x0F) == 0x1, f"expected text frame, got opcode {b0 & 0x0F}"
    length = b1 & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _recv_exact(sock, 8))
    data = _recv_exact(sock, length)
    return json.loads(data.decode("utf-8"))


class TestWebBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.server = GameServer(host="127.0.0.1", port=0, map_id=0, duration=60, initial_bots=0, web_port=0)
        self.server.start()
        self.tcp = NetClient()

    def tearDown(self) -> None:
        self.tcp.disconnect()
        self.server.stop()

    def test_http_serves_mobile_client_and_maps(self) -> None:
        web_port = self.server.actual_web_port
        assert web_port is not None
        with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/", timeout=3) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("TAG ARENA", html)
            self.assertIn("touch-zone-left", html)
            self.assertIn("dash-btn", html)

        with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/maps", timeout=3) as resp:
            maps_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(maps_data), 4)

    def test_websocket_and_tcp_share_same_lobby(self) -> None:
        web_port = self.server.actual_web_port
        assert web_port is not None
        self.assertTrue(self.tcp.connect("127.0.0.1", self.server.actual_port, "Desktop"))
        deadline = time.monotonic() + 2.0
        while self.tcp.player_id is None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNotNone(self.tcp.player_id)

        ws = socket.create_connection(("127.0.0.1", web_port), timeout=3.0)
        try:
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                "GET /ws HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{web_port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
            ws.sendall(req)
            resp = bytearray()
            while b"\r\n\r\n" not in resp:
                resp.extend(ws.recv(4096))
            self.assertIn(b"101 Switching Protocols", bytes(resp))
            import hashlib
            expected_accept = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            ).decode("ascii")
            self.assertIn(f"Sec-WebSocket-Accept: {expected_accept}".encode("ascii"), bytes(resp))

            _send_masked_ws_text(ws, {"type": "join", "name": "Phone"})
            welcome = _recv_ws_json(ws)
            self.assertEqual(welcome["type"], "welcome")
            lobby = _recv_ws_json(ws)
            self.assertEqual(lobby["type"], "lobby")
            names = {p["name"] for p in lobby["players"]}
            self.assertEqual(names, {"Desktop", "Phone"})

            # Verify desktop TCP client also sees Phone
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                tcp_lobby = self.tcp.get_lobby() or {}
                if {p["name"] for p in tcp_lobby.get("players", [])} == {"Desktop", "Phone"}:
                    break
                time.sleep(0.02)
            self.assertEqual(
                {p["name"] for p in (self.tcp.get_lobby() or {}).get("players", [])},
                {"Desktop", "Phone"},
            )
        finally:
            ws.close()

    def test_host_room_join_by_code_and_solo_mode(self) -> None:
        web_port = self.server.actual_web_port
        assert web_port is not None

        def open_ws() -> socket.socket:
            s = socket.create_connection(("127.0.0.1", web_port), timeout=3.0)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            s.sendall(
                (
                    "GET /ws HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{web_port}\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {key}\r\n"
                    "Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode("ascii")
            )
            buf = bytearray()
            while b"\r\n\r\n" not in buf:
                buf.extend(s.recv(4096))
            return s

        ws_host = open_ws()
        ws_guest = open_ws()
        ws_solo = open_ws()
        try:
            # 1. Host creates a private room
            _send_masked_ws_text(ws_host, {"type": "join", "name": "Host", "mode": "host"})
            welcome_h = _recv_ws_json(ws_host)
            self.assertTrue(welcome_h["is_host"])
            room_code = welcome_h["room"]
            self.assertNotEqual(room_code, "MAIN")
            _recv_ws_json(ws_host)  # lobby

            # 2. Guest joins that exact room code
            _send_masked_ws_text(ws_guest, {"type": "join", "name": "Guest", "mode": "join", "room": room_code})
            welcome_g = _recv_ws_json(ws_guest)
            self.assertFalse(welcome_g["is_host"])
            self.assertEqual(welcome_g["room"], room_code)
            lobby_g = _recv_ws_json(ws_guest)
            self.assertEqual({p["name"] for p in lobby_g["players"]}, {"Host", "Guest"})

            # 3. Solo creates an isolated room with 3 bots and host privileges
            _send_masked_ws_text(ws_solo, {"type": "join", "name": "Solo", "mode": "solo"})
            welcome_s = _recv_ws_json(ws_solo)
            self.assertTrue(welcome_s["is_host"])
            self.assertNotEqual(welcome_s["room"], room_code)
            lobby_s = _recv_ws_json(ws_solo)
            self.assertEqual(len(lobby_s["players"]), 4)
        finally:
            ws_host.close()
            ws_guest.close()
            ws_solo.close()


if __name__ == "__main__":
    unittest.main()
