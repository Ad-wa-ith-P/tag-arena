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


if __name__ == "__main__":
    unittest.main()
