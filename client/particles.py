"""Client-side particle bursts, expanding shockwave rings, and floating text."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    color: tuple[int, int, int]
    life: float
    max_life: float


@dataclass
class RingWave:
    x: float
    y: float
    radius: float
    max_radius: float
    color: tuple[int, int, int]
    life: float
    max_life: float
    width: int = 3


@dataclass
class FloatingText:
    x: float
    y: float
    text: str
    color: tuple[int, int, int]
    life: float
    max_life: float


class ParticleSystem:
    def __init__(self) -> None:
        self.particles: list[Particle] = []
        self.rings: list[RingWave] = []
        self.texts: list[FloatingText] = []

    def clear(self) -> None:
        self.particles.clear()
        self.rings.clear()
        self.texts.clear()

    def burst(
        self,
        x: float,
        y: float,
        color: tuple[int, int, int],
        count: int = 16,
        speed_min: float = 60.0,
        speed_max: float = 210.0,
        life: float = 0.45,
        radius: float = 4.0,
    ) -> None:
        for _ in range(count):
            ang = random.uniform(0.0, math.tau)
            spd = random.uniform(speed_min, speed_max)
            self.particles.append(
                Particle(
                    x=x,
                    y=y,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    radius=random.uniform(radius * 0.55, radius * 1.25),
                    color=color,
                    life=life * random.uniform(0.65, 1.15),
                    max_life=life,
                )
            )

    def trail(self, x: float, y: float, color: tuple[int, int, int], radius: float = 7.0) -> None:
        self.particles.append(
            Particle(
                x=x + random.uniform(-4.0, 4.0),
                y=y + random.uniform(-4.0, 4.0),
                vx=random.uniform(-18.0, 18.0),
                vy=random.uniform(-18.0, 18.0),
                radius=radius,
                color=color,
                life=0.22,
                max_life=0.22,
            )
        )

    def ring(
        self,
        x: float,
        y: float,
        max_radius: float,
        color: tuple[int, int, int],
        life: float = 0.38,
        width: int = 4,
    ) -> None:
        self.rings.append(
            RingWave(
                x=x,
                y=y,
                radius=12.0,
                max_radius=max_radius,
                color=color,
                life=life,
                max_life=life,
                width=width,
            )
        )

    def text(self, x: float, y: float, msg: str, color: tuple[int, int, int], life: float = 0.9) -> None:
        self.texts.append(FloatingText(x=x, y=y, text=msg, color=color, life=life, max_life=life))

    def update(self, dt: float) -> None:
        alive_p: list[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0.0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vx *= max(0.0, 1.0 - 4.2 * dt)
                p.vy *= max(0.0, 1.0 - 4.2 * dt)
                alive_p.append(p)
        self.particles = alive_p

        alive_r: list[RingWave] = []
        for r in self.rings:
            r.life -= dt
            if r.life > 0.0:
                progress = 1.0 - (r.life / r.max_life)
                r.radius = 10.0 + (r.max_radius - 10.0) * (1.0 - (1.0 - progress) ** 2)
                alive_r.append(r)
        self.rings = alive_r

        alive_t: list[FloatingText] = []
        for t in self.texts:
            t.life -= dt
            if t.life > 0.0:
                t.y -= 42.0 * dt
                alive_t.append(t)
        self.texts = alive_t

    def draw(self, surface: pygame.Surface, font: pygame.font.Font, ox: int = 0, oy: int = 0) -> None:
        for r in self.rings:
            alpha = int(220 * max(0.0, r.life / r.max_life))
            size = int(r.radius * 2 + r.width * 2 + 4)
            tmp = pygame.Surface((size, size), pygame.SRCALPHA)
            pygame.draw.circle(
                tmp,
                (*r.color, alpha),
                (size // 2, size // 2),
                int(r.radius),
                width=max(1, int(r.width * (r.life / r.max_life) + 1)),
            )
            surface.blit(tmp, (int(r.x + ox - size // 2), int(r.y + oy - size // 2)))

        for p in self.particles:
            ratio = max(0.0, p.life / p.max_life)
            rad = max(1, int(p.radius * ratio))
            pygame.draw.circle(surface, p.color, (int(p.x + ox), int(p.y + oy)), rad)

        for t in self.texts:
            alpha = int(255 * max(0.0, min(1.0, (t.life / t.max_life) * 1.4)))
            surf = font.render(t.text, True, t.color)
            surf.set_alpha(alpha)
            rect = surf.get_rect(center=(int(t.x + ox), int(t.y + oy)))
            shadow = font.render(t.text, True, (10, 12, 20))
            shadow.set_alpha(alpha)
            surface.blit(shadow, rect.move(1, 2))
            surface.blit(surf, rect)
