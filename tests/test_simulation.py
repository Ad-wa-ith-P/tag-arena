"""Unit tests for Tag Arena headless simulation, maps, power-ups, and AI."""

from __future__ import annotations

import math
import unittest

from game.ai import compute_bot_input
from game.constants import (
    DASH_COOLDOWN,
    FREEZE_DURATION,
    INVIS_DURATION,
    PHASE_DURATION,
    PLAYER_RADIUS,
    SHIELD_BREAK_IMMUNITY,
    SPEED_BOOST_DURATION,
    SWAP_IMMUNITY_DURATION,
    TAG_IMMUNITY_DURATION,
    WALL_THICKNESS,
)
from game.maps import MAPS, resolve_arena_bounds, resolve_circle_rect
from game.simulation import GameSimulation, PowerUp


class TestMapsAndCollision(unittest.TestCase):
    def test_circle_rect_push_out(self) -> None:
        rect = (100.0, 100.0, 80.0, 40.0)
        x, y, collided = resolve_circle_rect(95.0, 120.0, 10.0, rect)
        self.assertTrue(collided)
        self.assertAlmostEqual(x, 90.0, places=3)
        self.assertAlmostEqual(y, 120.0, places=3)

    def test_spawns_clear_of_walls_on_all_maps(self) -> None:
        for m in MAPS:
            for sx, sy in m.spawn_points:
                rx, ry = resolve_arena_bounds(sx, sy, PLAYER_RADIUS, m)
                self.assertAlmostEqual(
                    rx, sx, delta=1.0,
                    msg=f"Map {m.name} spawn {(sx, sy)} overlaps a wall (pushed to {(rx, ry)})",
                )
                self.assertAlmostEqual(
                    ry, sy, delta=1.0,
                    msg=f"Map {m.name} spawn {(sx, sy)} overlaps a wall (pushed to {(rx, ry)})",
                )

    def test_powerup_spawns_clear_of_walls_on_all_maps(self) -> None:
        for m in MAPS:
            for px, py in m.powerup_spawns:
                rx, ry = resolve_arena_bounds(px, py, PLAYER_RADIUS, m)
                self.assertAlmostEqual(
                    rx, px, delta=2.0,
                    msg=f"Map {m.name} powerup spawn {(px, py)} overlaps a wall",
                )
                self.assertAlmostEqual(
                    ry, py, delta=2.0,
                    msg=f"Map {m.name} powerup spawn {(px, py)} overlaps a wall",
                )

    def test_arena_clamps_player_inside_bounds(self) -> None:
        m = MAPS[0]
        x, y = resolve_arena_bounds(-50.0, 9999.0, PLAYER_RADIUS, m)
        self.assertGreaterEqual(x, WALL_THICKNESS + PLAYER_RADIUS)
        self.assertLessEqual(y, m.height - WALL_THICKNESS - PLAYER_RADIUS)


