"""TCP length-prefixed JSON framing helpers."""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

from game.constants import MAX_FRAME_SIZE

_HEADER = struct.Struct("!I")


def encode_msg(payload: dict[str, Any]) -> bytes:
    """Encode a JSON-serializable dict into a length-prefixed frame."""
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_SIZE:
        raise ValueError(f"Message exceeds max frame size ({len(body)} > {MAX_FRAME_SIZE})")
    return _HEADER.pack(len(body)) + body


def send_msg(sock: socket.socket, payload: dict[str, Any]) -> None:
    """Send a complete length-prefixed JSON message over a TCP socket."""
    sock.sendall(encode_msg(payload))


class RecvBuffer:
    """Incremental buffer that extracts length-prefixed JSON messages from TCP bytes."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[dict[str, Any]]:
        """Append incoming bytes and return all complete decoded messages."""
        self._buf.extend(chunk)
        messages: list[dict[str, Any]] = []
        while len(self._buf) >= _HEADER.size:
            (length,) = _HEADER.unpack_from(self._buf, 0)
            if length > MAX_FRAME_SIZE:
                raise ValueError(f"Incoming frame too large: {length} bytes")
            total = _HEADER.size + length
            if len(self._buf) < total:
                break
            raw = bytes(self._buf[_HEADER.size : total])
            del self._buf[:total]
            msg = json.loads(raw.decode("utf-8"))
            if isinstance(msg, dict):
                messages.append(msg)
        return messages
