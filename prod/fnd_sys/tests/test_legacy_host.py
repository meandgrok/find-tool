"""Updated FIND on a released host keeps its previous search sources."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def test_released_host_keeps_previous_sources_and_added_folders(tmp_path):
    mypi = tmp_path / ".mypi"
    mypi.mkdir()
    (mypi / "mypi.yaml").write_text("root: ." + chr(10))
    # A list left by an earlier build must not hide the previous sources either.
    (mypi / "connectors.yaml").write_text("schema: cc.tfc.connectors.v1" + chr(10) + "connectors: []" + chr(10))
    extra = tmp_path / "Extra Folder"
    extra.mkdir()
    (extra / "note.md").write_text("Extra folder note.")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, FND_HOST="127.0.0.1", FND_PORT=str(port),
               MYPI_ROOT=str(mypi), FIND_STATE_FILE=str(tmp_path / "state" / "sources_state.json"),
               DECK_HOST_SKINS=str(tmp_path / "no-skins"), PYTHONDONTWRITEBYTECODE="1")
    for k in ("ROSEWOOD_FOLDERS_FILE", "FIND_SOURCES", "FIND_LAN_FILE", "FIND_LIB"):
        env.pop(k, None)

    def start():
        p = subprocess.Popen([sys.executable, "server.py"], cwd=str(HERE), env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1):
                    return p
            except OSError:
                if p.poll() is not None:
                    break
                time.sleep(0.1)
        p.kill()
        raise AssertionError(p.communicate()[1].decode(errors="replace"))

    def stop(p):
        p.terminate()
        p.wait(5)

    def titles():
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/sources", timeout=10) as r:
            return [s["title"] for s in json.load(r)["sources"]]

    before = (mypi / "connectors.yaml").read_bytes()
    p = start()
    try:
        assert titles() == ["Sample pages"]
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/sources/add",
            data=json.dumps({"path": str(extra), "name": "Extra"}).encode(),
            headers={"Content-Type": "application/json", "X-FIND": "1"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            assert json.load(r)["ok"]
        assert titles() == ["Sample pages", "Extra"]
    finally:
        stop(p)
    p = start()
    try:
        assert titles() == ["Sample pages", "Extra"]
    finally:
        stop(p)
    assert (mypi / "connectors.yaml").read_bytes() == before
