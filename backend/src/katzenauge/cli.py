"""Command line: ``katzenauge serve`` and ``katzenauge doctor``."""

import argparse
import asyncio
import sys
import threading
import webbrowser

import uvicorn
from pydantic import ValidationError

from . import __version__
from .app import create_app
from .config import Config
from .db import migrate
from .diagnostics import run_checks
from .services import Services

MARKS = {"ok": "ok     ", "attention": "notice ", "problem": "PROBLEM"}


async def doctor(config: Config, live: bool) -> int:
    config.prepare_directories()
    await asyncio.to_thread(migrate, config.database_path)
    services = Services.create(config)
    try:
        settings = (await services.settings.load()).ai
        checks = await run_checks(config, services.db, await services.ai.status(settings))
        for check in checks:
            print(f"[{MARKS[check.status]}] {check.label}: {check.message}")
            if check.fix:
                print(f"            Fix: {check.fix}")
        failed = any(c.status == "problem" for c in checks)
        if live:
            print("\nRunning one real request on the chosen model...")
            result = await services.ai.test(settings)
            print(f"[{MARKS['ok' if result.ok else 'problem']}] {result.message}")
            if result.duration_ms:
                print(f"            Took {result.duration_ms / 1000:.1f} s")
            if result.gpu_fraction is not None:
                print(f"            {result.gpu_fraction:.0%} of the model is in graphics memory")
            failed |= not result.ok
        return int(failed)
    finally:
        await services.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="katzenauge", description="See beyond the surface.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="start Katzenauge (default)")
    serve.add_argument("--no-browser", action="store_true", help="do not open the browser")
    check = commands.add_parser("doctor", help="check this computer")
    check.add_argument("--live", action="store_true", help="also run the chosen AI model once")
    args = parser.parse_args()
    try:
        config = Config()
    except ValidationError as exc:
        sys.exit("Configuration problem: " + "; ".join(e["msg"] for e in exc.errors()))
    if args.command == "doctor":
        sys.exit(asyncio.run(doctor(config, args.live)))

    host = f"[{config.host}]" if ":" in config.host else config.host
    url = f"http://{host}:{config.port}"
    print(f"Katzenauge is starting at {url}  (press Ctrl+C to stop)")
    if not getattr(args, "no_browser", False):
        timer = threading.Timer(1.5, webbrowser.open, [url])
        timer.daemon = True
        timer.start()
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning")


if __name__ == "__main__":
    main()
