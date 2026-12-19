"""Loopback TCP integration tests for GameServer and NetClient."""

from __future__ import annotations

import time
import unittest

from net.client import NetClient
from net.server import GameServer


def _wait_until(predicate, timeout: float = 2.0, step: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return False


class TestNetworking(unittest.TestCase):
    def setUp(self) -> None:
        self.server = GameServer(host="127.0.0.1", port=0, map_id=0, duration=60, initial_bots=0)
        self.server.start()
        self.c1 = NetClient()
        self.c2 = NetClient()

    def tearDown(self) -> None:
        self.c1.disconnect()
        self.c2.disconnect()
        self.server.stop()

    def test_join_lobby_sync_and_match_start(self) -> None:
        port = self.server.actual_port
        self.assertTrue(self.c1.connect("127.0.0.1", port, "HostPlayer"))
        self.assertTrue(_wait_until(lambda: self.c1.player_id is not None))

        self.assertTrue(self.c2.connect("127.0.0.1", port, "GuestPlayer"))
        self.assertTrue(_wait_until(lambda: self.c2.player_id is not None))
        self.assertTrue(_wait_until(lambda: len((self.c1.get_lobby() or {}).get("players", [])) == 2))

        # Host switches map and adds a bot
        self.c1.send_lobby_action("select_map", map_id=2)
        self.c1.send_lobby_action("add_bot")
        self.assertTrue(
            _wait_until(
                lambda: (self.c2.get_lobby() or {}).get("map_id") == 2
                and len((self.c2.get_lobby() or {}).get("players", [])) == 3
            )
        )

        # Guest cannot switch map (host-only control)
        self.c2.send_lobby_action("select_map", map_id=1)
        time.sleep(0.15)
        self.assertEqual((self.c1.get_lobby() or {}).get("map_id"), 2)

        # Host starts match
        self.c1.send_lobby_action("start_match")
        self.assertTrue(_wait_until(lambda: (self.c2.get_latest_snapshot() or {}).get("phase") == "playing"))

        # Client sends movement input and receives updated position
        before = self.c1.get_latest_snapshot()
        assert before is not None
        p_before = next(p for p in before["players"] if p["id"] == self.c1.player_id)
        for _ in range(10):
            self.c1.send_input(1.0, 0.0, False)
            time.sleep(0.02)

        def moved() -> bool:
            snap = self.c1.get_latest_snapshot()
            if not snap:
                return False
            p_after = next((p for p in snap["players"] if p["id"] == self.c1.player_id), None)
            return p_after is not None and (p_after["x"] != p_before["x"] or p_after["y"] != p_before["y"])

        self.assertTrue(_wait_until(moved))

    def test_it_disconnect_reassigns_it_or_ends_match(self) -> None:
        port = self.server.actual_port
        self.assertTrue(self.c1.connect("127.0.0.1", port, "One"))
        self.assertTrue(self.c2.connect("127.0.0.1", port, "Two"))
        self.assertTrue(_wait_until(lambda: self.c1.player_id is not None and self.c2.player_id is not None))
        self.c1.send_lobby_action("add_bot")
        self.assertTrue(_wait_until(lambda: len((self.c1.get_lobby() or {}).get("players", [])) == 3))
        self.c1.send_lobby_action("start_match")
        self.assertTrue(_wait_until(lambda: (self.c1.get_latest_snapshot() or {}).get("phase") == "playing"))

        self.c2.disconnect()
        self.assertTrue(_wait_until(lambda: len((self.c1.get_lobby() or {}).get("players", [])) == 2))
        snap = self.c1.get_latest_snapshot()
        assert snap is not None
        self.assertTrue(any(p.get("is_it") for p in snap.get("players", [])))


if __name__ == "__main__":
    unittest.main()
