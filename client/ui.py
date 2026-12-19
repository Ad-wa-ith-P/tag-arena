"""Lightweight reusable Pygame UI widgets styled for Tag Arena."""

from __future__ import annotations

from typing import Callable, Optional

import pygame

PANEL_BG = (20, 26, 40, 232)
PANEL_BORDER = (62, 78, 112)
TEXT_PRIMARY = (238, 244, 255)
TEXT_MUTED = (148, 163, 184)
ACCENT = (56, 189, 248)
ACCENT_DARK = (14, 116, 144)
DANGER = (244, 63, 94)
SUCCESS = (52, 211, 153)


def draw_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    bg_color: tuple[int, ...] = PANEL_BG,
    border_color: tuple[int, int, int] = PANEL_BORDER,
    radius: int = 14,
) -> None:
    panel_surf = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(panel_surf, bg_color, panel_surf.get_rect(), border_radius=radius)
    pygame.draw.rect(panel_surf, border_color, panel_surf.get_rect(), width=2, border_radius=radius)
    surface.blit(panel_surf, rect.topleft)


class Button:
    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        on_click: Callable[[], None],
        color: tuple[int, int, int] = (38, 52, 80),
        hover_color: tuple[int, int, int] = (56, 78, 118),
        text_color: tuple[int, int, int] = TEXT_PRIMARY,
        border_color: Optional[tuple[int, int, int]] = None,
        enabled: bool = True,
    ) -> None:
        self.rect = rect
        self.label = label
        self.on_click = on_click
        self.color = color
        self.hover_color = hover_color
        self.text_color = text_color
        self.border_color = border_color or (86, 112, 160)
        self.enabled = enabled
        self._hovered = False

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        self._hovered = self.enabled and self.rect.collidepoint(mouse_pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self._hovered:
            self.on_click()
            return True
        return False

    def draw(self, surface: pygame.Surface, font: pygame.font.Font, mouse_pos: tuple[int, int]) -> None:
        self._hovered = self.enabled and self.rect.collidepoint(mouse_pos)
        if not self.enabled:
            bg = (28, 34, 48)
            fg = (96, 108, 128)
            border = (48, 58, 78)
        elif self._hovered:
            bg = self.hover_color
            fg = self.text_color
            border = (140, 185, 255)
        else:
            bg = self.color
            fg = self.text_color
            border = self.border_color

        pygame.draw.rect(surface, bg, self.rect, border_radius=10)
        pygame.draw.rect(surface, border, self.rect, width=2, border_radius=10)
        text_surf = font.render(self.label, True, fg)
        surface.blit(text_surf, text_surf.get_rect(center=self.rect.center))


class TextInput:
    def __init__(
        self,
        rect: pygame.Rect,
        text: str = "",
        placeholder: str = "",
        max_len: int = 24,
        allowed_chars: Optional[str] = None,
    ) -> None:
        self.rect = rect
        self.text = text
        self.placeholder = placeholder
        self.max_len = max_len
        self.allowed_chars = allowed_chars
        self.focused = False

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.focused = self.rect.collidepoint(mouse_pos)
            return self.focused
        if event.type == pygame.KEYDOWN and self.focused:
            if event.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
                return True
            if event.key in (pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_TAB):
                self.focused = False
                return True
            ch = event.unicode
            if ch and len(self.text) < self.max_len:
                if self.allowed_chars is None:
                    if ch.isprintable():
                        self.text += ch
                elif ch in self.allowed_chars:
                    self.text += ch
                return True
        return False

    def draw(self, surface: pygame.Surface, font: pygame.font.Font, time_sec: float) -> None:
        bg = (14, 19, 30)
        border = ACCENT if self.focused else (66, 84, 120)
        pygame.draw.rect(surface, bg, self.rect, border_radius=8)
        pygame.draw.rect(surface, border, self.rect, width=2, border_radius=8)

        display = self.text if self.text else self.placeholder
        color = TEXT_PRIMARY if self.text else TEXT_MUTED
        text_surf = font.render(display, True, color)
        text_rect = text_surf.get_rect(midleft=(self.rect.x + 12, self.rect.centery))
        surface.blit(text_surf, text_rect)

        if self.focused and int(time_sec * 2.0) % 2 == 0:
            cursor_x = self.rect.x + 12 + (font.size(self.text)[0] if self.text else 0)
            cursor_x = min(cursor_x, self.rect.right - 10)
            pygame.draw.line(
                surface,
                ACCENT,
                (cursor_x, self.rect.y + 9),
                (cursor_x, self.rect.bottom - 9),
                2,
            )
