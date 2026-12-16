#!/usr/bin/env python3
"""Run the thor-llm FastAPI backend with optional TLS.

Environment:
  THOR_HOST (default 0.0.0.0), THOR_PORT (default 80)
  THOR_SSL_CERTFILE / THOR_SSL_KEYFILE: when both are set, uvicorn serves HTTPS.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    backend = Path(__file__).resolve().parent
    os.chdir(backend)
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))

    host = os.environ.get("THOR_HOST", "0.0.0.0").strip() or "0.0.0.0"
    raw_port = os.environ.get("THOR_PORT", "80").strip() or "80"
    try:
        port = int(raw_port)
    except ValueError:
        print(f"invalid THOR_PORT: {raw_port}", file=sys.stderr)
        return 2
    if not (1 <= port <= 65535):
        print(f"invalid THOR_PORT: {raw_port}", file=sys.stderr)
        return 2

    cert = os.environ.get("THOR_SSL_CERTFILE", "").strip()
    key = os.environ.get("THOR_SSL_KEYFILE", "").strip()
    if bool(cert) != bool(key):
        print("THOR_SSL_CERTFILE and THOR_SSL_KEYFILE must both be set", file=sys.stderr)
        return 2
    for label, path in (("THOR_SSL_CERTFILE", cert), ("THOR_SSL_KEYFILE", key)):
        if path and not Path(path).is_file():
            print(f"{label} does not exist: {path}", file=sys.stderr)
            return 2

    import uvicorn

    uvicorn.run(
        "app:app",
        host=host,
        port=port,
        ssl_certfile=cert or None,
        ssl_keyfile=key or None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
