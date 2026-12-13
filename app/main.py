from __future__ import annotations

import argparse
import logging
import sys

import uvicorn

from .config import load_config
from .db import Database
from .engine import Engine
from .server import create_app


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Versekare")
    parser.add_argument("--config", default=None, help="config.yaml yolu")
    parser.add_argument("--demo", action="store_true", help="sahte oynatıcıyla çalıştır")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument(
        "--log-level",
        default="info",
        choices=["debug", "info", "warning", "error"],
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = _parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    cfg = load_config(args.config)
    if args.demo:
        cfg.demo = True
    if args.host:
        cfg.server.host = args.host
    if args.port:
        cfg.server.port = args.port

    db = Database(cfg.db_path)
    engine = Engine(cfg, db, demo=cfg.demo)
    app = create_app(engine, cfg)

    logging.getLogger(__name__).info(
        "duvar kağıdı: http://%s:%d/wallpaper/", cfg.server.host, cfg.server.port
    )
    uvicorn.run(
        app,
        host=cfg.server.host,
        port=cfg.server.port,
        log_level=args.log_level,
        access_log=False,
    )


if __name__ == "__main__":
    main()
