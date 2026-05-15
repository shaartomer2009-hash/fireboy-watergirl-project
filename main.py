from __future__ import annotations

import argparse
import socket
import sys
import threading
import time


def port_is_busy(host: str = "127.0.0.1", port: int = 5555) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex((host, port)) == 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Launcher for the Fire & Water cyber project."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("play", "client", "server"),
        default="play",
        help="What to launch. Default: play",
    )
    args, extra = parser.parse_known_args()

    # Forward any additional CLI flags to the selected module.
    sys.argv = [sys.argv[0], *extra]

    if args.mode == "server":
        from server import server_main

        server_main.run_server()
    elif args.mode == "play":
        from server import server_main
        from client import pygame_main

        if port_is_busy():
            raise SystemExit(
                "Port 5555 is already in use. Close the old game/server first, "
                "then run: python3 main.py play"
            )

        server_thread = threading.Thread(target=server_main.run_server, daemon=True)
        server_thread.start()
        time.sleep(0.35)
        pygame_main.main()
    else:
        from client import pygame_main

        pygame_main.main()


if __name__ == "__main__":
    main()
