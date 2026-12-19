"""Arena map definitions and pure-Python circle-vs-AABB collision helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

from game.constants import ARENA_HEIGHT, ARENA_WIDTH, WALL_THICKNESS

Rect = Tuple[float, float, float, float]  # (x, y, width, height)


@dataclass(frozen=True)
class MapDef:
    id: int
    name: str
    description: str
    width: int
    height: int
    floor_color: Tuple[int, int, int]
    grid_color: Tuple[int, int, int]
    wall_color: Tuple[int, int, int]
    wall_highlight: Tuple[int, int, int]
    walls: Tuple[Rect, ...]
    spawn_points: Tuple[Tuple[float, float], ...]
    powerup_spawns: Tuple[Tuple[float, float], ...]


def _perimeter_walls(w: int = ARENA_WIDTH, h: int = ARENA_HEIGHT, t: int = WALL_THICKNESS) -> Tuple[Rect, ...]:
    return (
        (0, 0, w, t),          # Top
        (0, h - t, w, t),      # Bottom
        (0, 0, t, h),          # Left
        (w - t, 0, t, h),      # Right
    )


MAPS: list[MapDef] = [
    MapDef(
        id=0,
        name="Courtyard",
        description="Open plaza with balanced corner cover",
        width=ARENA_WIDTH,
        height=ARENA_HEIGHT,
        floor_color=(18, 22, 34),
        grid_color=(28, 34, 52),
        wall_color=(52, 63, 92),
        wall_highlight=(88, 106, 150),
        walls=_perimeter_walls()
        + (
            # Corner L-pillars
            (180, 150, 140, 34),
            (180, 150, 34, 120),
            (960, 150, 140, 34),
            (1066, 150, 34, 120),
            (180, 536, 140, 34),
            (180, 450, 34, 120),
            (960, 536, 140, 34),
            (1066, 450, 34, 120),
            # Mid-lane low walls
            (460, 290, 34, 140),
            (786, 290, 34, 140),
            # Center block
            (580, 330, 120, 60),
        ),
        spawn_points=(
            (100, 100),
            (1180, 100),
            (100, 620),
            (1180, 620),
            (640, 110),
            (640, 610),
            (340, 360),
            (940, 360),
        ),
        powerup_spawns=(
            (640, 200),
            (640, 520),
            (320, 240),
            (960, 240),
            (320, 480),
            (960, 480),
            (100, 360),
            (1180, 360),
        ),
    ),
    MapDef(
        id=1,
        name="Labyrinth",
        description="Symmetrical corridors for jukes and dashes",
        width=ARENA_WIDTH,
        height=ARENA_HEIGHT,
        floor_color=(16, 24, 30),
        grid_color=(24, 38, 46),
        wall_color=(42, 74, 86),
        wall_highlight=(72, 122, 138),
        walls=_perimeter_walls()
        + (
            # Outer vertical baffles
            (220, 120, 30, 210),
            (220, 430, 30, 170),
            (1030, 120, 30, 170),
            (1030, 390, 30, 210),
            # Horizontal lane dividers
            (360, 160, 200, 30),
            (720, 160, 200, 30),
            (360, 530, 200, 30),
            (720, 530, 200, 30),
            # Inner brackets
            (410, 280, 150, 30),
            (720, 280, 150, 30),
            (410, 410, 150, 30),
            (720, 410, 150, 30),
            # Center divider stubs
            (625, 220, 30, 90),
            (625, 410, 30, 90),
        ),
        spawn_points=(
            (120, 120),
            (1160, 120),
            (120, 600),
            (1160, 600),
            (640, 95),
            (640, 625),
            (330, 360),
            (950, 360),
        ),
        powerup_spawns=(
            (640, 360),
            (120, 360),
            (1160, 360),
            (460, 235),
            (820, 235),
            (460, 485),
            (820, 485),
        ),
    ),
    MapDef(
        id=2,
        name="Pillars",
        description="Fast-paced arena with a grid of pillars",
        width=ARENA_WIDTH,
        height=ARENA_HEIGHT,
        floor_color=(24, 19, 32),
        grid_color=(36, 28, 48),
        wall_color=(72, 54, 98),
        wall_highlight=(118, 92, 158),
        walls=_perimeter_walls()
        + (
            # Top row pillars
            (220, 155, 76, 76),
            (465, 155, 76, 76),
            (739, 155, 76, 76),
            (984, 155, 76, 76),
            # Center row pillars
            (342, 322, 82, 82),
            (599, 322, 82, 82),
            (856, 322, 82, 82),
            # Bottom row pillars
            (220, 489, 76, 76),
            (465, 489, 76, 76),
            (739, 489, 76, 76),
            (984, 489, 76, 76),
        ),
        spawn_points=(
            (110, 110),
            (1170, 110),
            (110, 610),
            (1170, 610),
            (640, 95),
            (640, 625),
            (110, 360),
            (1170, 360),
        ),
        powerup_spawns=(
            (380, 193),
            (640, 193),
            (900, 193),
            (380, 527),
            (640, 527),
            (900, 527),
            (250, 360),
            (1030, 360),
        ),
    ),
    MapDef(
        id=3,
        name="Fortress",
        description="Central stronghold with four doorways & flanks",
        width=ARENA_WIDTH,
        height=ARENA_HEIGHT,
        floor_color=(26, 21, 20),
        grid_color=(40, 32, 30),
        wall_color=(94, 68, 56),
        wall_highlight=(144, 108, 90),
        walls=_perimeter_walls()
        + (
            # Central fortress with 4 wide doorways
            (440, 210, 130, 30),
            (710, 210, 130, 30),
            (440, 480, 130, 30),
            (710, 480, 130, 30),
            (440, 210, 30, 90),
            (440, 420, 30, 90),
            (810, 210, 30, 90),
            (810, 420, 30, 90),
            # Outer flank bastions
            (160, 200, 60, 100),
            (160, 420, 60, 100),
            (1060, 200, 60, 100),
            (1060, 420, 60, 100),
            # Inner center diamond pillar
            (605, 325, 70, 70),
        ),
        spawn_points=(
            (90, 100),
            (1190, 100),
            (90, 620),
            (1190, 620),
            (330, 120),
            (950, 120),
            (330, 600),
            (950, 600),
        ),
        powerup_spawns=(
            (640, 120),
            (640, 600),
            (320, 360),
            (960, 360),
            (535, 295),
            (745, 425),
            (535, 425),
            (745, 295),
        ),
    ),
]


def get_map(map_id: int) -> MapDef:
    """Return a map definition by id, falling back to Courtyard."""
    if 0 <= map_id < len(MAPS):
        return MAPS[map_id]
    return MAPS[0]


def resolve_circle_rect(cx: float, cy: float, radius: float, rect: Rect) -> Tuple[float, float, bool]:
    """Push a circle out of an axis-aligned rectangle. Returns (x, y, collided)."""
    rx, ry, rw, rh = rect
    closest_x = max(rx, min(cx, rx + rw))
    closest_y = max(ry, min(cy, ry + rh))
    dx = cx - closest_x
    dy = cy - closest_y
    dist_sq = dx * dx + dy * dy

    if dist_sq >= radius * radius:
        return cx, cy, False

    if dist_sq > 1e-8:
        dist = math.sqrt(dist_sq)
        overlap = radius - dist
        return cx + (dx / dist) * overlap, cy + (dy / dist) * overlap, True

    # Circle center is strictly inside the rect: push out along nearest edge
    left = cx - rx
    right = (rx + rw) - cx
    top = cy - ry
    bottom = (ry + rh) - cy
    min_pen = min(left, right, top, bottom)
    if min_pen == left:
        return rx - radius, cy, True
    if min_pen == right:
        return rx + rw + radius, cy, True
    if min_pen == top:
        return cx, ry - radius, True
    return cx, ry + rh + radius, True


def resolve_arena_bounds(cx: float, cy: float, radius: float, map_def: MapDef) -> Tuple[float, float]:
    """Clamp circle inside arena and resolve collisions against all map walls."""
    x, y = cx, cy
    for _ in range(2):
        for wall in map_def.walls:
            x, y, _ = resolve_circle_rect(x, y, radius, wall)
        x = max(WALL_THICKNESS + radius, min(x, map_def.width - WALL_THICKNESS - radius))
        y = max(WALL_THICKNESS + radius, min(y, map_def.height - WALL_THICKNESS - radius))
    return x, y


def clamp_outer_bounds(cx: float, cy: float, radius: float, map_def: MapDef) -> Tuple[float, float]:
    """Clamp circle inside outer perimeter walls only (used by Phase Walk power-up)."""
    x = max(WALL_THICKNESS + radius, min(cx, map_def.width - WALL_THICKNESS - radius))
    y = max(WALL_THICKNESS + radius, min(cy, map_def.height - WALL_THICKNESS - radius))
    return x, y


def segment_intersects_rect(
    x1: float, y1: float, x2: float, y2: float, rect: Rect
) -> bool:
    """Liang-Barsky line-segment vs AABB intersection check for AI line-of-sight."""
    rx, ry, rw, rh = rect
    dx = x2 - x1
    dy = y2 - y1
    p = (-dx, dx, -dy, dy)
    q = (x1 - rx, rx + rw - x1, y1 - ry, ry + rh - y1)
    u1, u2 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if pi == 0:
            if qi < 0:
                return False
        else:
            t = qi / pi
            if pi < 0:
                if t > u2:
                    return False
                if t > u1:
                    u1 = t
            else:
                if t < u1:
                    return False
                if t < u2:
                    u2 = t
    return u1 <= u2


def has_line_of_sight(x1: float, y1: float, x2: float, y2: float, map_def: MapDef) -> bool:
    """Return True if no obstacle wall blocks the straight line between two points."""
    for wall in map_def.walls[4:]:  # Skip perimeter walls
        if segment_intersects_rect(x1, y1, x2, y2, wall):
            return False
    return True
