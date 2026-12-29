"""Run the JARVIS backend.

Defaults:
    Host: 127.0.0.1 (local only)
    Port: 8000

For LAN / Android companion access, set remote.enabled in Settings, then start with:
    python backend/run.py --host 0.0.0.0
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the JARVIS local backend")
    parser.add_argument("--host", default=os.environ.get("JARVIS_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("JARVIS_PORT", "8000")))
    parser.add_argument("--reload", action="store_true", help="Auto-reload for development")
    args = parser.parse_args()
    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, log_level="info")


if __name__ == "__main__":
    main()
