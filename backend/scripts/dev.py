#!/usr/bin/env python3
"""Local development server for the thor-llm backend.

Runs the FastAPI backend on this machine with a scratch database, so UI and API
work can be checked before anything is deployed to the car.

    python backend/scripts/dev.py            # http://127.0.0.1:8092
    python backend/scripts/dev.py --reset    # wipe the scratch database first

The engine is not started here. Point THOR_ENGINE_URL at a running engine when
you need real inference; otherwise chat replies fail while the rest of the UI
still works. Use --fake-engine / --fake-tegra for an offline demo.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
STATE = REPO / "temp" / "dev"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8092)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument(
        "--fake-engine",
        action="store_true",
        help="also start backend/scripts/fake_engine.py on port 8091",
    )
    parser.add_argument(
        "--fake-tegra",
        action="store_true",
        help="feed the GPU card from backend/scripts/fake-tegrastats.py instead of tegrastats",
    )
    args = parser.parse_args()

    fake = None
    if args.fake_engine:
        env_fake = dict(os.environ)
        fake = subprocess.Popen(
            [sys.executable, str(BACKEND / "scripts" / "fake_engine.py"), "--port", "8091"],
            env=env_fake,
        )

    if args.reset and STATE.exists():
        shutil.rmtree(STATE)

    STATE.mkdir(parents=True, exist_ok=True)
    pythonpath = os.environ.get("PYTHONPATH", "")
    env = {
        **os.environ,
        "THOR_DB": str(STATE / "state.sqlite"),
        "THOR_SECRET": str(STATE / "secret.key"),
        "THOR_UI_DIR": str(BACKEND / "static" / "ui"),
        "THOR_TEMPLATES_DIR": str(BACKEND / "templates"),
        "PYTHONPATH": os.pathsep.join(p for p in (str(BACKEND), pythonpath) if p),
        "THOR_ENGINE_URL": os.environ.get("THOR_ENGINE_URL", "http://127.0.0.1:8091"),
        "THOR_ENGINE_WEB": os.environ.get("THOR_ENGINE_WEB", str(BACKEND / "engine" / "web")),
        "THOR_ENGINE_ENV": os.environ.get("THOR_ENGINE_ENV", str(STATE / "engine.env")),
        "THOR_ENGINE_RESTART_DISABLED": os.environ.get("THOR_ENGINE_RESTART_DISABLED", "1"),
        "THOR_DOCS": os.environ.get("THOR_DOCS", ""),
        "THOR_TEGRASTATS": os.environ.get(
            "THOR_TEGRASTATS",
            f"{shlex.quote(sys.executable)} {shlex.quote(str(BACKEND / 'scripts' / 'fake-tegrastats.py'))}" if args.fake_tegra else "tegrastats",
        ),
    }
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app:app",
        "--app-dir",
        str(BACKEND),
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    print(f"thor-llm dev backend: http://{args.host}:{args.port}/  (db {env['THOR_DB']})")
    try:
        return subprocess.call(cmd, env=env)
    finally:
        if fake is not None:
            fake.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
