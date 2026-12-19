"""Headless authoritative simulation for Tag Arena (no pygame dependency)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Optional

from game.ai import compute_bot_input
from game.constants import (
    BASE_SPEED,
    BOT_NAMES,
    DASH_COOLDOWN,
    DASH_DURATION,
    DASH_MULTIPLIER,
    DEFAULT_DURATION,
    DURATION_OPTIONS,
    FREEZE_DURATION,
    FREEZE_PULSE_RADIUS,
    INVIS_DURATION,
    IT_SPEED_BONUS,
    MAX_ACTIVE_POWERUPS,
    MAX_PLAYERS,
    PHASE_DURATION,
    PLAYER_COLORS,
    PLAYER_RADIUS,
    POWERUP_RADIUS,
    POWERUP_RESPAWN_INTERVAL,
    POWERUP_TYPES,
    SHIELD_BREAK_IMMUNITY,
    SPEED_BOOST_DURATION,
    SPEED_BOOST_MULTIPLIER,
    SWAP_IMMUNITY_DURATION,
    TAG_DISTANCE_SLACK,
    TAG_IMMUNITY_DURATION,
)
from game.maps import MAPS, MapDef, clamp_outer_bounds, get_map, resolve_arena_bounds


@dataclass
class Player:
    id: str
    name: str
    color: tuple[int, int, int]
    is_bot: bool = False
    is_host: bool = False
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    facing_x: float = 1.0
    facing_y: float = 0.0
    is_it: bool = False
    dash_timer: float = 0.0
    dash_cooldown: float = 0.0
    dash_dir_x: float = 1.0
    dash_dir_y: float = 0.0
    immunity_timer: float = 0.0
    no_tagback_id: Optional[str] = None
    speed_timer: float = 0.0
    freeze_timer: float = 0.0
    invis_timer: float = 0.0
    phase_timer: float = 0.0
    shield_active: bool = False
    safe_time: float = 0.0
    it_time: float = 0.0
    tags_made: int = 0

    # Latest buffered input from client or AI
    input_dx: float = 0.0
    input_dy: float = 0.0
    input_dash: bool = False
    last_input_seq: int = 0

    # AI state
    ai_last_x: float = 0.0
    ai_last_y: float = 0.0
    ai_stuck_timer: float = 0.0
    ai_escape_timer: float = 0.0
    ai_escape_x: float = 0.0
    ai_escape_y: float = 0.0

    def to_lobby_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "color": list(self.color),
            "is_bot": self.is_bot,
            "is_host": self.is_host,
        }

    def to_snapshot_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "color": list(self.color),
            "is_bot": self.is_bot,
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "spd": round(math.hypot(self.vx, self.vy), 1),
            "fx": round(self.facing_x, 2),
            "fy": round(self.facing_y, 2),
            "is_it": self.is_it,
            "dash": round(self.dash_timer, 2),
            "dash_cd": round(self.dash_cooldown, 2),
            "immune": round(self.immunity_timer, 2),
            "no_tagback_id": self.no_tagback_id,
            "speed": round(self.speed_timer, 2),
            "freeze": round(self.freeze_timer, 2),
            "invis": round(self.invis_timer, 2),
            "phase": round(self.phase_timer, 2),
            "shield": self.shield_active,
            "safe": round(self.safe_time, 1),
            "it_t": round(self.it_time, 1),
            "tags": self.tags_made,
            "seq": self.last_input_seq,
        }


@dataclass
class PowerUp:
    id: int
    kind: str  # "speed" | "shield" | "freeze"
    x: float
    y: float

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "x": round(self.x, 1), "y": round(self.y, 1)}


@dataclass
class GameSimulation:
    """Authoritative state machine covering lobby, active match, and results."""

    map_id: int = 0
    duration: int = DEFAULT_DURATION
    phase: str = "lobby"  # "lobby" | "playing" | "results"
    players: dict[str, Player] = field(default_factory=dict)
    powerups: list[PowerUp] = field(default_factory=list)
    time_remaining: float = float(DEFAULT_DURATION)
    powerup_timer: float = 3.5
    countdown_announced: int = 6
    _next_bot_num: int = 1
    _next_powerup_id: int = 1
    _events: list[dict[str, Any]] = field(default_factory=list)
    _rng: random.Random = field(default_factory=random.Random)

    @property
    def map_def(self) -> MapDef:
        return get_map(self.map_id)

    def _pick_color(self) -> tuple[int, int, int]:
        used = {p.color for p in self.players.values()}
        for color in PLAYER_COLORS:
            if color not in used:
                return color
        return PLAYER_COLORS[len(self.players) % len(PLAYER_COLORS)]

    def add_player(self, player_id: str, name: str) -> Optional[Player]:
        if len(self.players) >= MAX_PLAYERS:
            return None
        clean_name = (name.strip() or f"Player{len(self.players) + 1}")[:14]
        is_host = not any(not p.is_bot for p in self.players.values())
        player = Player(
            id=player_id,
            name=clean_name,
            color=self._pick_color(),
            is_bot=False,
            is_host=is_host,
        )
        self.players[player_id] = player
        if self.phase == "playing":
            self._place_player_at_spawn(player, len(self.players) - 1)
            if not any(p.is_it for p in self.players.values()):
                player.is_it = True
        return player

    def remove_player(self, player_id: str) -> None:
        removed = self.players.pop(player_id, None)
        if removed is None:
            return
        if removed.is_host:
            for p in self.players.values():
                if not p.is_bot:
                    p.is_host = True
                    break
        for p in self.players.values():
            if p.no_tagback_id == player_id:
                p.no_tagback_id = None
        if self.phase == "playing":
            if removed.is_it and self.players:
                new_it = self._rng.choice(list(self.players.values()))
                new_it.is_it = True
                new_it.immunity_timer = 0.0
                new_it.no_tagback_id = None
                self._emit("new_it", id=new_it.id, name=new_it.name, x=round(new_it.x, 1), y=round(new_it.y, 1))
            if len(self.players) < 2:
                self.phase = "results"
                self._emit("match_end", reason="not_enough_players")

    def add_bot(self) -> Optional[Player]:
        if len(self.players) >= MAX_PLAYERS:
            return None
        bot_id = f"bot_{self._next_bot_num}"
        name_pool = [n for n in BOT_NAMES if n not in {p.name for p in self.players.values()}]
        bot_name = name_pool[0] if name_pool else f"Bot{self._next_bot_num}"
        self._next_bot_num += 1
        bot = Player(
            id=bot_id,
            name=bot_name,
            color=self._pick_color(),
            is_bot=True,
            is_host=False,
        )
        self.players[bot_id] = bot
        if self.phase == "playing":
            self._place_player_at_spawn(bot, len(self.players) - 1)
        return bot

    def remove_bot(self) -> bool:
        bots = [pid for pid, p in self.players.items() if p.is_bot]
        if not bots:
            return False
        self.remove_player(bots[-1])
        return True

    def select_map(self, map_id: int) -> None:
        if 0 <= map_id < len(MAPS):
            self.map_id = map_id

    def set_duration(self, duration: int) -> None:
        if duration in DURATION_OPTIONS:
            self.duration = duration

    def _place_player_at_spawn(self, player: Player, index: int) -> None:
        spawns = self.map_def.spawn_points
        sx, sy = spawns[index % len(spawns)]
        player.x, player.y = resolve_arena_bounds(sx, sy, PLAYER_RADIUS, self.map_def)
        player.vx = 0.0
        player.vy = 0.0
        player.ai_last_x = player.x
        player.ai_last_y = player.y

    def start_match(self) -> bool:
        if len(self.players) < 2:
            return False
        self.phase = "playing"
        self.time_remaining = float(self.duration)
        self.powerups.clear()
        self.powerup_timer = 3.0
        self.countdown_announced = 6

        player_list = list(self.players.values())
        self._rng.shuffle(player_list)
        for idx, p in enumerate(player_list):
            self._place_player_at_spawn(p, idx)
            p.is_it = False
            p.dash_timer = 0.0
            p.dash_cooldown = 0.0
            p.immunity_timer = 0.0
            p.no_tagback_id = None
            p.speed_timer = 0.0
            p.freeze_timer = 0.0
            p.invis_timer = 0.0
            p.phase_timer = 0.0
            p.shield_active = False
            p.safe_time = 0.0
            p.it_time = 0.0
            p.tags_made = 0
            p.input_dx = 0.0
            p.input_dy = 0.0
            p.input_dash = False
            p.ai_stuck_timer = 0.0
            p.ai_escape_timer = 0.0

        starter = self._rng.choice(player_list)
        starter.is_it = True
        self._spawn_powerup()
        self._emit("match_start", map_id=self.map_id, it_id=starter.id, it_name=starter.name)
        return True

    def return_to_lobby(self) -> None:
        self.phase = "lobby"
        self.powerups.clear()
        for p in self.players.values():
            p.is_it = False
            p.shield_active = False
            p.freeze_timer = 0.0
            p.invis_timer = 0.0
            p.phase_timer = 0.0
            p.speed_timer = 0.0
            p.immunity_timer = 0.0
            p.no_tagback_id = None
            p.dash_timer = 0.0
            p.dash_cooldown = 0.0

    def set_input(self, player_id: str, dx: float, dy: float, dash: bool, seq: int = 0) -> None:
        player = self.players.get(player_id)
        if player is None or player.is_bot:
            return
        length = math.hypot(dx, dy)
        if length > 1.0:
            dx /= length
            dy /= length
        player.input_dx = dx
        player.input_dy = dy
        if dash:
            player.input_dash = True
        player.last_input_seq = seq

    def _emit(self, event_type: str, **data: Any) -> None:
        self._events.append({"event": event_type, **data})

    def drain_events(self) -> list[dict[str, Any]]:
        if not self._events:
            return []
        events = self._events
        self._events = []
        return events

    def _spawn_powerup(self) -> None:
        if len(self.powerups) >= MAX_ACTIVE_POWERUPS:
            return
        spawns = list(self.map_def.powerup_spawns)
        self._rng.shuffle(spawns)
        chosen: Optional[tuple[float, float]] = None
        for sx, sy in spawns:
            if all(math.hypot(sx - pu.x, sy - pu.y) > 48.0 for pu in self.powerups):
                chosen = (sx, sy)
                break
        if chosen is None:
            return
        kind = self._rng.choice(POWERUP_TYPES)
        pu = PowerUp(id=self._next_powerup_id, kind=kind, x=chosen[0], y=chosen[1])
        self._next_powerup_id += 1
        self.powerups.append(pu)
        self._emit("powerup_spawn", id=pu.id, kind=pu.kind, x=round(pu.x, 1), y=round(pu.y, 1))

    def step(self, dt: float) -> None:
        if self.phase != "playing":
            return

        dt = min(dt, 0.05)  # Clamp huge delta spikes
        self.time_remaining = max(0.0, self.time_remaining - dt)

        # Countdown tick events for final 5 seconds
        sec_left = math.ceil(self.time_remaining)
        if 1 <= sec_left <= 5 and sec_left < self.countdown_announced:
            self.countdown_announced = sec_left
            self._emit("countdown", seconds=sec_left)

        player_list = list(self.players.values())
        map_def = self.map_def

        # 1. Update timers, AI inputs, and movement
        for p in player_list:
            p.dash_cooldown = max(0.0, p.dash_cooldown - dt)
            p.immunity_timer = max(0.0, p.immunity_timer - dt)
            p.speed_timer = max(0.0, p.speed_timer - dt)
            p.freeze_timer = max(0.0, p.freeze_timer - dt)
            p.invis_timer = max(0.0, p.invis_timer - dt)
            p.phase_timer = max(0.0, p.phase_timer - dt)
            if p.dash_timer > 0.0:
                p.dash_timer = max(0.0, p.dash_timer - dt)

            if p.is_it:
                p.it_time += dt
            else:
                p.safe_time += dt

            if p.is_bot:
                dx, dy, want_dash = compute_bot_input(p, player_list, self.powerups, map_def, dt)
            else:
                dx, dy, want_dash = p.input_dx, p.input_dy, p.input_dash
                p.input_dash = False

            if p.freeze_timer > 0.0:
                p.vx = 0.0
                p.vy = 0.0
                continue

            if math.hypot(dx, dy) > 0.01:
                len_d = math.hypot(dx, dy)
                p.facing_x = dx / len_d
                p.facing_y = dy / len_d

            if want_dash and p.dash_cooldown <= 0.0 and p.dash_timer <= 0.0:
                p.dash_timer = DASH_DURATION
                p.dash_cooldown = DASH_COOLDOWN
                if math.hypot(dx, dy) > 0.01:
                    len_d = math.hypot(dx, dy)
                    p.dash_dir_x = dx / len_d
                    p.dash_dir_y = dy / len_d
                else:
                    p.dash_dir_x = p.facing_x
                    p.dash_dir_y = p.facing_y
                self._emit("dash", id=p.id, x=round(p.x, 1), y=round(p.y, 1), color=list(p.color))

            speed = BASE_SPEED
            if p.is_it:
                speed *= IT_SPEED_BONUS
            if p.speed_timer > 0.0:
                speed *= SPEED_BOOST_MULTIPLIER

            if p.dash_timer > 0.0:
                move_x = p.dash_dir_x * speed * DASH_MULTIPLIER
                move_y = p.dash_dir_y * speed * DASH_MULTIPLIER
            else:
                move_x = dx * speed
                move_y = dy * speed

            p.vx = move_x
            p.vy = move_y
            p.x += p.vx * dt
            p.y += p.vy * dt
            if p.phase_timer > 0.0:
                p.x, p.y = clamp_outer_bounds(p.x, p.y, PLAYER_RADIUS, map_def)
            else:
                p.x, p.y = resolve_arena_bounds(p.x, p.y, PLAYER_RADIUS, map_def)

        # 2. Power-up respawn & pickups
        self.powerup_timer -= dt
        if self.powerup_timer <= 0.0:
            self._spawn_powerup()
            self.powerup_timer = POWERUP_RESPAWN_INTERVAL

        remaining_powerups: list[PowerUp] = []
        pickup_dist = PLAYER_RADIUS + POWERUP_RADIUS
        for pu in self.powerups:
            picked_by: Optional[Player] = None
            for p in player_list:
                if math.hypot(p.x - pu.x, p.y - pu.y) <= pickup_dist:
                    picked_by = p
                    break
            if picked_by is None:
                remaining_powerups.append(pu)
            else:
                self._apply_powerup(picked_by, pu, player_list)
        self.powerups = remaining_powerups

        # 3. Player-to-player soft separation & tag collision
        tag_dist = PLAYER_RADIUS * 2.0 + TAG_DISTANCE_SLACK
        min_sep = PLAYER_RADIUS * 2.0
        for i in range(len(player_list)):
            a = player_list[i]
            for j in range(i + 1, len(player_list)):
                b = player_list[j]
                dx = b.x - a.x
                dy = b.y - a.y
                dist = math.hypot(dx, dy)

                # Tag check
                if dist <= tag_dist and (a.is_it != b.is_it):
                    tagger, runner = (a, b) if a.is_it else (b, a)
                    self._try_tag(tagger, runner)

                # Soft physical separation so players don't stack identically
                if 1e-4 < dist < min_sep:
                    overlap = (min_sep - dist) * 0.5
                    nx = dx / dist
                    ny = dy / dist
                    a.x -= nx * overlap
                    a.y -= ny * overlap
                    b.x += nx * overlap
                    b.y += ny * overlap
                    a.x, a.y = (
                        clamp_outer_bounds(a.x, a.y, PLAYER_RADIUS, map_def)
                        if a.phase_timer > 0.0
                        else resolve_arena_bounds(a.x, a.y, PLAYER_RADIUS, map_def)
                    )
                    b.x, b.y = (
                        clamp_outer_bounds(b.x, b.y, PLAYER_RADIUS, map_def)
                        if b.phase_timer > 0.0
                        else resolve_arena_bounds(b.x, b.y, PLAYER_RADIUS, map_def)
                    )

        # 4. End-of-round check
        if self.time_remaining <= 0.0:
            self.phase = "results"
            self._emit("match_end", reason="time_up")

    def _apply_powerup(self, player: Player, pu: PowerUp, all_players: list[Player]) -> None:
        if pu.kind == "speed":
            player.speed_timer = SPEED_BOOST_DURATION
            self._emit("powerup_pickup", id=player.id, kind="speed", x=round(pu.x, 1), y=round(pu.y, 1))
        elif pu.kind == "shield":
            player.shield_active = True
            self._emit("powerup_pickup", id=player.id, kind="shield", x=round(pu.x, 1), y=round(pu.y, 1))
        elif pu.kind == "invisible":
            player.invis_timer = INVIS_DURATION
            self._emit("powerup_pickup", id=player.id, kind="invisible", x=round(pu.x, 1), y=round(pu.y, 1))
        elif pu.kind == "phase":
            player.phase_timer = PHASE_DURATION
            self._emit("powerup_pickup", id=player.id, kind="phase", x=round(pu.x, 1), y=round(pu.y, 1))
        elif pu.kind == "swap":
            others = [p for p in all_players if p.id != player.id]
            if others:
                target = self._rng.choice(others)
                ox, oy = player.x, player.y
                tx, ty = target.x, target.y
                player.x, player.y = tx, ty
                target.x, target.y = ox, oy
                player.immunity_timer = max(player.immunity_timer, SWAP_IMMUNITY_DURATION)
                target.immunity_timer = max(target.immunity_timer, SWAP_IMMUNITY_DURATION)
                self._emit(
                    "swap",
                    id=player.id,
                    target_id=target.id,
                    x=round(tx, 1),
                    y=round(ty, 1),
                    x2=round(ox, 1),
                    y2=round(oy, 1),
                )
        elif pu.kind == "freeze":
            frozen_ids: list[str] = []
            for other in all_players:
                if other.id == player.id:
                    continue
                if math.hypot(other.x - player.x, other.y - player.y) <= FREEZE_PULSE_RADIUS:
                    other.freeze_timer = FREEZE_DURATION
                    frozen_ids.append(other.id)
            self._emit(
                "freeze_pulse",
                id=player.id,
                x=round(player.x, 1),
                y=round(player.y, 1),
                radius=FREEZE_PULSE_RADIUS,
                frozen=frozen_ids,
            )

    def _try_tag(self, tagger: Player, runner: Player) -> None:
        strict_no_tagback = len(self.players) >= 3
        if runner.immunity_timer > 0.0 or tagger.freeze_timer > 0.0:
            return
        if strict_no_tagback and tagger.no_tagback_id == runner.id:
            return
        if runner.shield_active:
            runner.shield_active = False
            runner.immunity_timer = SHIELD_BREAK_IMMUNITY
            self._emit(
                "shield_break",
                tagger_id=tagger.id,
                runner_id=runner.id,
                x=round(runner.x, 1),
                y=round(runner.y, 1),
            )
            return

        tagger.is_it = False
        tagger.no_tagback_id = None
        tagger.immunity_timer = 0.0 if strict_no_tagback else TAG_IMMUNITY_DURATION
        tagger.tags_made += 1
        runner.is_it = True
        runner.no_tagback_id = tagger.id if strict_no_tagback else None
        runner.immunity_timer = 0.0
        self._emit(
            "tag",
            tagger_id=tagger.id,
            tagger_name=tagger.name,
            runner_id=runner.id,
            runner_name=runner.name,
            x=round(runner.x, 1),
            y=round(runner.y, 1),
        )

    def get_rankings(self) -> list[dict[str, Any]]:
        ordered = sorted(
            self.players.values(),
            key=lambda p: (round(p.safe_time, 2), p.tags_made, -p.it_time),
            reverse=True,
        )
        return [
            {
                "rank": idx + 1,
                "id": p.id,
                "name": p.name,
                "color": list(p.color),
                "is_bot": p.is_bot,
                "safe_time": round(p.safe_time, 1),
                "it_time": round(p.it_time, 1),
                "tags": p.tags_made,
            }
            for idx, p in enumerate(ordered)
        ]

    def lobby_state(self) -> dict[str, Any]:
        return {
            "type": "lobby",
            "phase": self.phase,
            "map_id": self.map_id,
            "map_name": self.map_def.name,
            "duration": self.duration,
            "max_players": MAX_PLAYERS,
            "players": [p.to_lobby_dict() for p in self.players.values()],
        }

    def snapshot_state(self, server_time: float) -> dict[str, Any]:
        data: dict[str, Any] = {
            "type": "snapshot",
            "t": round(server_time, 4),
            "phase": self.phase,
            "map_id": self.map_id,
            "time_left": round(self.time_remaining, 2),
            "players": [p.to_snapshot_dict() for p in self.players.values()],
            "powerups": [pu.to_dict() for pu in self.powerups],
        }
        if self.phase == "results":
            data["rankings"] = self.get_rankings()
        return data
