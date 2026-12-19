"""Authoritative multi-room TCP + WebSocket game server for Tag Arena."""

from __future__ import annotations

import random
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from game.constants import DEFAULT_DURATION, DEFAULT_HOST, DEFAULT_PORT, SNAPSHOT_RATE, TICK_RATE
from game.protocol import RecvBuffer, send_msg
from game.simulation import GameSimulation
from net.web_bridge import WebBridge

SendFn = Callable[[dict[str, Any]], None]
CloseFn = Callable[[], None]

DEFAULT_ROOM = "MAIN"


def get_local_ip() -> str:
    """Best-effort detection of the machine's LAN IPv4 address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        return "127.0.0.1"


@dataclass
class _Room:
    code: str
    sim: GameSimulation
    clients: dict[str, tuple[SendFn, CloseFn]] = field(default_factory=dict)

    def lobby_payload(self) -> dict[str, Any]:
        payload = self.sim.lobby_state()
        payload["room"] = self.code
        return payload


class GameServer:
    """Threaded TCP + WebSocket multi-room server wrapping GameSimulation."""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        map_id: int = 0,
        duration: int = DEFAULT_DURATION,
        initial_bots: int = 0,
        web_port: Optional[int] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.web_port = web_port
        self._default_map_id = map_id
        self._default_duration = duration

        default_sim = GameSimulation(map_id=map_id, duration=duration)
        for _ in range(initial_bots):
            default_sim.add_bot()
        self.sim = default_sim  # Backwards-compatible alias for the default room

        self._lock = threading.Lock()
        self._rooms: dict[str, _Room] = {DEFAULT_ROOM: _Room(code=DEFAULT_ROOM, sim=default_sim)}
        self._player_room: dict[str, str] = {}
        self._listen_sock: Optional[socket.socket] = None
        self._web_bridge: Optional[WebBridge] = None
        self._running = False
        self._accept_thread: Optional[threading.Thread] = None
        self._tick_thread: Optional[threading.Thread] = None
        self.actual_port: int = port
        self.actual_web_port: Optional[int] = None

    @property
    def is_running(self) -> bool:
        return self._running

    def _generate_room_code_unlocked(self) -> str:
        for _ in range(100):
            code = f"{random.randint(1000, 9999)}"
            if code not in self._rooms:
                return code
        return uuid.uuid4().hex[:5].upper()

    def _create_room_unlocked(self, bots: int = 0) -> _Room:
        code = self._generate_room_code_unlocked()
        sim = GameSimulation(map_id=self._default_map_id, duration=self._default_duration)
        for _ in range(bots):
            sim.add_bot()
        room = _Room(code=code, sim=sim)
        self._rooms[code] = room
        return room

    def _cleanup_empty_room_unlocked(self, room: _Room) -> None:
        if room.code != DEFAULT_ROOM and not room.clients:
            self._rooms.pop(room.code, None)

    def start(self) -> None:
        """Bind socket(s) and start accept, web bridge, and 60 Hz simulation threads."""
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

        if self.web_port is not None:
            bridge = WebBridge(self, host=self.host, port=self.web_port)
            bridge.start()
            self._web_bridge = bridge
            self.actual_web_port = bridge.actual_port

        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True, name="TagServerAccept")
        self._tick_thread = threading.Thread(target=self._tick_loop, daemon=True, name="TagServerTick")
        self._accept_thread.start()
        self._tick_thread.start()

    def stop(self) -> None:
        """Shut down the server, web bridge, and all client connections cleanly."""
        self._running = False
        if self._web_bridge is not None:
            self._web_bridge.stop()
            self._web_bridge = None
        if self._listen_sock is not None:
            try:
                self._listen_sock.close()
            except OSError:
                pass
            self._listen_sock = None
        with self._lock:
            closers: list[CloseFn] = []
            for room in self._rooms.values():
                closers.extend(close_fn for _send, close_fn in room.clients.values())
                room.clients.clear()
            self._player_room.clear()
        for close_fn in closers:
            try:
                close_fn()
            except OSError:
                pass
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=1.0)
        if self._tick_thread is not None:
            self._tick_thread.join(timeout=1.0)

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
            conn.settimeout(0.5)
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            t.start()

    def _broadcast_room_unlocked(self, room: _Room, payload: dict[str, Any]) -> None:
        dead: list[str] = []
        for pid, (send_fn, _close_fn) in room.clients.items():
            try:
                send_fn(payload)
            except OSError:
                dead.append(pid)
        for pid in dead:
            entry = room.clients.pop(pid, None)
            self._player_room.pop(pid, None)
            if entry is not None:
                try:
                    entry[1]()
                except OSError:
                    pass
            room.sim.remove_player(pid)
        self._cleanup_empty_room_unlocked(room)

    def handle_message(
        self,
        player_id: Optional[str],
        msg: dict[str, Any],
        send_fn: SendFn,
        close_fn: CloseFn,
    ) -> Optional[str]:
        """Process one decoded message from either a TCP or WebSocket client."""
        msg_type = msg.get("type")
        if msg_type == "ping":
            send_fn({"type": "pong", "ts": msg.get("ts", 0.0)})
            return player_id

        if player_id is None:
            if msg_type == "join":
                name = str(msg.get("name", "Player"))
                mode = str(msg.get("mode", "")).strip().lower()
                req_room = str(msg.get("room", "")).strip().upper()
                pid = uuid.uuid4().hex[:8]
                with self._lock:
                    if mode == "solo":
                        room = self._create_room_unlocked(bots=3)
                    elif mode == "host":
                        room = self._create_room_unlocked(bots=0)
                    elif req_room:
                        room = self._rooms.get(req_room)
                        if room is None:
                            send_fn({"type": "error", "message": f"Room '{req_room}' not found."})
                            return "__REJECTED__"
                    else:
                        room = self._rooms[DEFAULT_ROOM]

                    player = room.sim.add_player(pid, name)
                    if player is None:
                        send_fn({"type": "error", "message": f"Room '{room.code}' is full (max 8 players)."})
                        return "__REJECTED__"
                    room.clients[pid] = (send_fn, close_fn)
                    self._player_room[pid] = room.code
                    send_fn(
                        {
                            "type": "welcome",
                            "player_id": pid,
                            "is_host": player.is_host,
                            "port": self.actual_port,
                            "room": room.code,
                        }
                    )
                    self._broadcast_room_unlocked(room, room.lobby_payload())
                    if room.sim.phase != "lobby":
                        send_fn(room.sim.snapshot_state(time.monotonic()))
                return pid
            return None

        with self._lock:
            room_code = self._player_room.get(player_id)
            room = self._rooms.get(room_code) if room_code else None
            if room is None:
                return player_id
            if msg_type == "input":
                dx = float(msg.get("dx", 0.0))
                dy = float(msg.get("dy", 0.0))
                dash = bool(msg.get("dash", False))
                seq = int(msg.get("seq", 0))
                room.sim.set_input(player_id, dx, dy, dash, seq)
            elif msg_type == "lobby_action":
                self._handle_lobby_action_unlocked(room, player_id, msg)
        return player_id

    def disconnect_client(self, player_id: str) -> None:
        """Remove a disconnected client and notify remaining players in their room."""
        with self._lock:
            room_code = self._player_room.pop(player_id, None)
            room = self._rooms.get(room_code) if room_code else None
            if room is None:
                return
            room.clients.pop(player_id, None)
            room.sim.remove_player(player_id)
            events = room.sim.drain_events()
            for ev in events:
                self._broadcast_room_unlocked(room, {"type": "event", **ev})
            if room.clients:
                self._broadcast_room_unlocked(room, room.lobby_payload())
            self._cleanup_empty_room_unlocked(room)

    def _handle_client(self, conn: socket.socket) -> None:
        player_id: Optional[str] = None
        recv_buf = RecvBuffer()
        send_lock = threading.Lock()

        def send_fn(payload: dict[str, Any]) -> None:
            with send_lock:
                send_msg(conn, payload)

        def close_fn() -> None:
            try:
                conn.close()
            except OSError:
                pass

        try:
            while self._running:
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                for msg in recv_buf.feed(chunk):
                    player_id = self.handle_message(player_id, msg, send_fn, close_fn)
                    if player_id == "__REJECTED__":
                        player_id = None
                        return
        except (OSError, ValueError):
            pass
        finally:
            close_fn()
            if player_id is not None:
                self.disconnect_client(player_id)

    def _handle_lobby_action_unlocked(self, room: _Room, player_id: str, msg: dict[str, Any]) -> None:
        player = room.sim.players.get(player_id)
        if player is None or not player.is_host:
            return
        action = msg.get("action")
        if action == "add_bot":
            room.sim.add_bot()
            self._broadcast_room_unlocked(room, room.lobby_payload())
        elif action == "remove_bot":
            room.sim.remove_bot()
            self._broadcast_room_unlocked(room, room.lobby_payload())
        elif action == "select_map":
            room.sim.select_map(int(msg.get("map_id", 0)))
            self._broadcast_room_unlocked(room, room.lobby_payload())
        elif action == "set_duration":
            room.sim.set_duration(int(msg.get("duration", DEFAULT_DURATION)))
            self._broadcast_room_unlocked(room, room.lobby_payload())
        elif action == "start_match":
            if room.sim.start_match():
                events = room.sim.drain_events()
                for ev in events:
                    self._broadcast_room_unlocked(room, {"type": "event", **ev})
                self._broadcast_room_unlocked(room, room.lobby_payload())
                self._broadcast_room_unlocked(room, room.sim.snapshot_state(time.monotonic()))
        elif action == "return_lobby":
            room.sim.return_to_lobby()
            self._broadcast_room_unlocked(room, room.lobby_payload())

    def _tick_loop(self) -> None:
        tick_dt = 1.0 / TICK_RATE
        snap_interval = 1.0 / SNAPSHOT_RATE
        last_time = time.monotonic()
        next_snap = last_time

        while self._running:
            now = time.monotonic()
            dt = now - last_time
            last_time = now
            send_snap = now >= next_snap
            if send_snap:
                next_snap = now + snap_interval

            with self._lock:
                for room in list(self._rooms.values()):
                    prev_phase = room.sim.phase
                    room.sim.step(dt)
                    events = room.sim.drain_events()
                    for ev in events:
                        self._broadcast_room_unlocked(room, {"type": "event", **ev})
                    if room.sim.phase != prev_phase:
                        self._broadcast_room_unlocked(room, room.lobby_payload())
                        self._broadcast_room_unlocked(room, room.sim.snapshot_state(now))
                    elif room.sim.phase == "playing" and send_snap:
                        self._broadcast_room_unlocked(room, room.sim.snapshot_state(now))

            elapsed = time.monotonic() - now
            sleep_time = tick_dt - elapsed
            if sleep_time > 0.0:
                time.sleep(sleep_time)
