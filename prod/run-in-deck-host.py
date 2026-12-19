#!/usr/bin/env python3
"""FIND -> The Deck Host. If FIND is already up (e.g. the hidden LAN run), the Deck Host just opens a window on it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROD = Path(__file__).resolve().parent
SYS = PROD / "fnd_sys"
# prod -> FIND -> its maker folder -> the Pocket ROMs folder
DECK = PROD.parents[2] / "Maker_CC" / "ROM_DECK" / "shell" / "deck_host.py"
PORT = os.environ.get("FND_PORT", "43188")
URL = f"http://127.0.0.1:{PORT}/"
HEALTH = f"http://127.0.0.1:{PORT}/api/health"


def main() -> int:
    if not (SYS / "server.py").is_file():
        print("server missing", file=sys.stderr)
        return 1
    if not DECK.is_file():
        print(f"Deck Host missing: {DECK}", file=sys.stderr)
        return 1
    cmd = [
        sys.executable,
        str(DECK),
        "--title",
        "FIND",
        "--profile",
        "desk",
        "--width",
        os.environ.get("FND_WIDTH", "1100"),
        "--height",
        os.environ.get("FND_HEIGHT", "760"),
        "--url",
        URL,
        "--health",
        HEALTH,
        "--health-timeout",
        "30",
        "--spawn",
        f"{sys.executable} server.py",
        "--spawn-cwd",
        str(SYS),
    ]
    print("FIND \u00b7 cc.fnd \u00b7 Deck Host")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
