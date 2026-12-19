"""Styled 2D arena, character avatar, vector power-up, map preview, and HUD renderer."""

from __future__ import annotations

import math
from typing import Any, Optional

import pygame

from client.particles import ParticleSystem
from client.ui import TEXT_MUTED, TEXT_PRIMARY, draw_panel
from game.constants import (
    DASH_COOLDOWN,
    FREEZE_COLOR,
    FREEZE_DURATION,
    IMMUNE_COLOR,
    INVIS_COLOR,
    INVIS_DURATION,
    IT_COLOR,
    PHASE_COLOR,
    PHASE_DURATION,
    PLAYER_RADIUS,
    POWERUP_COLORS,
    POWERUP_LABELS,
    POWERUP_RADIUS,
    POWERUP_TYPES,
    SHIELD_COLOR,
    SPEED_BOOST_DURATION,
    SPEED_COLOR,
    SWAP_COLOR,
)
from game.maps import MapDef


def _draw_powerup_icon(surface: pygame.Surface, kind: str, cx: int, cy: int, size: float, color: tuple[int, int, int]) -> None:
    """Draw a crisp vector icon for any of the 6 power-up types."""
    s = size
    if kind == "speed":
        pts = [
            (cx + s * 0.18, cy - s * 0.92),
            (cx - s * 0.60, cy + s * 0.10),
            (cx - s * 0.08, cy + s * 0.10),
            (cx - s * 0.25, cy + s * 0.92),
            (cx + s * 0.62, cy - s * 0.12),
            (cx + s * 0.10, cy - s * 0.12),
        ]
        pygame.draw.polygon(surface, color, pts)
    elif kind == "shield":
        pts = [
            (cx, cy - s * 0.85),
            (cx + s * 0.72, cy - s * 0.45),
            (cx + s * 0.62, cy + s * 0.25),
            (cx, cy + s * 0.88),
            (cx - s * 0.62, cy + s * 0.25),
            (cx - s * 0.72, cy - s * 0.45),
        ]
        pygame.draw.polygon(surface, color, pts, width=2)
        pygame.draw.line(surface, color, (cx, cy - s * 0.62), (cx, cy + s * 0.60), 2)
    elif kind == "freeze":
        for deg in (0, 60, 120):
            rad = math.radians(deg)
            dx = math.cos(rad) * s * 0.85
            dy = math.sin(rad) * s * 0.85
            pygame.draw.line(surface, color, (cx - dx, cy - dy), (cx + dx, cy + dy), 2)
        pygame.draw.circle(surface, color, (cx, cy), max(2, int(s * 0.28)))
    elif kind == "invisible":
        # Stylized ghost silhouette
        pts = [
            (cx - s * 0.62, cy + s * 0.75),
            (cx - s * 0.62, cy - s * 0.15),
            (cx - s * 0.42, cy - s * 0.68),
            (cx, cy - s * 0.86),
            (cx + s * 0.42, cy - s * 0.68),
            (cx + s * 0.62, cy - s * 0.15),
            (cx + s * 0.62, cy + s * 0.75),
            (cx + s * 0.28, cy + s * 0.45),
            (cx, cy + s * 0.78),
            (cx - s * 0.28, cy + s * 0.45),
        ]
        pygame.draw.polygon(surface, color, pts, width=2)
        pygame.draw.circle(surface, color, (int(cx - s * 0.22), int(cy - s * 0.16)), max(1, int(s * 0.16)))
        pygame.draw.circle(surface, color, (int(cx + s * 0.22), int(cy - s * 0.16)), max(1, int(s * 0.16)))
    elif kind == "phase":
        # Vertical wall bar with a pass-through chevron arrow
        pygame.draw.line(surface, color, (cx, cy - s * 0.82), (cx, cy + s * 0.82), 2)
        pygame.draw.line(surface, color, (cx - s * 0.76, cy), (cx + s * 0.72, cy), 2)
        pygame.draw.polygon(
            surface,
            color,
            [(cx + s * 0.82, cy), (cx + s * 0.30, cy - s * 0.36), (cx + s * 0.30, cy + s * 0.36)],
        )
    elif kind == "swap":
        # Opposing double horizontal arrows
        y_top = int(cy - s * 0.34)
        y_bot = int(cy + s * 0.34)
        pygame.draw.line(surface, color, (cx - s * 0.70, y_top), (cx + s * 0.56, y_top), 2)
        pygame.draw.polygon(
            surface,
            color,
            [(cx + s * 0.78, y_top), (cx + s * 0.34, y_top - s * 0.30), (cx + s * 0.34, y_top + s * 0.30)],
        )
        pygame.draw.line(surface, color, (cx + s * 0.70, y_bot), (cx - s * 0.56, y_bot), 2)
        pygame.draw.polygon(
            surface,
            color,
            [(cx - s * 0.78, y_bot), (cx - s * 0.34, y_bot - s * 0.30), (cx - s * 0.34, y_bot + s * 0.30)],
        )


