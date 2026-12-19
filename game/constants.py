"""Shared constants for Tag Arena simulation, networking, and rendering."""

# Logical arena dimensions (scaled smoothly to window size by the client)
ARENA_WIDTH = 1280
ARENA_HEIGHT = 720
WALL_THICKNESS = 24

# Simulation & network configuration
TICK_RATE = 60
SNAPSHOT_RATE = 30
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 5555
MAX_PLAYERS = 8
MAX_FRAME_SIZE = 65536  # 64 KB guard for length-prefixed JSON messages

# Round durations selectable in lobby (seconds)
DURATION_OPTIONS = [60, 90, 120, 180]
DEFAULT_DURATION = 90

# Player physics & tag rules
PLAYER_RADIUS = 18.0
BASE_SPEED = 240.0
IT_SPEED_BONUS = 1.06
DASH_MULTIPLIER = 2.65
DASH_DURATION = 0.16
DASH_COOLDOWN = 2.5
TAG_IMMUNITY_DURATION = 1.5
SHIELD_BREAK_IMMUNITY = 0.9
TAG_DISTANCE_SLACK = 4.0

# Power-ups
POWERUP_RADIUS = 16.0
POWERUP_RESPAWN_INTERVAL = 6.5
MAX_ACTIVE_POWERUPS = 4
POWERUP_TYPES = ("speed", "shield", "freeze", "invisible", "phase", "swap")

SPEED_BOOST_MULTIPLIER = 1.45
SPEED_BOOST_DURATION = 4.0
FREEZE_PULSE_RADIUS = 220.0
FREEZE_DURATION = 2.0
INVIS_DURATION = 4.0
PHASE_DURATION = 3.2
SWAP_IMMUNITY_DURATION = 0.8

# Bot settings
BOT_NAMES = [
    "Cipher",
    "Nova",
    "Blitz",
    "Echo",
    "Vex",
    "Koda",
    "Zeta",
    "Orbit",
]

# Accessible player color palette (RGB tuples)
PLAYER_COLORS = [
    (56, 189, 248),   # Sky blue
    (52, 211, 153),   # Emerald
    (251, 191, 36),   # Amber
    (167, 139, 250),  # Violet
    (244, 114, 182),  # Pink
    (45, 212, 191),   # Teal
    (251, 146, 60),   # Orange
    (163, 230, 53),   # Lime
]

IT_COLOR = (255, 68, 92)
IMMUNE_COLOR = (255, 255, 255)
SHIELD_COLOR = (251, 191, 36)
SPEED_COLOR = (34, 211, 238)
FREEZE_COLOR = (125, 211, 252)
INVIS_COLOR = (192, 132, 252)
PHASE_COLOR = (52, 211, 153)
SWAP_COLOR = (244, 114, 182)

# Power-up visual colors
POWERUP_COLORS = {
    "speed": SPEED_COLOR,
    "shield": SHIELD_COLOR,
    "freeze": FREEZE_COLOR,
    "invisible": INVIS_COLOR,
    "phase": PHASE_COLOR,
    "swap": SWAP_COLOR,
}

# Short HUD labels
POWERUP_LABELS = {
    "speed": "SPEED",
    "shield": "SHIELD",
    "freeze": "FREEZE",
    "invisible": "GHOST",
    "phase": "PHASE",
    "swap": "SWAP",
}
