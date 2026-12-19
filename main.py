"""Entry point for Tag Arena (GUI client or headless dedicated server)."""

from __future__ import annotations

import argparse
import signal
import sys
import time

from game.constants import DEFAULT_DURATION, DEFAULT_HOST, DEFAULT_PORT
from game.maps import MAPS


def run_dedicated_server(args: argparse.Namespace) -> None:
    from net.server import GameServer, get_local_ip

    server = GameServer(
        host=args.host,
        port=args.port,
        map_id=args.map,
        duration=args.duration,
        initial_bots=args.bots,
        web_port=None if args.web_port < 0 else args.web_port,
    )
    server.start()
    lan_ip = get_local_ip()
    map_name = MAPS[args.map].name if 0 <= args.map < len(MAPS) else MAPS[0].name
    web_line = (
        f"Mobile / Web client: http://{lan_ip}:{server.actual_web_port}\n"
        if server.actual_web_port is not None
        else "Mobile / Web client: disabled\n"
    )
    print(
        f"Tag Arena dedicated server listening on {args.host}:{server.actual_port} "
        f"(LAN IP: {lan_ip})\n"
        f"{web_line}"
        f"Map: {map_name} | Duration: {args.duration}s | Initial bots: {args.bots}\n"
        f"Press Ctrl+C to stop.",
        flush=True,
    )

    stop_flag = False

    def _handle_stop(_sig: int, _frame: object) -> None:
        nonlocal stop_flag
        stop_flag = True

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    try:
        while not stop_flag:
            time.sleep(0.25)
    finally:
        server.stop()
        print("Server stopped.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tag Arena — 2D Multiplayer Tag Game")
    parser.add_argument("--server", action="store_true", help="Run as headless dedicated server")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Server bind host (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Server port (default: {DEFAULT_PORT})")
    parser.add_argument("--web-port", type=int, default=8080, help="Mobile/Web HTTP+WS port, -1 to disable (default: 8080)")
    parser.add_argument("--map", type=int, default=0, help=f"Initial map id 0..{len(MAPS) - 1} (default: 0)")
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION, help=f"Round duration seconds (default: {DEFAULT_DURATION})")
    parser.add_argument("--bots", type=int, default=0, help="Initial number of AI bots (default: 0)")
    args = parser.parse_args()

    if args.server:
        run_dedicated_server(args)
        return

    try:
        from client.app import TagArenaApp
    except ModuleNotFoundError as exc:
        print(f"Missing dependency ({exc}). Install with: pip install -r requirements.txt", file=sys.stderr)
        sys.exit(1)

    app = TagArenaApp()
    app.run()


if __name__ == "__main__":
    main()
