"""Procedural retro sound effects manager with graceful silent fallback."""

from __future__ import annotations

import math
import struct
from typing import Optional

import pygame


def _synth_tone(
    freq_start: float,
    freq_end: float,
    duration: float,
    volume: float = 0.25,
    wave: str = "sine",
    sample_rate: int = 22050,
) -> pygame.mixer.Sound:
    n_samples = max(1, int(sample_rate * duration))
    buf = bytearray()
    phase = 0.0
    for i in range(n_samples):
        t = i / n_samples
        freq = freq_start + (freq_end - freq_start) * t
        phase += math.tau * freq / sample_rate
        if wave == "square":
            sample = 1.0 if math.sin(phase) >= 0 else -1.0
        elif wave == "saw":
            sample = 2.0 * ((phase / math.tau) % 1.0) - 1.0
        else:
            sample = math.sin(phase)
        env = math.sin(math.pi * min(1.0, t * 8.0)) if t < 0.06 else (1.0 - t)
        val = int(max(-1.0, min(1.0, sample * env * volume)) * 32767)
        buf.extend(struct.pack("<h", val))
    return pygame.mixer.Sound(buffer=bytes(buf))


class SoundManager:
    """Synthesizes short SFX in memory; silently no-ops if mixer is unavailable."""

    def __init__(self) -> None:
        self.enabled = False
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self._sounds["tag"] = _synth_tone(480, 180, 0.16, 0.30, "square")
            self._sounds["dash"] = _synth_tone(240, 560, 0.10, 0.18, "saw")
            self._sounds["pickup"] = _synth_tone(520, 880, 0.18, 0.22, "sine")
            self._sounds["shield_break"] = _synth_tone(320, 120, 0.20, 0.26, "saw")
            self._sounds["freeze"] = _synth_tone(920, 420, 0.28, 0.22, "sine")
            self._sounds["countdown"] = _synth_tone(660, 660, 0.09, 0.16, "sine")
            self._sounds["gameover"] = _synth_tone(520, 260, 0.45, 0.25, "square")
            self.enabled = True
        except pygame.error:
            self.enabled = False

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        snd: Optional[pygame.mixer.Sound] = self._sounds.get(name)
        if snd is not None:
            snd.play()
