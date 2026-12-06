"""Start the remote: python -m remote [--demo] [--host 0.0.0.0] [--port 8080]"""

import argparse
import asyncio
import logging

from aiohttp import web

from .server import create_app


def main():
    parser = argparse.ArgumentParser(description="Apple TV remote for a tablet")
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to listen on (0.0.0.0 lets other devices on Wi-Fi connect)")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--demo", action="store_true", help="fake Apple TV, for trying the app")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    if args.demo:
        from .backend import DemoBackend
        backend = DemoBackend()
    else:
        from .backend import AppleTVBackend
        backend = AppleTVBackend(loop)

    print(f"Remote running: open http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    web.run_app(create_app(backend), host=args.host, port=args.port, loop=loop, print=None)


if __name__ == "__main__":
    main()