class TestSimulationRules(unittest.TestCase):
    def _make_match(self) -> tuple[GameSimulation, str, str]:
        sim = GameSimulation(map_id=0, duration=60)
        p1 = sim.add_player("p1", "Alice")
        p2 = sim.add_player("p2", "Bob")
        assert p1 and p2
        self.assertTrue(sim.start_match())
        sim.drain_events()
        # Force deterministic IT & clear positions
        p1.is_it = True
        p2.is_it = False
        p1.x, p1.y = 400.0, 100.0
        p2.x, p2.y = 600.0, 100.0
        return sim, "p1", "p2"

    def test_tag_transfer_and_immunity(self) -> None:
        sim, id1, id2 = self._make_match()
        p1, p2 = sim.players[id1], sim.players[id2]
        p2.x, p2.y = p1.x + PLAYER_RADIUS * 1.5, p1.y
        sim.step(1 / 60)
        self.assertFalse(p1.is_it)
        self.assertTrue(p2.is_it)
        self.assertEqual(p1.tags_made, 1)
        self.assertGreater(p1.immunity_timer, TAG_IMMUNITY_DURATION * 0.9)

        # Immediate tag-back should be blocked by immunity
        sim.step(1 / 60)
        self.assertFalse(p1.is_it)
        self.assertTrue(p2.is_it)

        # After immunity expires, tag-back succeeds
        p1.immunity_timer = 0.0
        p1.x, p1.y = p2.x - PLAYER_RADIUS * 1.5, p2.y
        sim.step(1 / 60)
        self.assertTrue(p1.is_it)
        self.assertFalse(p2.is_it)

    def test_shield_blocks_tag(self) -> None:
        sim, id1, id2 = self._make_match()
        p1, p2 = sim.players[id1], sim.players[id2]
        p2.shield_active = True
        p2.x, p2.y = p1.x + PLAYER_RADIUS * 1.5, p1.y
        sim.step(1 / 60)
        self.assertTrue(p1.is_it)
        self.assertFalse(p2.is_it)
        self.assertFalse(p2.shield_active)
        self.assertGreater(p2.immunity_timer, SHIELD_BREAK_IMMUNITY * 0.9)
        events = [e["event"] for e in sim.drain_events()]
        self.assertIn("shield_break", events)

    def test_speed_and_freeze_powerups(self) -> None:
        sim, id1, id2 = self._make_match()
        p1, p2 = sim.players[id1], sim.players[id2]
        sim.powerups = [PowerUp(id=1, kind="speed", x=p1.x, y=p1.y)]
        sim.step(1 / 60)
        self.assertGreater(p1.speed_timer, SPEED_BOOST_DURATION * 0.9)

        p2.x, p2.y = p1.x + 120.0, p1.y
        sim.powerups = [PowerUp(id=2, kind="freeze", x=p1.x, y=p1.y)]
        sim.step(1 / 60)
        self.assertGreater(p2.freeze_timer, FREEZE_DURATION * 0.9)

    def test_invisible_phase_and_swap_powerups(self) -> None:
        sim, id1, id2 = self._make_match()
        p1, p2 = sim.players[id1], sim.players[id2]

        # Invisible
        sim.powerups = [PowerUp(id=10, kind="invisible", x=p1.x, y=p1.y)]
        sim.step(1 / 60)
        self.assertGreater(p1.invis_timer, INVIS_DURATION * 0.9)

        # Phase walk allows entering inner wall (e.g., center block of Courtyard: x=580..700, y=330..390)
        sim.powerups = [PowerUp(id=11, kind="phase", x=p1.x, y=p1.y)]
        sim.step(1 / 60)
        self.assertGreater(p1.phase_timer, PHASE_DURATION * 0.9)
        p1.x, p1.y = 640.0, 360.0
        sim.set_input(id1, 0.0, 0.0, False, seq=1)
        sim.step(1 / 60)
        self.assertAlmostEqual(p1.x, 640.0, delta=1.0)
        self.assertAlmostEqual(p1.y, 360.0, delta=1.0)

        # Teleport swap exchanges positions and grants brief immunity
        p1.phase_timer = 0.0
        p1.x, p1.y = 300.0, 100.0
        p2.x, p2.y = 900.0, 600.0
        sim.powerups = [PowerUp(id=12, kind="swap", x=p1.x, y=p1.y)]
        sim.step(1 / 60)
        self.assertAlmostEqual(p1.x, 900.0, delta=1.0)
        self.assertAlmostEqual(p1.y, 600.0, delta=1.0)
        self.assertAlmostEqual(p2.x, 300.0, delta=1.0)
        self.assertAlmostEqual(p2.y, 100.0, delta=1.0)
        self.assertGreater(p1.immunity_timer, SWAP_IMMUNITY_DURATION * 0.9)
        self.assertGreater(p2.immunity_timer, SWAP_IMMUNITY_DURATION * 0.9)
        self.assertIn("swap", [e["event"] for e in sim.drain_events()])

    def test_dash_activates_and_respects_cooldown(self) -> None:
        sim, id1, _ = self._make_match()
        p1 = sim.players[id1]
        start_x = p1.x
        sim.set_input(id1, 1.0, 0.0, True, seq=1)
        sim.step(1 / 60)
        self.assertGreater(p1.dash_timer, 0.0)
        self.assertGreater(p1.dash_cooldown, DASH_COOLDOWN * 0.9)
        self.assertGreater(p1.x - start_x, 8.0)

        # Second dash request while on cooldown is ignored
        sim.set_input(id1, 1.0, 0.0, True, seq=2)
        prev_cd = p1.dash_cooldown
        sim.step(1 / 60)
        self.assertLess(p1.dash_cooldown, prev_cd)

    def test_bot_ai_returns_valid_vectors(self) -> None:
        sim = GameSimulation(map_id=1, duration=60)
        b1 = sim.add_bot()
        b2 = sim.add_bot()
        assert b1 and b2
        sim.start_match()
        for _ in range(30):
            for bot in (b1, b2):
                dx, dy, dash = compute_bot_input(bot, [b1, b2], sim.powerups, sim.map_def, 1 / 60)
                self.assertFalse(math.isnan(dx) or math.isnan(dy))
                self.assertLessEqual(math.hypot(dx, dy), 1.01)
                self.assertIsInstance(dash, bool)
            sim.step(1 / 60)

    def test_no_tagback_enforced_with_three_players(self) -> None:
        sim = GameSimulation(map_id=0, duration=60)
        a = sim.add_player("a", "Alice")
        b = sim.add_player("b", "Bob")
        c = sim.add_player("c", "Carol")
        assert a and b and c
        self.assertTrue(sim.start_match())
        sim.drain_events()

        a.is_it, b.is_it, c.is_it = True, False, False
        a.x, a.y = 400.0, 100.0
        b.x, b.y = a.x + PLAYER_RADIUS * 1.5, 100.0
        c.x, c.y = 900.0, 600.0

        # A tags B -> B cannot tag A back
        sim.step(1 / 60)
        self.assertFalse(a.is_it)
        self.assertTrue(b.is_it)
        self.assertEqual(b.no_tagback_id, a.id)
        self.assertEqual(a.immunity_timer, 0.0)

        # Even with zero immunity and repeated contact, B still cannot tag A
        a.shield_active = True
        for _ in range(120):
            a.x, a.y = b.x - PLAYER_RADIUS * 1.4, b.y
            sim.step(1 / 60)
        self.assertTrue(b.is_it)
        self.assertFalse(a.is_it)
        self.assertTrue(a.shield_active)  # Blocked by no-tag-back, shield not wasted

        # B tags C -> C becomes IT and cannot tag B back, while A is no longer blocked
        c.x, c.y = b.x + PLAYER_RADIUS * 1.4, b.y
        sim.step(1 / 60)
        self.assertFalse(b.is_it)
        self.assertTrue(c.is_it)
        self.assertIsNone(b.no_tagback_id)
        self.assertEqual(c.no_tagback_id, b.id)

        # C CAN tag A
        a.shield_active = False
        a.x, a.y = c.x + PLAYER_RADIUS * 1.4, c.y
        sim.step(1 / 60)
        self.assertFalse(c.is_it)
        self.assertTrue(a.is_it)
        self.assertEqual(a.no_tagback_id, c.id)

    def test_bot_it_skips_no_tagback_player(self) -> None:
        sim = GameSimulation(map_id=0, duration=60)
        a = sim.add_player("a", "Alice")
        b = sim.add_bot()
        c = sim.add_player("c", "Carol")
        assert a and b and c
        self.assertTrue(sim.start_match())

        b.is_it = True
        a.is_it = False
        c.is_it = False
        b.no_tagback_id = a.id
        # Place A very close to the left, C farther to the right
        b.x, b.y = 600.0, 100.0
        a.x, a.y = 540.0, 100.0
        c.x, c.y = 850.0, 100.0

        dx, _dy, _dash = compute_bot_input(b, [a, b, c], [], sim.map_def, 1 / 60)
        self.assertGreater(dx, 0.5, f"Bot should chase C to the right (+x), not A to the left (got dx={dx})")

    def test_match_ends_and_ranks_players(self) -> None:
        sim, id1, id2 = self._make_match()
        sim.time_remaining = 0.01
        sim.step(0.05)
        self.assertEqual(sim.phase, "results")
        rankings = sim.get_rankings()
        self.assertEqual(len(rankings), 2)
        self.assertEqual(rankings[0]["id"], id2)  # Runner had more safe time
        self.assertEqual(rankings[1]["id"], id1)


if __name__ == "__main__":
    unittest.main()
