"""Threaded TCP client for Tag Arena with snapshot interpolation buffer."""

from __future__ import annotations

import collections
import socket
import threading
import time
from typing import Any, Optional

from game.protocol import RecvBuffer, send_msg


class NetClient:
    """Non-blocking TCP game client used by the Pygame UI and tests."""

    def __init__(self) -> None:
        self._sock: Optional[socket.socket] = None
        self._recv_thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()

        self.player_id: Optional[str] = None
        self.error: Optional[str] = None
        self.connected = False
        self.ping_ms: int = 0
        self._last_ping_sent: float = 0.0
        self._input_seq: int = 0

        self._lobby: Optional[dict[str, Any]] = None
        self._snapshots: collections.deque[tuple[float, dict[str, Any]]] = collections.deque(maxlen=12)
        self._events: collections.deque[dict[str, Any]] = collections.deque(maxlen=128)

    def connect(self, host: str, port: int, name: str, timeout: float = 4.0) -> bool:
        """Connect to a Tag Arena server and send the initial join message."""
        self.disconnect()
        self.error = None
        try:
            sock = socket.create_connection((host, port), timeout=timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(0.3)
        except OSError as exc:
            self.error = f"Could not connect: {exc}"
            return False

        self._sock = sock
        self._running = True
        self.connected = True
        self._recv_thread = threading.Thread(target=self._recv_loop, daemon=True, name="TagClientRecv")
        self._recv_thread.start()
        self._send({"type": "join", "name": name})
        return True

    def disconnect(self) -> None:
        self._running = False
        self.connected = False
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._recv_thread is not None:
            self._recv_thread.join(timeout=1.0)
            self._recv_thread = None
        with self._lock:
            self.player_id = None
            self._lobby = None
            self._snapshots.clear()
            self._events.clear()

    def _send(self, payload: dict[str, Any]) -> bool:
        sock = self._sock
        if sock is None or not self._running:
            return False
        try:
            with self._send_lock:
                send_msg(sock, payload)
            return True
        except OSError as exc:
            self.error = f"Connection lost: {exc}"
            self.connected = False
            self._running = False
            return False

    def send_input(self, dx: float, dy: float, dash: bool) -> None:
        self._input_seq += 1
        self._send(
            {
                "type": "input",
                "dx": round(dx, 3),
                "dy": round(dy, 3),
                "dash": bool(dash),
                "seq": self._input_seq,
            }
        )

    def send_lobby_action(self, action: str, **kwargs: Any) -> None:
        self._send({"type": "lobby_action", "action": action, **kwargs})

    def maybe_ping(self) -> None:
        now = time.monotonic()
        if self.connected and now - self._last_ping_sent >= 1.0:
            self._last_ping_sent = now
            self._send({"type": "ping", "ts": now})

    def _recv_loop(self) -> None:
        recv_buf = RecvBuffer()
        sock = self._sock
        if sock is None:
            return
        try:
            while self._running:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                for msg in recv_buf.feed(chunk):
                    self._handle_message(msg)
        except (OSError, ValueError) as exc:
            if self._running:
                self.error = f"Disconnected: {exc}"
        finally:
            self.connected = False
            self._running = False

    def _handle_message(self, msg: dict[str, Any]) -> None:
        msg_type = msg.get("type")
        if msg_type == "pong":
            ts = float(msg.get("ts", 0.0))
            if ts > 0.0:
                self.ping_ms = max(0, int((time.monotonic() - ts) * 1000))
            return
        with self._lock:
            if msg_type == "welcome":
                self.player_id = str(msg.get("player_id", ""))
            elif msg_type == "lobby":
                self._lobby = msg
            elif msg_type == "snapshot":
                self._snapshots.append((time.monotonic(), msg))
            elif msg_type == "event":
                self._events.append(msg)
            elif msg_type == "error":
                self.error = str(msg.get("message", "Server error"))

    def get_lobby(self) -> Optional[dict[str, Any]]:
        with self._lock:
            return self._lobby

    def get_latest_snapshot(self) -> Optional[dict[str, Any]]:
        with self._lock:
            if not self._snapshots:
                return None
            return self._snapshots[-1][1]

    def get_interpolated_snapshot(self, render_delay: float = 0.05) -> Optional[dict[str, Any]]:
        """Return a snapshot with smoothly interpolated player coordinates."""
        with self._lock:
            if not self._snapshots:
                return None
            if len(self._snapshots) == 1:
                return self._snapshots[-1][1]

            target_t = time.monotonic() - render_delay
            prev_pair = self._snapshots[0]
            next_pair = self._snapshots[-1]
            for i in range(len(self._snapshots) - 1):
                t0, s0 = self._snapshots[i]
                t1, s1 = self._snapshots[i + 1]
                if t0 <= target_t <= t1:
                    prev_pair = (t0, s0)
                    next_pair = (t1, s1)
                    break
            else:
                if target_t >= self._snapshots[-1][0]:
                    return self._snapshots[-1][1]

            t0, s0 = prev_pair
            t1, s1 = next_pair
            span = t1 - t0
            alpha = 0.0 if span <= 1e-6 else max(0.0, min(1.0, (target_t - t0) / span))

            p0_map = {p["id"]: p for p in s0.get("players", [])}
            interp_players: list[dict[str, Any]] = []
            for p1 in s1.get("players", []):
                p0 = p0_map.get(p1["id"])
                if p0 is not None:
                    merged = dict(p1)
                    merged["x"] = p0["x"] + (p1["x"] - p0["x"]) * alpha
                    merged["y"] = p0["y"] + (p1["y"] - p0["y"]) * alpha
                    interp_players.append(merged)
                else:
                    interp_players.append(p1)

            result = dict(s1)
            result["players"] = interp_players
            return result

    def drain_events(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._events:
                return []
            items = list(self._events)
            self._events.clear()
            return items
