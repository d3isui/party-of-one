"""Command line entry point.

    partyofone                 open the table (and the Setup screen the first time)
    partyofone setup           install the model, the painter and the voices from the terminal
    partyofone doctor          say what is installed and running
"""
from __future__ import annotations

import argparse
import asyncio
import threading
import time
import webbrowser

from . import __version__


def _size(n: int) -> str:
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{n / 1024 ** 2:.0f} MB"


async def _doctor() -> int:
    from .services import ORDER, manager
    st = await manager.status()
    sysinfo = st["system"]
    print(f"\n  Party of One {__version__}")
    print(f"  Graphics: {sysinfo['gpu']}    Free disk: {_size(sysinfo['disk_free'])}    Files: {sysinfo['data_dir']}")
    if sysinfo["missing"]:
        print(f"  Missing from the system: {', '.join(sysinfo['missing'])}\n    fix: {sysinfo['install_hint']}")
    for p in ORDER:
        part = st["parts"][p]
        state = ("running" if part["running"] else "installed, not running") if part["installed"] else (
            part["blocked"] or "not installed")
        print(f"  {part['title']:<15} {state:<24} {part['detail'] if part['installed'] else ''}".rstrip())
    print()
    return 0 if st["ready"] else 1


async def _setup(parts: list[str], model: str) -> int:
    from .services import CORE, ORDER, SetupError, manager
    try:
        manager.begin(parts or list(CORE), model)
    except SetupError as e:
        print(f"  {e}")
        return 2
    shown: dict[str, tuple] = {}
    while manager.busy():
        for p in ORDER:
            snap = manager.reports[p].snapshot()
            if snap["state"] != "working":
                continue
            pct = int(100 * snap["done"] / snap["total"]) // 5 * 5 if snap["total"] else -1
            key = (snap["step"], pct)
            if shown.get(p) != key:
                shown[p] = key
                extra = f"  {pct}% of {_size(snap['total'])}" if pct >= 0 else ""
                print(f"  [{p}] {snap['step']}{extra}", flush=True)
        await asyncio.sleep(1)
    failed = 0
    for p in ORDER:
        snap = manager.reports[p].snapshot()
        if snap["state"] == "done":
            print(f"  [{p}] ready." + (f" Note: {snap['warning']}" if snap["warning"] else ""))
        elif snap["state"] == "failed":
            failed += 1
            print(f"  [{p}] FAILED: {snap['error']}")
    manager.stop_all()
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="partyofone", description="Party of One — a solo AI-run tabletop RPG table.")
    parser.add_argument("command", nargs="?", default="play", choices=["play", "setup", "doctor"],
                        help="play (default), setup, or doctor")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this machine only)")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    parser.add_argument("--demo", action="store_true", help="use the built-in scripted narrator instead of a model")
    parser.add_argument("--only", default="", help="setup: comma-separated parts to install (dm, art, voices, premium, ears)")
    parser.add_argument("--model", default="", help="setup: the Ollama model for the Dungeon Master")
    parser.add_argument("--version", action="version", version=f"partyofone {__version__}")
    args = parser.parse_args()

    if args.command == "doctor":
        raise SystemExit(asyncio.run(_doctor()))
    if args.command == "setup":
        parts = [p.strip() for p in args.only.split(",") if p.strip()]
        raise SystemExit(asyncio.run(_setup(parts, args.model.strip())))

    from .config import load_settings, save_settings
    s = load_settings()
    if args.demo:
        s.backend = "demo"
        save_settings(s)

    import uvicorn

    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    first_run = s.backend != "demo" and not s.model
    print(f"\n  Party of One {__version__}\n  Table is open at {url}\n  Ctrl+C to close.\n")
    if first_run:
        print("  First time here: the Setup screen will install the model, the painter and the voices.\n")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url + ("/#/setup" if first_run else ""))).start()
    started = time.time()
    uvicorn.run("partyofone.server.app:app", host=args.host, port=args.port, log_level="warning",
                timeout_graceful_shutdown=3)     # Ctrl+C shouldn't wait on a painting or a long reply
    if time.time() - started < 2:
        print(f"  The game couldn't start. Is another copy already using port {args.port}?")


if __name__ == "__main__":
    main()
