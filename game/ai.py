"""Server-side AI controller for Tag Arena bots."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Tuple

from game.constants import PLAYER_RADIUS, WALL_THICKNESS
from game.maps import MapDef, has_line_of_sight, resolve_circle_rect

if TYPE_CHECKING:
    from game.simulation import Player, PowerUp


def _normalize(dx: float, dy: float) -> Tuple[float, float]:
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return 0.0, 0.0
    return dx / length, dy / length


def _wall_avoidance(x: float, y: float, map_def: MapDef, radius: float = 54.0) -> Tuple[float, float]:
    """Compute a soft repulsive steering vector away from nearby walls and arena edges."""
    ax, ay = 0.0, 0.0
    margin = WALL_THICKNESS + PLAYER_RADIUS + 46.0
    if x < margin:
        ax += (margin - x) / margin * 1.4
    elif x > map_def.width - margin:
        ax -= (x - (map_def.width - margin)) / margin * 1.4
    if y < margin:
        ay += (margin - y) / margin * 1.4
    elif y > map_def.height - margin:
        ay -= (y - (map_def.height - margin)) / margin * 1.4

    for wall in map_def.walls[4:]:  # Skip perimeter walls
        rx, ry, rw, rh = wall
        closest_x = max(rx, min(x, rx + rw))
        closest_y = max(ry, min(y, ry + rh))
        dx = x - closest_x
        dy = y - closest_y
        dist = math.hypot(dx, dy)
        if 1e-4 < dist < radius:
            strength = ((radius - dist) / radius) ** 1.4 * 2.2
            ax += (dx / dist) * strength
            ay += (dy / dist) * strength
        elif dist <= 1e-4:
            px, py, _ = resolve_circle_rect(x, y, radius * 0.5, wall)
            nx, ny = _normalize(px - x, py - y)
            ax += nx * 2.5
            ay += ny * 2.5

    return ax, ay


def compute_bot_input(
    bot: Player,
    players: list[Player],
    powerups: list[PowerUp],
    map_def: MapDef,
    dt: float,
) -> Tuple[float, float, bool]:
    """Compute (dx, dy, dash) for a bot player for the current simulation tick."""
    if bot.freeze_timer > 0.0:
        return 0.0, 0.0, False

    # Track movement to detect getting stuck against walls or corners
    bot.ai_stuck_timer += dt
    if bot.ai_stuck_timer >= 0.45:
        moved = math.hypot(bot.x - bot.ai_last_x, bot.y - bot.ai_last_y)
        bot.ai_last_x = bot.x
        bot.ai_last_y = bot.y
        bot.ai_stuck_timer = 0.0
        if moved < 22.0:
            angle = random.uniform(0.0, math.tau)
            bot.ai_escape_x = math.cos(angle)
            bot.ai_escape_y = math.sin(angle)
            bot.ai_escape_timer = 0.42

    if bot.ai_escape_timer > 0.0:
        bot.ai_escape_timer = max(0.0, bot.ai_escape_timer - dt)
        wx, wy = _wall_avoidance(bot.x, bot.y, map_def)
        return (*_normalize(bot.ai_escape_x + wx * 0.5, bot.ai_escape_y + wy * 0.5), False)

    goal_x, goal_y = 0.0, 0.0
    want_dash = False

    if bot.is_it:
        # Chase nearest eligible runner (skip no-tag-back player when 3+ players are active)
        strict_no_tagback = len(players) >= 3
        candidates = [
            p
            for p in players
            if p.id != bot.id
            and not p.is_it
            and not (strict_no_tagback and p.id == bot.no_tagback_id)
        ]
        if candidates:
            def score_target(p: Player) -> float:
                dist = math.hypot(p.x - bot.x, p.y - bot.y)
                penalty = 240.0 if p.immunity_timer > 0.2 else 0.0
                if p.invis_timer > 0.0:
                    penalty += 260.0
                if p.freeze_timer > 0.0:
                    penalty -= 60.0
                if not has_line_of_sight(bot.x, bot.y, p.x, p.y, map_def):
                    penalty += 80.0
                return dist + penalty

            target = min(candidates, key=score_target)
            dx = target.x - bot.x
            dy = target.y - bot.y
            dist = math.hypot(dx, dy)
            goal_x, goal_y = _normalize(dx, dy)

            # Dash when within striking range and clear line of sight
            if (
                bot.dash_cooldown <= 0.0
                and target.immunity_timer <= 0.1
                and not (strict_no_tagback and target.id == bot.no_tagback_id)
                and 55.0 < dist < 175.0
                and has_line_of_sight(bot.x, bot.y, target.x, target.y, map_def)
            ):
                want_dash = True
    else:
        it_player = next((p for p in players if p.is_it), None)
        if it_player is not None:
            dx = bot.x - it_player.x
            dy = bot.y - it_player.y
            dist_to_it = math.hypot(dx, dy)
            flee_x, flee_y = _normalize(dx, dy)

            # Gentle pull toward center if cornered near arena edges
            cx = map_def.width * 0.5 - bot.x
            cy = map_def.height * 0.5 - bot.y
            center_x, center_y = _normalize(cx, cy)
            goal_x = flee_x * 1.6 + center_x * 0.35
            goal_y = flee_y * 1.6 + center_y * 0.35

            # Opportunistically grab nearby power-ups when reasonably safe
            if powerups and dist_to_it > 210.0 and not bot.shield_active:
                nearest_pu = min(
                    powerups, key=lambda pu: math.hypot(pu.x - bot.x, pu.y - bot.y)
                )
                pu_dist = math.hypot(nearest_pu.x - bot.x, nearest_pu.y - bot.y)
                if pu_dist < 240.0:
                    px, py = _normalize(nearest_pu.x - bot.x, nearest_pu.y - bot.y)
                    goal_x = goal_x * 0.5 + px * 1.4
                    goal_y = goal_y * 0.5 + py * 1.4

            # Dash away when IT closes in
            if (
                bot.dash_cooldown <= 0.0
                and dist_to_it < 150.0
                and has_line_of_sight(bot.x, bot.y, it_player.x, it_player.y, map_def)
            ):
                want_dash = True
        else:
            # No IT player yet: drift gently
            goal_x, goal_y = 0.0, 0.0

    # Mildly pull away from other runners when fleeing so bots spread out
    if not bot.is_it:
        for other in players:
            if other.id == bot.id or other.is_it:
                continue
            dx = bot.x - other.x
            dy = bot.y - other.y
            dist = math.hypot(dx, dy)
            if 1e-4 < dist < 90.0:
                strength = (90.0 - dist) / 90.0 * 0.45
                goal_x += (dx / dist) * strength
                goal_y += (dy / dist) * strength

    wx, wy = _wall_avoidance(bot.x, bot.y, map_def)
    dir_x, dir_y = _normalize(goal_x + wx, goal_y + wy)
    return dir_x, dir_y, want_dash
