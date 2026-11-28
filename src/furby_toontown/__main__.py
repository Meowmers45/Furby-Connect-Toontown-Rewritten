"""Command-line entry point: serve the panel and open a browser."""

from __future__ import annotations

import argparse
import contextlib
import logging
import multiprocessing
import os
import threading
import webbrowser
from pathlib import Path

import uvicorn

from . import __version__
from .app import create_app
from .config import config_file
from .service import BridgeService


def _open_browser(url: str) -> None:
    with contextlib.suppress(Exception):
        webbrowser.open(url, new=2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="furby-toontown",
        description=("Connect a Furby Connect to Toontown Rewritten population, "
                     "invasion, and Silly Meter updates."),
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8764, help="port (default: 8764)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    parser.add_argument("--demo", action="store_true", help="use a simulated Furby, no Bluetooth")
    parser.add_argument("--config", type=Path, help="path to a settings JSON file")
    parser.add_argument("--version", action="version", version=f"furby-toontown {__version__}")
    return parser


def main() -> None:
    multiprocessing.freeze_support()
    args = build_parser().parse_args()
    if args.config:
        os.environ["FURBY_TOONTOWN_CONFIG"] = str(args.config.expanduser())
    logging.basicConfig(
        level=os.environ.get("FURBY_TOONTOWN_LOG", "WARNING").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings_path = Path(os.environ.get("FURBY_TOONTOWN_CONFIG", config_file()))
    service = BridgeService(demo=args.demo, settings_path=settings_path)
    app = create_app(service)
    display_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{display_host}:{args.port}"
    print(f"Furby x Toontown bridge running at {url}")
    print(f"Settings: {settings_path}")
    if args.demo:
        print("Demo mode: using a simulated Furby. No Bluetooth hardware will be touched.")
    if not args.no_browser:
        threading.Timer(0.9, _open_browser, args=(url,)).start()
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
