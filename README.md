# Tag Arena — 2D Multiplayer Tag Game

A 2D top-down game of tag built with **Python** and **`pygame-ce`**, powered by an authoritative TCP client-server architecture for **LAN / Online multiplayer** and **Solo vs. AI Bots**.

## Features
- **Authoritative 60 Hz Server:** Embedded automatically when you click **Play Solo** or **Host LAN / Online Game**, or runnable standalone as a headless dedicated server (`--server`).
- **4 Selectable Arena Maps:** *Courtyard*, *Labyrinth*, *Pillars*, and *Fortress* — each with live preview in the lobby.
- **Dash & Tag-Back Immunity:** Press `SPACE` or `SHIFT` to dash (2.5s cooldown). The player who just tagged someone gets 1.5s of tag-back immunity.
- **Power-Ups:**
  - **Speed Boost (Cyan Bolt):** +45% movement speed for 4s.
  - **Shield (Amber Hexagon):** Blocks one incoming tag and breaks with brief immunity.
  - **Freeze Pulse (Ice Star):** Freezes nearby opponents within 220px for 2s.
- **AI Bots:** Add/remove bots in the lobby to play solo or fill empty slots (up to 8 total players).
- **Smooth Client:** 30 Hz snapshot interpolation, particle bursts, shockwave rings, screen shake, floating combat text, and procedural retro SFX.

## Setup (Ubuntu / Debian)
```bash
sudo apt install python3.12-venv python3-pip
cd ~/Desktop/tag-arena
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run the Game
```bash
.venv/bin/python main.py
```

### Controls
- **Move:** `WASD` or Arrow keys
- **Dash:** `SPACE` or `SHIFT`
- **Pause / Leave:** `ESC`

### Play Online / LAN
- **Host from the UI:** Click **Host LAN / Online Game** and share the **Server Address** shown in the lobby.
- **Join a Host:** Enter the host's IP address and port (default `5555`) and click **Join Game**.
- **Run a Headless Dedicated Server** (no `pygame-ce` required):
  ```bash
  python3 main.py --server --host 0.0.0.0 --port 5555 --map 0 --duration 90 --bots 2
  ```
- For **internet play**, forward TCP port `5555` on your router or use a tunnel/VPN such as Tailscale, ZeroTier, or playit.gg.

## Run Tests
No external dependencies required for the test suite:
```bash
python3 -m unittest discover -s tests -v
```
