"""gsq-sync entrypoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

def main() -> int:
    parser = argparse.ArgumentParser(
        prog="gsq-sync",
        description="Queensland geoscience CKAN mirror · by d/rksci (drksci.com)",
    )
    parser.add_argument("--version", action="version", version="gsq-sync 0.1.0 · by d/rksci · drksci.com")
    parser.add_argument("--sync-root", type=Path, help="override sync root path")
    parser.add_argument("--reset-config", action="store_true", help="reset config to defaults")
    parser.add_argument("--mute", action="store_true", help="disable sound effects")
    parser.add_argument("--headless-scan", metavar="GROUP", help="run a scan and exit (no TUI)")
    args = parser.parse_args()

    if args.mute:
        import os
        os.environ["GSQ_SYNC_MUTE"] = "1"

    if args.reset_config:
        from .config import app_data_dir
        cfg = app_data_dir() / "config.json"
        if cfg.exists():
            cfg.unlink()
            print(f"removed {cfg}")
        return 0

    from .config import load_config, save_config
    cfg = load_config()
    if args.sync_root:
        from dataclasses import replace
        cfg = replace(cfg, sync_root=args.sync_root)
        save_config(cfg)

    if args.headless_scan:
        return _headless_scan(cfg, args.headless_scan)

    from .app import run
    run()
    return 0


def _headless_scan(cfg, group: str) -> int:
    import asyncio
    from .ckan import CkanClient
    from .store import Store
    from .sync import SyncEngine
    from . import logger as _logger

    _logger.setup(cfg.sync_root)

    async def _go():
        store = Store(cfg.sync_root)
        await store.init()
        client = CkanClient()
        async with client as _:
            engine = SyncEngine(cfg, store, client)
            r = await engine.scan(group)
            print(f"scan: new={r.new} updated={r.updated} removed={r.removed}")
        await store.close()
        return 0

    return asyncio.run(_go())


if __name__ == "__main__":
    sys.exit(main())
