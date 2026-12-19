"""Main Pygame-CE application and screen state machine for Tag Arena."""

from __future__ import annotations

import math
import random
import time
from typing import Optional

import pygame

from client.particles import ParticleSystem
from client.renderer import GameRenderer
from client.sound import SoundManager
from client.ui import (
    ACCENT,
    DANGER,
    SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    Button,
    TextInput,
    draw_panel,
)
from game.constants import (
    ARENA_HEIGHT,
    ARENA_WIDTH,
    DEFAULT_PORT,
    DURATION_OPTIONS,
    FREEZE_COLOR,
    IT_COLOR,
    POWERUP_COLORS,
    POWERUP_LABELS,
    SHIELD_COLOR,
    SPEED_COLOR,
    SWAP_COLOR,
)
from game.maps import MAPS, get_map
from net.client import NetClient
from net.server import GameServer, get_local_ip


class TagArenaApp:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("Tag Arena — 2D Multiplayer Tag")
        self.window = pygame.display.set_mode((ARENA_WIDTH, ARENA_HEIGHT), pygame.RESIZABLE)
        self.canvas = pygame.Surface((ARENA_WIDTH, ARENA_HEIGHT))
        self.clock = pygame.time.Clock()

        self.renderer = GameRenderer()
        self.particles = ParticleSystem()
        self.sound = SoundManager()
        self.client = NetClient()
        self.embedded_server: Optional[GameServer] = None

        self.screen = "menu"  # "menu" | "lobby" | "playing" | "results"
        self.pause_open = False
        self.running = True
        self.status_msg = ""
        self.status_is_error = False
        self.time_sec = 0.0
        self.shake_timer = 0.0
        self.last_input_send = 0.0
        self.dash_queued = False
        self.trail_timer = 0.0
        self.host_ip = get_local_ip()
        self.connected_port = DEFAULT_PORT

        # Text inputs (menu)
        self.name_input = TextInput(
            pygame.Rect(ARENA_WIDTH // 2 - 190, 215, 380, 44),
            text="Player",
            placeholder="Enter your name",
            max_len=14,
        )
        self.ip_input = TextInput(
            pygame.Rect(ARENA_WIDTH // 2 - 190, 468, 250, 42),
            text="127.0.0.1",
            placeholder="Host IP",
            max_len=40,
            allowed_chars="0123456789.abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-:",
        )
        self.port_input = TextInput(
            pygame.Rect(ARENA_WIDTH // 2 + 72, 468, 118, 42),
            text=str(DEFAULT_PORT),
            placeholder="Port",
            max_len=5,
            allowed_chars="0123456789",
        )

        self._build_menu_buttons()
        self._build_pause_buttons()

    def _build_menu_buttons(self) -> None:
        cx = ARENA_WIDTH // 2
        self.menu_buttons = [
            Button(
                pygame.Rect(cx - 190, 286, 380, 48),
                "Play Solo (vs Bots)",
                self._start_solo,
                color=(22, 110, 148),
                hover_color=(32, 142, 188),
                border_color=ACCENT,
            ),
            Button(
                pygame.Rect(cx - 190, 348, 380, 48),
                "Host LAN / Online Game",
                self._host_game,
                color=(26, 112, 88),
                hover_color=(34, 145, 112),
                border_color=SUCCESS,
            ),
            Button(
                pygame.Rect(cx - 190, 522, 260, 46),
                "Join Game",
                self._join_game,
                color=(56, 68, 118),
                hover_color=(76, 92, 156),
            ),
            Button(
                pygame.Rect(cx + 82, 522, 108, 46),
                "Quit",
                self._quit,
                color=(96, 34, 48),
                hover_color=(138, 46, 66),
                border_color=DANGER,
            ),
        ]

    def _build_pause_buttons(self) -> None:
        cx = ARENA_WIDTH // 2
        self.pause_buttons = [
            Button(
                pygame.Rect(cx - 130, 320, 260, 46),
                "Resume",
                lambda: setattr(self, "pause_open", False),
                color=(22, 110, 148),
                hover_color=(32, 142, 188),
            ),
            Button(
                pygame.Rect(cx - 130, 382, 260, 46),
                "Leave Match",
                self._leave_session,
                color=(110, 34, 48),
                hover_color=(150, 46, 66),
                border_color=DANGER,
            ),
        ]

    def _set_status(self, msg: str, is_error: bool = False) -> None:
        self.status_msg = msg
        self.status_is_error = is_error

    def _parse_port(self) -> int:
        try:
            port = int(self.port_input.text.strip() or DEFAULT_PORT)
            return port if 1 <= port <= 65535 else DEFAULT_PORT
        except ValueError:
            return DEFAULT_PORT

    def _start_solo(self) -> None:
        self._stop_embedded_server()
        name = self.name_input.text.strip() or "Player"
        try:
            server = GameServer(host="127.0.0.1", port=0, map_id=0, duration=90, initial_bots=3)
            server.start()
            self.embedded_server = server
            self.connected_port = server.actual_port
        except OSError as exc:
            self._set_status(f"Failed to start local server: {exc}", True)
            return

        if not self.client.connect("127.0.0.1", server.actual_port, name):
            self._stop_embedded_server()
            self._set_status(self.client.error or "Failed to join local server.", True)
            return

        self.particles.clear()
        self.pause_open = False
        self._set_status("")
        self.screen = "lobby"

    def _host_game(self) -> None:
        self._stop_embedded_server()
        name = self.name_input.text.strip() or "Host"
        port = self._parse_port()
        try:
            server = GameServer(host="0.0.0.0", port=port, map_id=0, duration=90, initial_bots=0, web_port=8080)
            server.start()
            self.embedded_server = server
            self.connected_port = server.actual_port
            self.host_ip = get_local_ip()
        except OSError:
            try:
                server = GameServer(host="0.0.0.0", port=port, map_id=0, duration=90, initial_bots=0, web_port=0)
                server.start()
                self.embedded_server = server
                self.connected_port = server.actual_port
                self.host_ip = get_local_ip()
            except OSError as exc:
                self._set_status(f"Port {port} unavailable: {exc}", True)
                return

        if not self.client.connect("127.0.0.1", server.actual_port, name):
            self._stop_embedded_server()
            self._set_status(self.client.error or "Failed to join hosted server.", True)
            return

        self.particles.clear()
        self.pause_open = False
        self._set_status("")
        self.screen = "lobby"

    def _join_game(self) -> None:
        self._stop_embedded_server()
        name = self.name_input.text.strip() or "Player"
        raw_host = self.ip_input.text.strip() or "127.0.0.1"
        port = self._parse_port()
        if ":" in raw_host:
            host_part, port_part = raw_host.rsplit(":", 1)
            raw_host = host_part.strip() or "127.0.0.1"
            if port_part.isdigit():
                port = int(port_part)

        self._set_status(f"Connecting to {raw_host}:{port}...")
        if not self.client.connect(raw_host, port, name, timeout=3.5):
            self._set_status(self.client.error or "Connection failed.", True)
            return

        self.connected_port = port
        self.host_ip = raw_host
        self.particles.clear()
        self.pause_open = False
        self._set_status("")
        self.screen = "lobby"

    def _stop_embedded_server(self) -> None:
        if self.embedded_server is not None:
            self.embedded_server.stop()
            self.embedded_server = None

    def _leave_session(self) -> None:
        self.client.disconnect()
        self._stop_embedded_server()
        self.pause_open = False
        self.particles.clear()
        self.screen = "menu"

    def _quit(self) -> None:
        self.running = False

    def _window_to_canvas(self, pos: tuple[int, int]) -> tuple[int, int]:
        ww, wh = self.window.get_size()
        scale = min(ww / ARENA_WIDTH, wh / ARENA_HEIGHT)
        sw = ARENA_WIDTH * scale
        sh = ARENA_HEIGHT * scale
        ox = (ww - sw) * 0.5
        oy = (wh - sh) * 0.5
        cx = int((pos[0] - ox) / max(scale, 1e-6))
        cy = int((pos[1] - oy) / max(scale, 1e-6))
        return cx, cy

    def _present(self) -> None:
        ww, wh = self.window.get_size()
        scale = min(ww / ARENA_WIDTH, wh / ARENA_HEIGHT)
        sw = int(ARENA_WIDTH * scale)
        sh = int(ARENA_HEIGHT * scale)
        ox = (ww - sw) // 2
        oy = (wh - sh) // 2
        self.window.fill((8, 10, 16))
        if sw == ARENA_WIDTH and sh == ARENA_HEIGHT:
            self.window.blit(self.canvas, (ox, oy))
        else:
            scaled = pygame.transform.smoothscale(self.canvas, (sw, sh))
            self.window.blit(scaled, (ox, oy))
        pygame.display.flip()

    def _is_local_host(self, lobby: Optional[dict]) -> bool:
        if not lobby or not self.client.player_id:
            return False
        for p in lobby.get("players", []):
            if p.get("id") == self.client.player_id:
                return bool(p.get("is_host", False))
        return False

    def _build_lobby_buttons(self, lobby: dict) -> list[Button]:
        is_host = self._is_local_host(lobby)
        can_start = len(lobby.get("players", [])) >= 2
        cur_map = int(lobby.get("map_id", 0))
        cur_dur = int(lobby.get("duration", 90))

        def prev_map() -> None:
            self.client.send_lobby_action("select_map", map_id=(cur_map - 1) % len(MAPS))

        def next_map() -> None:
            self.client.send_lobby_action("select_map", map_id=(cur_map + 1) % len(MAPS))

        def cycle_dur() -> None:
            idx = DURATION_OPTIONS.index(cur_dur) if cur_dur in DURATION_OPTIONS else 1
            nxt = DURATION_OPTIONS[(idx + 1) % len(DURATION_OPTIONS)]
            self.client.send_lobby_action("set_duration", duration=nxt)

        btns = [
            Button(
                pygame.Rect(140, 560, 170, 44),
                "+ Add Bot",
                lambda: self.client.send_lobby_action("add_bot"),
                enabled=is_host and len(lobby.get("players", [])) < 8,
            ),
            Button(
                pygame.Rect(326, 560, 170, 44),
                "- Remove Bot",
                lambda: self.client.send_lobby_action("remove_bot"),
                enabled=is_host and any(p.get("is_bot") for p in lobby.get("players", [])),
            ),
            Button(
                pygame.Rect(680, 405, 56, 40),
                "<",
                prev_map,
                enabled=is_host,
            ),
            Button(
                pygame.Rect(1084, 405, 56, 40),
                ">",
                next_map,
                enabled=is_host,
            ),
            Button(
                pygame.Rect(680, 466, 460, 42),
                f"Round Duration: {cur_dur}s  (click to cycle)",
                cycle_dur,
                enabled=is_host,
            ),
            Button(
                pygame.Rect(680, 556, 300, 52),
                "START MATCH" if is_host else "Waiting for host...",
                lambda: self.client.send_lobby_action("start_match"),
                color=(26, 128, 92),
                hover_color=(36, 160, 114),
                border_color=SUCCESS,
                enabled=is_host and can_start,
            ),
            Button(
                pygame.Rect(996, 556, 144, 52),
                "Leave",
                self._leave_session,
                color=(96, 34, 48),
                hover_color=(138, 46, 66),
                border_color=DANGER,
            ),
        ]
        return btns

    def _build_results_buttons(self, lobby: Optional[dict]) -> list[Button]:
        is_host = self._is_local_host(lobby)
        cx = ARENA_WIDTH // 2
        return [
            Button(
                pygame.Rect(cx - 260, 590, 180, 48),
                "Rematch",
                lambda: self.client.send_lobby_action("start_match"),
                color=(26, 128, 92),
                hover_color=(36, 160, 114),
                border_color=SUCCESS,
                enabled=is_host,
            ),
            Button(
                pygame.Rect(cx - 65, 590, 180, 48),
                "Lobby",
                lambda: self.client.send_lobby_action("return_lobby"),
                color=(38, 72, 128),
                hover_color=(56, 98, 168),
                enabled=is_host,
            ),
            Button(
                pygame.Rect(cx + 130, 590, 130, 48),
                "Leave",
                self._leave_session,
                color=(96, 34, 48),
                hover_color=(138, 46, 66),
                border_color=DANGER,
            ),
        ]

    def _handle_server_events(self) -> None:
        for ev in self.client.drain_events():
            kind = ev.get("event")
            x = float(ev.get("x", ARENA_WIDTH * 0.5))
            y = float(ev.get("y", ARENA_HEIGHT * 0.5))
            if kind == "tag":
                self.particles.burst(x, y, IT_COLOR, count=22, speed_max=260.0)
                self.particles.ring(x, y, 86.0, IT_COLOR, life=0.35, width=4)
                self.particles.text(x, y - 24, "TAG!", IT_COLOR)
                self.shake_timer = 0.16
                self.sound.play("tag")
            elif kind == "shield_break":
                self.particles.burst(x, y, SHIELD_COLOR, count=20, speed_max=240.0)
                self.particles.ring(x, y, 72.0, SHIELD_COLOR, life=0.32, width=4)
                self.particles.text(x, y - 24, "BLOCKED!", SHIELD_COLOR)
                self.shake_timer = 0.10
                self.sound.play("shield_break")
            elif kind == "dash":
                col = tuple(ev.get("color", ACCENT))
                self.particles.burst(x, y, col, count=8, speed_min=40.0, speed_max=130.0, life=0.25, radius=3.5)
                if ev.get("id") == self.client.player_id:
                    self.sound.play("dash")
            elif kind == "powerup_pickup":
                pk = ev.get("kind", "speed")
                col = POWERUP_COLORS.get(pk, SPEED_COLOR)
                self.particles.burst(x, y, col, count=14, speed_max=190.0)
                self.particles.ring(x, y, 52.0, col, life=0.28, width=3)
                label = f"{POWERUP_LABELS.get(pk, pk.upper())}!"
                self.particles.text(x, y - 20, label, col)
                self.sound.play("pickup")
            elif kind == "swap":
                x2 = float(ev.get("x2", x))
                y2 = float(ev.get("y2", y))
                self.particles.burst(x, y, SWAP_COLOR, count=18, speed_max=220.0)
                self.particles.ring(x, y, 70.0, SWAP_COLOR, life=0.36, width=4)
                self.particles.burst(x2, y2, SWAP_COLOR, count=18, speed_max=220.0)
                self.particles.ring(x2, y2, 70.0, SWAP_COLOR, life=0.36, width=4)
                self.particles.text(x, y - 24, "SWAP!", SWAP_COLOR)
                self.particles.text(x2, y2 - 24, "SWAP!", SWAP_COLOR)
                self.shake_timer = 0.11
                self.sound.play("pickup")
            elif kind == "freeze_pulse":
                rad = float(ev.get("radius", 220.0))
                self.particles.ring(x, y, rad, FREEZE_COLOR, life=0.45, width=5)
                self.particles.burst(x, y, FREEZE_COLOR, count=20, speed_max=230.0)
                self.particles.text(x, y - 24, "FREEZE!", FREEZE_COLOR)
                self.sound.play("freeze")
            elif kind == "countdown":
                self.sound.play("countdown")
            elif kind == "match_start":
                self.particles.clear()
                self.pause_open = False
            elif kind == "match_end":
                self.sound.play("gameover")

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(60) / 1000.0, 0.05)
            self.time_sec += dt
            mouse_canvas = self._window_to_canvas(pygame.mouse.get_pos())

            lobby = self.client.get_lobby()
            if self.screen != "menu" and not self.client.connected:
                self._set_status(self.client.error or "Disconnected from server.", True)
                self._leave_session()

            if self.screen != "menu" and lobby is not None:
                phase = lobby.get("phase", "lobby")
                if phase == "playing" and self.screen != "playing":
                    self.screen = "playing"
                    self.pause_open = False
                elif phase == "lobby" and self.screen != "lobby":
                    self.screen = "lobby"
                    self.pause_open = False
                elif phase == "results" and self.screen != "results":
                    self.screen = "results"
                    self.pause_open = False

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                    break

                if self.screen == "menu":
                    self.name_input.handle_event(event, mouse_canvas)
                    self.ip_input.handle_event(event, mouse_canvas)
                    self.port_input.handle_event(event, mouse_canvas)
                    for btn in self.menu_buttons:
                        btn.handle_event(event, mouse_canvas)
                elif self.screen == "lobby" and lobby is not None:
                    for btn in self._build_lobby_buttons(lobby):
                        btn.handle_event(event, mouse_canvas)
                elif self.screen == "playing":
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            self.pause_open = not self.pause_open
                        elif event.key in (pygame.K_SPACE, pygame.K_LSHIFT, pygame.K_RSHIFT) and not self.pause_open:
                            self.dash_queued = True
                    if self.pause_open:
                        for btn in self.pause_buttons:
                            btn.handle_event(event, mouse_canvas)
                elif self.screen == "results":
                    for btn in self._build_results_buttons(lobby):
                        btn.handle_event(event, mouse_canvas)

            # Update network & simulation visuals
            if self.screen != "menu":
                self.client.maybe_ping()
                self._handle_server_events()

            if self.screen == "playing":
                self._send_local_input()
                self.particles.update(dt)
                self.shake_timer = max(0.0, self.shake_timer - dt)

            # Render active screen
            if self.screen == "menu":
                self._draw_menu(mouse_canvas)
            elif self.screen == "lobby" and lobby is not None:
                self._draw_lobby(lobby, mouse_canvas)
            elif self.screen == "playing":
                self._draw_playing(mouse_canvas)
            elif self.screen == "results":
                self._draw_results(lobby, mouse_canvas)
            else:
                self._draw_menu(mouse_canvas)

            self._present()

        self.client.disconnect()
        self._stop_embedded_server()
        pygame.quit()

    def _send_local_input(self) -> None:
        now = time.monotonic()
        if now - self.last_input_send < (1.0 / 60.0):
            return
        self.last_input_send = now

        if self.pause_open:
            self.client.send_input(0.0, 0.0, False)
            self.dash_queued = False
            return

        keys = pygame.key.get_pressed()
        dx = float(keys[pygame.K_d] or keys[pygame.K_RIGHT]) - float(keys[pygame.K_a] or keys[pygame.K_LEFT])
        dy = float(keys[pygame.K_s] or keys[pygame.K_DOWN]) - float(keys[pygame.K_w] or keys[pygame.K_UP])
        if dx != 0.0 and dy != 0.0:
            inv = 1.0 / math.sqrt(2.0)
            dx *= inv
            dy *= inv
        dash = self.dash_queued
        self.dash_queued = False
        self.client.send_input(dx, dy, dash)

    def _draw_backdrop_grid(self) -> None:
        self.canvas.fill((12, 16, 26))
        for x in range(0, ARENA_WIDTH, 48):
            pygame.draw.line(self.canvas, (20, 27, 44), (x, 0), (x, ARENA_HEIGHT), 1)
        for y in range(0, ARENA_HEIGHT, 48):
            pygame.draw.line(self.canvas, (20, 27, 44), (0, y), (ARENA_WIDTH, y), 1)

    def _draw_menu(self, mouse_pos: tuple[int, int]) -> None:
        self._draw_backdrop_grid()
        cx = ARENA_WIDTH // 2

        title = self.renderer.font_xl.render("TAG ARENA", True, TEXT_PRIMARY)
        self.canvas.blit(title, title.get_rect(center=(cx, 108)))
        sub = self.renderer.font_sm.render(
            "2D Top-Down Multiplayer Tag  •  LAN / Online  •  Bots & Power-Ups",
            True,
            TEXT_MUTED,
        )
        self.canvas.blit(sub, sub.get_rect(center=(cx, 154)))

        card = pygame.Rect(cx - 230, 184, 460, 422)
        draw_panel(self.canvas, card)

        lbl_name = self.renderer.font_xs.render("PLAYER NAME", True, TEXT_MUTED)
        self.canvas.blit(lbl_name, (cx - 190, 196))
        self.name_input.draw(self.canvas, self.renderer.font_sm, self.time_sec)

        pygame.draw.line(self.canvas, (48, 60, 88), (cx - 190, 422), (cx + 190, 422), 2)
        lbl_join = self.renderer.font_xs.render("JOIN A HOST (IP ADDRESS & PORT)", True, TEXT_MUTED)
        self.canvas.blit(lbl_join, (cx - 190, 444))
        self.ip_input.draw(self.canvas, self.renderer.font_sm, self.time_sec)
        self.port_input.draw(self.canvas, self.renderer.font_sm, self.time_sec)

        for btn in self.menu_buttons:
            btn.draw(self.canvas, self.renderer.font_md, mouse_pos)

        if self.status_msg:
            col = DANGER if self.status_is_error else ACCENT
            st = self.renderer.font_sm.render(self.status_msg, True, col)
            self.canvas.blit(st, st.get_rect(center=(cx, 636)))

    def _draw_lobby(self, lobby: dict, mouse_pos: tuple[int, int]) -> None:
        self._draw_backdrop_grid()
        title = self.renderer.font_lg.render("MATCH LOBBY", True, TEXT_PRIMARY)
        self.canvas.blit(title, (140, 62))

        ip_info = f"Server Address: {self.host_ip}:{self.connected_port}"
        if self.embedded_server is not None and self.embedded_server.actual_web_port is not None:
            ip_info += f"   •   Mobile / Web: http://{self.host_ip}:{self.embedded_server.actual_web_port}"
        ip_surf = self.renderer.font_sm.render(ip_info, True, ACCENT)
        self.canvas.blit(ip_surf, (140, 104))

        # Left panel: players list
        left = pygame.Rect(140, 146, 480, 392)
        draw_panel(self.canvas, left)
        p_hdr = self.renderer.font_md.render(
            f"PLAYERS ({len(lobby.get('players', []))}/{lobby.get('max_players', 8)})",
            True,
            TEXT_PRIMARY,
        )
        self.canvas.blit(p_hdr, (left.x + 22, left.y + 18))

        for idx, p in enumerate(lobby.get("players", [])):
            ry = left.y + 62 + idx * 38
            row = pygame.Rect(left.x + 18, ry, left.width - 36, 32)
            pygame.draw.rect(self.canvas, (26, 34, 52), row, border_radius=8)
            col = tuple(p.get("color", ACCENT))
            pygame.draw.circle(self.canvas, col, (row.x + 18, row.centery), 8)
            name = str(p.get("name", ""))
            tag = ""
            if p.get("is_host"):
                tag = "  [HOST]"
            elif p.get("is_bot"):
                tag = "  [BOT]"
            n_surf = self.renderer.font_sm.render(name + tag, True, TEXT_PRIMARY)
            self.canvas.blit(n_surf, (row.x + 36, row.y + 6))
            if p.get("id") == self.client.player_id:
                you = self.renderer.font_xs.render("YOU", True, ACCENT)
                self.canvas.blit(you, (row.right - you.get_width() - 12, row.y + 8))

        # Right panel: map preview
        right = pygame.Rect(656, 146, 484, 392)
        draw_panel(self.canvas, right)
        map_def = get_map(int(lobby.get("map_id", 0)))
        preview_rect = pygame.Rect(right.x + 24, right.y + 24, 436, 220)
        self.renderer.draw_map_preview(self.canvas, preview_rect, map_def)

        m_name = self.renderer.font_md.render(map_def.name, True, TEXT_PRIMARY)
        self.canvas.blit(m_name, m_name.get_rect(center=(right.centerx, 425)))
        m_desc = self.renderer.font_xs.render(map_def.description, True, TEXT_MUTED)
        self.canvas.blit(m_desc, m_desc.get_rect(center=(right.centerx, 448)))

        for btn in self._build_lobby_buttons(lobby):
            btn.draw(self.canvas, self.renderer.font_sm, mouse_pos)

        note = "Need at least 2 players (or add bots) to start."
        n_surf = self.renderer.font_xs.render(note, True, TEXT_MUTED)
        self.canvas.blit(n_surf, (140, 622))

    def _draw_playing(self, mouse_pos: tuple[int, int]) -> None:
        snap = self.client.get_interpolated_snapshot()
        if snap is None:
            self._draw_backdrop_grid()
            wait = self.renderer.font_md.render("Syncing with server...", True, TEXT_MUTED)
            self.canvas.blit(wait, wait.get_rect(center=(ARENA_WIDTH // 2, ARENA_HEIGHT // 2)))
            return

        # Emit dash trail particles locally for active dashing players
        self.trail_timer += 1.0 / 60.0
        if self.trail_timer >= 0.03:
            self.trail_timer = 0.0
            for p in snap.get("players", []):
                if float(p.get("dash", 0.0)) > 0.0:
                    col = IT_COLOR if p.get("is_it") else tuple(p.get("color", ACCENT))
                    self.particles.trail(float(p["x"]), float(p["y"]), col, radius=8.0)

        shake_ox = 0
        shake_oy = 0
        if self.shake_timer > 0.0:
            mag = int(8 * (self.shake_timer / 0.16))
            shake_ox = random.randint(-mag, mag)
            shake_oy = random.randint(-mag, mag)

        map_def = get_map(int(snap.get("map_id", 0)))
        self.renderer.draw_arena(
            self.canvas,
            map_def,
            snap,
            self.client.player_id,
            self.particles,
            self.time_sec,
            shake_ox,
            shake_oy,
        )
        self.renderer.draw_hud(
            self.canvas,
            snap,
            self.client.player_id,
            self.client.ping_ms,
            map_def.name,
        )

        if self.pause_open:
            dim = pygame.Surface((ARENA_WIDTH, ARENA_HEIGHT), pygame.SRCALPHA)
            dim.fill((6, 9, 16, 175))
            self.canvas.blit(dim, (0, 0))
            panel = pygame.Rect(ARENA_WIDTH // 2 - 175, 240, 350, 226)
            draw_panel(self.canvas, panel)
            p_title = self.renderer.font_lg.render("PAUSED", True, TEXT_PRIMARY)
            self.canvas.blit(p_title, p_title.get_rect(center=(ARENA_WIDTH // 2, 282)))
            for btn in self.pause_buttons:
                btn.draw(self.canvas, self.renderer.font_md, mouse_pos)

    def _draw_results(self, lobby: Optional[dict], mouse_pos: tuple[int, int]) -> None:
        self._draw_backdrop_grid()
        cx = ARENA_WIDTH // 2
        snap = self.client.get_latest_snapshot() or {}
        rankings = snap.get("rankings", [])

        title = self.renderer.font_xl.render("ROUND OVER", True, TEXT_PRIMARY)
        self.canvas.blit(title, title.get_rect(center=(cx, 92)))

        if rankings:
            winner = rankings[0]
            w_col = tuple(winner.get("color", SUCCESS))
            w_txt = self.renderer.font_md.render(f"Winner: {winner['name']} ({winner['safe_time']:.1f}s safe)", True, w_col)
            self.canvas.blit(w_txt, w_txt.get_rect(center=(cx, 140)))

        panel = pygame.Rect(cx - 340, 175, 680, 385)
        draw_panel(self.canvas, panel)

        headers = [("RANK", 26), ("PLAYER", 110), ("SAFE TIME", 360), ("IT TIME", 480), ("TAGS", 590)]
        for text, off_x in headers:
            h_surf = self.renderer.font_xs.render(text, True, TEXT_MUTED)
            self.canvas.blit(h_surf, (panel.x + off_x, panel.y + 18))

        for i, row in enumerate(rankings):
            ry = panel.y + 48 + i * 40
            bar = pygame.Rect(panel.x + 18, ry, panel.width - 36, 34)
            bg = (34, 46, 72) if i == 0 else (24, 32, 48)
            pygame.draw.rect(self.canvas, bg, bar, border_radius=8)
            col = tuple(row.get("color", TEXT_PRIMARY))

            r_surf = self.renderer.font_sm.render(f"#{row['rank']}", True, TEXT_PRIMARY if i > 0 else (251, 191, 36))
            self.canvas.blit(r_surf, (panel.x + 32, ry + 7))

            pygame.draw.circle(self.canvas, col, (panel.x + 122, ry + 17), 7)
            name = str(row["name"]) + (" [BOT]" if row.get("is_bot") else "")
            n_surf = self.renderer.font_sm.render(name, True, TEXT_PRIMARY)
            self.canvas.blit(n_surf, (panel.x + 138, ry + 7))

            s_surf = self.renderer.font_sm.render(f"{row['safe_time']:.1f}s", True, SUCCESS)
            self.canvas.blit(s_surf, (panel.x + 364, ry + 7))

            i_surf = self.renderer.font_sm.render(f"{row['it_time']:.1f}s", True, IT_COLOR)
            self.canvas.blit(i_surf, (panel.x + 484, ry + 7))

            t_surf = self.renderer.font_sm.render(str(row["tags"]), True, ACCENT)
            self.canvas.blit(t_surf, (panel.x + 602, ry + 7))

        for btn in self._build_results_buttons(lobby):
            btn.draw(self.canvas, self.renderer.font_sm, mouse_pos)