def _darken(color: tuple[int, int, int], factor: float = 0.62) -> tuple[int, int, int]:
    return (max(0, int(color[0] * factor)), max(0, int(color[1] * factor)), max(0, int(color[2] * factor)))


def _lighten(color: tuple[int, int, int], amount: int = 55) -> tuple[int, int, int]:
    return (min(255, color[0] + amount), min(255, color[1] + amount), min(255, color[2] + amount))


class GameRenderer:
    def __init__(self) -> None:
        self.font_xxs = pygame.font.SysFont("dejavusans", 11, bold=True)
        self.font_xs = pygame.font.SysFont("dejavusans", 13)
        self.font_sm = pygame.font.SysFont("dejavusans", 16)
        self.font_md = pygame.font.SysFont("dejavusans", 20, bold=True)
        self.font_lg = pygame.font.SysFont("dejavusans", 30, bold=True)
        self.font_xl = pygame.font.SysFont("dejavusans", 52, bold=True)
        self._bg_cache_id: Optional[int] = None
        self._bg_cache: Optional[pygame.Surface] = None

    def _get_arena_surface(self, map_def: MapDef) -> pygame.Surface:
        if self._bg_cache_id == map_def.id and self._bg_cache is not None:
            return self._bg_cache

        surf = pygame.Surface((map_def.width, map_def.height))
        surf.fill(map_def.floor_color)

        # Subtle tiled floor grid
        grid_step = 40
        for x in range(0, map_def.width, grid_step):
            pygame.draw.line(surf, map_def.grid_color, (x, 0), (x, map_def.height), 1)
        for y in range(0, map_def.height, grid_step):
            pygame.draw.line(surf, map_def.grid_color, (0, y), (map_def.width, y), 1)

        # Wall drop shadows
        shadow = pygame.Surface((map_def.width, map_def.height), pygame.SRCALPHA)
        for rx, ry, rw, rh in map_def.walls[4:]:
            pygame.draw.rect(
                shadow,
                (0, 0, 0, 95),
                pygame.Rect(rx + 6, ry + 8, rw, rh),
                border_radius=6,
            )
        surf.blit(shadow, (0, 0))

        # Walls with subtle top bevel highlight
        for idx, (rx, ry, rw, rh) in enumerate(map_def.walls):
            rect = pygame.Rect(rx, ry, rw, rh)
            radius = 0 if idx < 4 else 6
            pygame.draw.rect(surf, map_def.wall_color, rect, border_radius=radius)
            pygame.draw.rect(surf, map_def.wall_highlight, rect, width=2, border_radius=radius)
            if idx >= 4 and rh >= 24:
                bevel = pygame.Rect(rx + 4, ry + 3, rw - 8, 5)
                pygame.draw.rect(surf, map_def.wall_highlight, bevel, border_radius=2)

        self._bg_cache_id = map_def.id
        self._bg_cache = surf
        return surf

    def draw_map_preview(self, surface: pygame.Surface, rect: pygame.Rect, map_def: MapDef) -> None:
        pygame.draw.rect(surface, map_def.floor_color, rect, border_radius=8)
        sx = rect.width / map_def.width
        sy = rect.height / map_def.height
        for rx, ry, rw, rh in map_def.walls:
            wr = pygame.Rect(
                rect.x + int(rx * sx),
                rect.y + int(ry * sy),
                max(2, int(rw * sx)),
                max(2, int(rh * sy)),
            )
            pygame.draw.rect(surface, map_def.wall_color, wr)
        for px, py in map_def.powerup_spawns:
            pygame.draw.circle(
                surface,
                (100, 220, 255),
                (rect.x + int(px * sx), rect.y + int(py * sy)),
                2,
            )
        pygame.draw.rect(surface, map_def.wall_highlight, rect, width=2, border_radius=8)

    def draw_arena(
        self,
        surface: pygame.Surface,
        map_def: MapDef,
        snapshot: dict[str, Any],
        local_id: Optional[str],
        particles: ParticleSystem,
        time_sec: float,
        shake_ox: int = 0,
        shake_oy: int = 0,
    ) -> None:
        bg = self._get_arena_surface(map_def)
        surface.fill((10, 12, 20))
        surface.blit(bg, (shake_ox, shake_oy))

        # Power-ups
        for pu in snapshot.get("powerups", []):
            self._draw_powerup(surface, pu, time_sec, shake_ox, shake_oy)

        # Players (draw runners first, then IT on top for clear readability)
        players = list(snapshot.get("players", []))
        blocked_target_id: Optional[str] = None
        if len(players) >= 3:
            local_p = next((p for p in players if p.get("id") == local_id), None)
            if local_p and local_p.get("is_it"):
                blocked_target_id = local_p.get("no_tagback_id")

        players.sort(key=lambda p: (1 if p.get("is_it") else 0))
        for p in players:
            self._draw_player(
                surface,
                p,
                p.get("id") == local_id,
                p.get("id") == blocked_target_id,
                time_sec,
                shake_ox,
                shake_oy,
            )

        # Particles & floating combat text
        particles.draw(surface, self.font_md, shake_ox, shake_oy)

    def _draw_powerup(
        self,
        surface: pygame.Surface,
        pu: dict[str, Any],
        time_sec: float,
        ox: int,
        oy: int,
    ) -> None:
        kind = pu.get("kind", "speed")
        color = POWERUP_COLORS.get(kind, SPEED_COLOR)
        x = int(pu["x"] + ox)
        base_y = int(pu["y"] + oy)
        bob = math.sin(time_sec * 4.2 + pu.get("id", 0)) * 3.5
        y = int(base_y + bob)
        r = int(POWERUP_RADIUS)

        # Ground pedestal shadow + pulsing ring
        ped = pygame.Surface((r * 4, r * 3), pygame.SRCALPHA)
        pygame.draw.ellipse(ped, (0, 0, 0, 110), (r, r + 6, r * 2, r))
        ring_p = 0.85 + 0.2 * math.sin(time_sec * 5.0 + pu.get("id", 0))
        pygame.draw.ellipse(
            ped,
            (*color, 110),
            (int(r * 2 - r * 1.1 * ring_p), int(r + 10 - r * 0.55 * ring_p),
             int(r * 2.2 * ring_p), int(r * 1.1 * ring_p)),
            width=2,
        )
        surface.blit(ped, (x - r * 2, base_y - r))

        # Soft outer aura glow
        glow_size = r * 4
        glow = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
        pulse = int(46 + 26 * math.sin(time_sec * 5.2 + pu.get("id", 0)))
        pygame.draw.circle(glow, (*color, pulse), (glow_size // 2, glow_size // 2), int(r * 1.55))
        surface.blit(glow, (x - glow_size // 2, y - glow_size // 2))

        # Orbiting spark dot
        ang = time_sec * 3.0 + pu.get("id", 0)
        sx = int(x + math.cos(ang) * (r + 5))
        sy = int(y + math.sin(ang) * (r + 5))
        pygame.draw.circle(surface, _lighten(color, 80), (sx, sy), 2)

        # Beveled rounded diamond/capsule pickup card
        card_r = r + 1
        pygame.draw.circle(surface, (14, 19, 32), (x, y), card_r)
        pygame.draw.circle(surface, color, (x, y), card_r, width=2)
        pygame.draw.circle(surface, _darken(color, 0.32), (x, y), card_r - 3)

        _draw_powerup_icon(surface, kind, x, y, 9.5, _lighten(color, 40))

        # Micro label pill underneath
        lbl_text = POWERUP_LABELS.get(kind, kind.upper())
        lbl = self.font_xxs.render(lbl_text, True, color)
        lbl_rect = lbl.get_rect(center=(x, base_y + r + 12))
        bg_rect = lbl_rect.inflate(6, 2)
        bg = pygame.Surface((bg_rect.width, bg_rect.height), pygame.SRCALPHA)
        pygame.draw.rect(bg, (10, 14, 24, 195), bg.get_rect(), border_radius=4)
        surface.blit(bg, bg_rect.topleft)
        surface.blit(lbl, lbl_rect)

    def _draw_player(
        self,
        surface: pygame.Surface,
        p: dict[str, Any],
        is_local: bool,
        is_blocked: bool,
        time_sec: float,
        ox: int,
        oy: int,
    ) -> None:
        x = int(p["x"] + ox)
        y = int(p["y"] + oy)
        r = int(PLAYER_RADIUS)
        base_color = tuple(p.get("color", (56, 189, 248)))
        is_it = bool(p.get("is_it", False))
        immune = float(p.get("immune", 0.0))
        shield = bool(p.get("shield", False))
        freeze = float(p.get("freeze", 0.0))
        speed = float(p.get("speed", 0.0))
        invis = float(p.get("invis", 0.0))
        phase = float(p.get("phase", 0.0))
        dash_cd = float(p.get("dash_cd", 0.0))
        spd_mag = float(p.get("spd", 0.0))

        fx = float(p.get("fx", 1.0))
        fy = float(p.get("fy", 0.0))
        flen = math.hypot(fx, fy)
        if flen < 1e-4:
            fx, fy = 1.0, 0.0
        else:
            fx /= flen
            fy /= flen
        px_perp, py_perp = -fy, fx

        # Translucent alpha for invisible players (self sees 120, opponents see 42)
        alpha = 255
        if invis > 0.0:
            alpha = 135 if is_local else 44

        # Ground contact shadow
        if invis <= 0.0 or is_local:
            shadow = pygame.Surface((r * 3, r * 2), pygame.SRCALPHA)
            pygame.draw.ellipse(shadow, (0, 0, 0, int(105 * (alpha / 255))), (r // 2, r // 2, r * 2, r))
            surface.blit(shadow, (x - r * 3 // 2, y + 6))

        # Pulsing crimson aura if IT
        if is_it:
            pulse = 1.0 + 0.14 * math.sin(time_sec * 9.0)
            aura_r = int((r + 13) * pulse)
            aura = pygame.Surface((aura_r * 2 + 6, aura_r * 2 + 6), pygame.SRCALPHA)
            aura_alpha = int((75 if invis <= 0.0 else 28) * (1.5 if is_local else 1.0))
            pygame.draw.circle(aura, (*IT_COLOR, min(255, aura_alpha)), (aura_r + 3, aura_r + 3), aura_r)
            pygame.draw.circle(aura, (*IT_COLOR, min(255, aura_alpha * 2)), (aura_r + 3, aura_r + 3), aura_r, width=2)
            surface.blit(aura, (x - aura_r - 3, y - aura_r - 3))

        # Speed wind ring
        if speed > 0.0:
            pygame.draw.circle(surface, SPEED_COLOR, (x, y), r + 7, width=2)

        # Phase walk emerald ring
        if phase > 0.0:
            pygame.draw.circle(surface, PHASE_COLOR, (x, y), r + 9, width=2)

        # Immunity blinking ring
        if immune > 0.0 and int(time_sec * 16.0) % 2 == 0:
            pygame.draw.circle(surface, IMMUNE_COLOR, (x, y), r + 10, width=2)

        # No-tag-back blocked ring (only shown to local IT player)
        if is_blocked:
            pygame.draw.circle(surface, (148, 163, 184), (x, y), r + 11, width=2)

        # Draw character avatar onto a small alpha surface so invisibility looks crisp
        av_size = 76
        av = pygame.Surface((av_size, av_size), pygame.SRCALPHA)
        cx, cy = av_size // 2, av_size // 2

        body_col = IT_COLOR if is_it else base_color
        if freeze > 0.0:
            body_col = tuple(min(255, int(c * 0.45 + FREEZE_COLOR[i] * 0.55)) for i, c in enumerate(body_col))
        elif phase > 0.0:
            body_col = tuple(min(255, int(c * 0.65 + PHASE_COLOR[i] * 0.35)) for i, c in enumerate(body_col))
        suit_dark = _darken(body_col, 0.58)
        suit_light = _lighten(body_col, 50)
        outline = (255, 255, 255) if is_local else (16, 20, 32)

        # Animated stride when moving
        stride = math.sin(time_sec * 15.0 + (hash(p.get("id", "")) & 7)) * min(1.0, spd_mag / 180.0) if freeze <= 0.0 else 0.0

        # 1. Trailing scarf / headband tail behind character
        wave = math.sin(time_sec * 11.0 + (hash(p.get("id", "")) & 3)) * (4.0 if spd_mag > 20 else 1.5)
        tail_col = (255, 214, 92) if is_it else suit_light
        scarf_pts = [
            (cx - fx * 6 + px_perp * 3, cy - fy * 6 + py_perp * 3),
            (cx - fx * (19 + abs(stride) * 4) + px_perp * (4 + wave), cy - fy * (19 + abs(stride) * 4) + py_perp * (4 + wave)),
            (cx - fx * (16 + abs(stride) * 3) + px_perp * (-2 + wave), cy - fy * (16 + abs(stride) * 3) + py_perp * (-2 + wave)),
            (cx - fx * 6 - px_perp * 3, cy - fy * 6 - py_perp * 3),
        ]
        pygame.draw.polygon(av, tail_col, scarf_pts)

        # 2. Animated running feet
        for side in (-1.0, 1.0):
            foot_off = stride * 6.5 * side
            fx_pos = int(cx + px_perp * 8.5 * side + fx * foot_off)
            fy_pos = int(cy + py_perp * 8.5 * side + fy * foot_off)
            pygame.draw.circle(av, (24, 30, 44), (fx_pos, fy_pos), 5)

        # 3. Rounded shoulders / torso silhouette
        for side in (-1.0, 1.0):
            sh_x = int(cx + px_perp * 11.0 * side - fx * 1.5)
            sh_y = int(cy + py_perp * 11.0 * side - fy * 1.5)
            pygame.draw.circle(av, suit_dark, (sh_x, sh_y), 8)
            pygame.draw.circle(av, outline, (sh_x, sh_y), 8, width=1)

        # 4. Swinging hands / gloves
        for side in (-1.0, 1.0):
            hand_off = -stride * 5.0 * side + 5.5
            hx = int(cx + px_perp * 14.0 * side + fx * hand_off)
            hy = int(cy + py_perp * 14.0 * side + fy * hand_off)
            pygame.draw.circle(av, suit_light, (hx, hy), 4)
            pygame.draw.circle(av, outline, (hx, hy), 4, width=1)

        # 5. Helmet / head
        pygame.draw.circle(av, body_col, (cx, cy), 13)
        pygame.draw.circle(av, outline, (cx, cy), 13, width=2)
        # Subtle top helmet highlight
        pygame.draw.circle(av, suit_light, (int(cx - fx * 2 - px_perp * 3), int(cy - fy * 2 - py_perp * 3)), 4)

        # 6. Glossy directional visor & expressive eyes
        vx1 = cx + fx * 6.5 - px_perp * 6.5
        vy1 = cy + fy * 6.5 - py_perp * 6.5
        vx2 = cx + fx * 6.5 + px_perp * 6.5
        vy2 = cy + fy * 6.5 + py_perp * 6.5
        pygame.draw.line(av, (15, 23, 42), (vx1, vy1), (vx2, vy2), 7)
        for side in (-1.0, 1.0):
            ex = int(cx + fx * 7.2 + px_perp * 3.8 * side)
            ey = int(cy + fy * 7.2 + py_perp * 3.8 * side)
            eye_col = (255, 230, 100) if is_it else (226, 248, 255)
            pygame.draw.circle(av, eye_col, (ex, ey), 2)

        # 7. IT horns / crown on top of helmet
        if is_it:
            for side in (-1.0, 1.0):
                bx = cx + px_perp * 7 * side - fx * 3
                by = cy + py_perp * 7 * side - fy * 3
                tx = cx + px_perp * 12 * side - fx * 11
                ty = cy + py_perp * 12 * side - fy * 11
                mx = cx + px_perp * 3 * side - fx * 7
                my = cy + py_perp * 3 * side - fy * 7
                pygame.draw.polygon(av, (255, 208, 72), [(bx, by), (tx, ty), (mx, my)])
                pygame.draw.polygon(av, (120, 20, 30), [(bx, by), (tx, ty), (mx, my)], width=1)

        if alpha < 255:
            av.set_alpha(alpha)
        surface.blit(av, (x - av_size // 2, y - av_size // 2))

        # Local player dash cooldown arc
        if is_local and dash_cd > 0.0:
            frac = max(0.0, min(1.0, 1.0 - (dash_cd / DASH_COOLDOWN)))
            arc_rect = pygame.Rect(x - r - 12, y - r - 12, (r + 12) * 2, (r + 12) * 2)
            pygame.draw.arc(
                surface,
                (148, 163, 184),
                arc_rect,
                math.pi / 2,
                math.pi / 2 + math.tau * frac,
                3,
            )

        # Shield hexagon dome overlay
        if shield:
            pts = [
                (x + math.cos(math.radians(a) + time_sec * 1.5) * (r + 8),
                 y + math.sin(math.radians(a) + time_sec * 1.5) * (r + 8))
                for a in range(0, 360, 60)
            ]
            dome = pygame.Surface((r * 4, r * 4), pygame.SRCALPHA)
            rel_pts = [(px - x + r * 2, py - y + r * 2) for px, py in pts]
            pygame.draw.polygon(dome, (*SHIELD_COLOR, 40), rel_pts)
            pygame.draw.polygon(dome, (*SHIELD_COLOR, 225), rel_pts, width=2)
            surface.blit(dome, (x - r * 2, y - r * 2))

        # Frozen crystal cage overlay
        if freeze > 0.0:
            pts = [
                (x + math.cos(math.radians(a)) * (r + 4), y + math.sin(math.radians(a)) * (r + 4))
                for a in range(45, 405, 90)
            ]
            pygame.draw.polygon(surface, FREEZE_COLOR, pts, width=3)

        # Name label above player (hide from opponents while fully invisible)
        if invis <= 0.0 or is_local:
            name = str(p.get("name", ""))
            if is_it:
                label_text = f"IT • {name}"
                label_color = (255, 196, 204)
            elif is_blocked:
                label_text = f"SAFE • {name}"
                label_color = (203, 213, 225)
            else:
                label_text = name
                label_color = TEXT_PRIMARY
            lbl = self.font_xs.render(label_text, True, label_color)
            lbl_rect = lbl.get_rect(center=(x, y - r - 20))
            bg_rect = lbl_rect.inflate(8, 2)
            bg_surf = pygame.Surface((bg_rect.width, bg_rect.height), pygame.SRCALPHA)
            pygame.draw.rect(bg_surf, (10, 14, 24, 185), bg_surf.get_rect(), border_radius=4)
            surface.blit(bg_surf, bg_rect.topleft)
            surface.blit(lbl, lbl_rect)

    def draw_hud(
        self,
        surface: pygame.Surface,
        snapshot: dict[str, Any],
        local_id: Optional[str],
        ping_ms: int,
        map_name: str,
    ) -> None:
        w, h = surface.get_size()
        time_left = float(snapshot.get("time_left", 0.0))
        mins = int(time_left) // 60
        secs = int(time_left) % 60
        timer_str = f"{mins}:{secs:02d}"
        timer_color = IT_COLOR if time_left <= 10.0 else TEXT_PRIMARY

        # Top-center timer & IT pill
        pill_rect = pygame.Rect(w // 2 - 125, 12, 250, 56)
        draw_panel(surface, pill_rect, (14, 19, 32, 220), (62, 78, 112), radius=12)
        t_surf = self.font_lg.render(timer_str, True, timer_color)
        surface.blit(t_surf, t_surf.get_rect(center=(w // 2, 32)))

        it_player = next((p for p in snapshot.get("players", []) if p.get("is_it")), None)
        it_text = f"IT: {it_player['name']}" if it_player else map_name
        it_surf = self.font_xs.render(it_text, True, IT_COLOR if it_player else TEXT_MUTED)
        surface.blit(it_surf, it_surf.get_rect(center=(w // 2, 56)))

        # Top-right compact scoreboard
        players = sorted(
            snapshot.get("players", []),
            key=lambda p: (float(p.get("safe", 0.0)), int(p.get("tags", 0))),
            reverse=True,
        )[:5]
        sb_h = 28 + len(players) * 20
        sb_rect = pygame.Rect(w - 220, 12, 204, sb_h)
        draw_panel(surface, sb_rect, (14, 19, 32, 200), (52, 66, 96), radius=10)
        hdr = self.font_xs.render("SAFE TIME", True, TEXT_MUTED)
        surface.blit(hdr, (sb_rect.x + 12, sb_rect.y + 7))
        for i, p in enumerate(players):
            py = sb_rect.y + 26 + i * 20
            dot_col = IT_COLOR if p.get("is_it") else tuple(p.get("color", TEXT_PRIMARY))
            pygame.draw.circle(surface, dot_col, (sb_rect.x + 16, py + 7), 5)
            pname = str(p.get("name", ""))[:10]
            if p.get("id") == local_id:
                pname = f"★ {pname}"
            n_surf = self.font_xs.render(pname, True, TEXT_PRIMARY)
            surface.blit(n_surf, (sb_rect.x + 26, py))
            s_surf = self.font_xs.render(f"{float(p.get('safe', 0.0)):.1f}s", True, TEXT_MUTED)
            surface.blit(s_surf, (sb_rect.right - s_surf.get_width() - 10, py))

        # Bottom-center Local Player Status Dock (Dash bar + Active Power-Ups)
        local_p = next((p for p in snapshot.get("players", []) if p.get("id") == local_id), None)
        if local_p is not None:
            self._draw_active_buffs_dock(surface, local_p, w, h)

        # Bottom-left controls hint + ping
        hint = f"WASD/Arrows • SPACE: Dash • ESC • {ping_ms} ms"
        h_surf = self.font_xs.render(hint, True, TEXT_MUTED)
        h_bg = h_surf.get_rect(bottomleft=(18, h - 14)).inflate(16, 8)
        draw_panel(surface, h_bg, (14, 19, 32, 185), (46, 58, 86), radius=8)
        surface.blit(h_surf, h_surf.get_rect(center=h_bg.center))

        # Bottom-right compact Power-Up Legend
        self._draw_powerup_legend(surface, w, h)

    def _draw_active_buffs_dock(
        self, surface: pygame.Surface, p: dict[str, Any], w: int, h: int
    ) -> None:
        buffs: list[tuple[str, str, float, float, tuple[int, int, int]]] = []
        if float(p.get("speed", 0.0)) > 0.0:
            v = float(p["speed"])
            buffs.append(("speed", f"SPEED {v:.1f}s", v / SPEED_BOOST_DURATION, 1.0, SPEED_COLOR))
        if bool(p.get("shield", False)):
            buffs.append(("shield", "SHIELD", 1.0, 1.0, SHIELD_COLOR))
        if float(p.get("invis", 0.0)) > 0.0:
            v = float(p["invis"])
            buffs.append(("invisible", f"GHOST {v:.1f}s", v / INVIS_DURATION, 1.0, INVIS_COLOR))
        if float(p.get("phase", 0.0)) > 0.0:
            v = float(p["phase"])
            buffs.append(("phase", f"PHASE {v:.1f}s", v / PHASE_DURATION, 1.0, PHASE_COLOR))
        if float(p.get("freeze", 0.0)) > 0.0:
            v = float(p["freeze"])
            buffs.append(("freeze", f"FROZEN {v:.1f}s", v / FREEZE_DURATION, 1.0, FREEZE_COLOR))

        dash_cd = float(p.get("dash_cd", 0.0))
        dash_frac = max(0.0, min(1.0, 1.0 - dash_cd / DASH_COOLDOWN))
        pill_w = 104
        gap = 8
        total_w = pill_w * (1 + len(buffs)) + gap * len(buffs)
        start_x = (w - total_w) // 2
        y = h - 54

        # Dash pill
        d_rect = pygame.Rect(start_x, y, pill_w, 40)
        d_border = (56, 189, 248) if dash_cd <= 0.0 else (62, 78, 112)
        draw_panel(surface, d_rect, (14, 19, 32, 215), d_border, radius=10)
        d_lbl = "DASH READY" if dash_cd <= 0.0 else f"DASH {dash_cd:.1f}s"
        d_col = (125, 211, 252) if dash_cd <= 0.0 else TEXT_MUTED
        dt_surf = self.font_xxs.render(d_lbl, True, d_col)
        surface.blit(dt_surf, dt_surf.get_rect(center=(d_rect.centerx, d_rect.y + 14)))
        bar_bg = pygame.Rect(d_rect.x + 10, d_rect.bottom - 12, d_rect.width - 20, 6)
        pygame.draw.rect(surface, (30, 40, 60), bar_bg, border_radius=3)
        bar_fg = pygame.Rect(bar_bg.x, bar_bg.y, int(bar_bg.width * dash_frac), 6)
        pygame.draw.rect(surface, d_border, bar_fg, border_radius=3)

        # Active power-up pills
        cur_x = start_x + pill_w + gap
        for kind, text, frac, _max_v, col in buffs:
            b_rect = pygame.Rect(cur_x, y, pill_w, 40)
            draw_panel(surface, b_rect, (14, 19, 32, 220), col, radius=10)
            _draw_powerup_icon(surface, kind, b_rect.x + 16, b_rect.y + 16, 7.0, col)
            bt_surf = self.font_xxs.render(text, True, col)
            surface.blit(bt_surf, (b_rect.x + 28, b_rect.y + 9))
            bg_b = pygame.Rect(b_rect.x + 10, b_rect.bottom - 12, b_rect.width - 20, 6)
            pygame.draw.rect(surface, (30, 40, 60), bg_b, border_radius=3)
            fg_b = pygame.Rect(bg_b.x, bg_b.y, max(2, int(bg_b.width * max(0.0, min(1.0, frac)))), 6)
            pygame.draw.rect(surface, col, fg_b, border_radius=3)
            cur_x += pill_w + gap

    def _draw_powerup_legend(self, surface: pygame.Surface, w: int, h: int) -> None:
        item_w = 56
        total_w = item_w * len(POWERUP_TYPES) + 12
        rect = pygame.Rect(w - total_w - 16, h - 42, total_w, 28)
        draw_panel(surface, rect, (14, 19, 32, 185), (46, 58, 86), radius=8)
        for idx, kind in enumerate(POWERUP_TYPES):
            col = POWERUP_COLORS[kind]
            ix = rect.x + 14 + idx * item_w
            _draw_powerup_icon(surface, kind, ix, rect.centery, 6.0, col)
            lbl = self.font_xxs.render(POWERUP_LABELS[kind][:5], True, TEXT_MUTED)
            surface.blit(lbl, (ix + 10, rect.centery - lbl.get_height() // 2))
