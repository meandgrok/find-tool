"""Shared folder registry, Add a folder, 'from <ROM>' labels, and adversarial roseDIARY clasp tests."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
SECRET = "MIDNIGHT-CLASP-SECRET-9941"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_with_registry(root: Path, reg: Path):
    port = _free_port()
    env = dict(
        os.environ,
        FND_HOST="127.0.0.1",
        FND_PORT=str(port),
        ROSEWOOD_FOLDERS_FILE=str(reg),
        FIND_STATE_FILE=str(root / "state.json"),
        DECK_HOST_SKINS=str(root / "no-skins"),
    )
    env.pop("FIND_SOURCES", None)
    env.pop("FIND_LAN_FILE", None)
    proc = subprocess.Popen(
        [sys.executable, "server.py"],
        cwd=str(HERE),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}/"
    t0 = time.time()
    while time.time() - t0 < 20:
        if proc.poll() is not None:
            _, err = proc.communicate()
            raise RuntimeError(err.decode(errors="replace"))
        try:
            with urllib.request.urlopen(url + "api/health", timeout=1) as r:
                if json.load(r).get("ok"):
                    return proc, url
        except OSError:
            time.sleep(0.15)
    proc.kill()
    raise RuntimeError("fileFIND did not start")


def _post(url: str, body: dict):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-FIND": "1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_shared_registry_add_folder_and_adversarial_clasp_privacy():
    with tempfile.TemporaryDirectory(prefix="fnd-reg-clasp-") as td:
        root = Path(td)
        diary = root / ".mypi" / "roseDIARY"
        night = diary / "volumes" / "v1" / "2026-12-28.rosedoc"
        (night / "clasped" / "photos").mkdir(parents=True)
        (night / "rosedoc.yaml").write_text("title: Winter Night\n", encoding="utf-8")
        (night / "file.md").write_text("---\ntitle: Winter Night\n---\nPublic stamp moonphase waxing.\n", encoding="utf-8")
        (night / "clasped" / "payload.dry").write_text(f"Private diary text {SECRET}", encoding="utf-8")
        (night / "clasped" / "secret.md").write_text(f"---\ntitle: Secret\n---\n{SECRET}\n", encoding="utf-8")
        (night / "clasped" / "photos" / "ph-11111111.png").write_bytes(b"\x89PNG\r\n\x1a\n" + SECRET.encode())
        old_trash = diary / "_trash" / "20261228-230900" / "2026-12-28.rosedoc"
        old_trash.mkdir(parents=True)
        (old_trash / "ph-c3e32a97.png").write_bytes(b"\x89PNG\r\n\x1a\n" + SECRET.encode())
        (diary / "symlink-secret.md").symlink_to(night / "clasped" / "secret.md")
        sneaky_dir = root / "sneaky-clasp-link"
        sneaky_dir.symlink_to(night / "clasped")
        plain_clasped = root / "plain" / "clasped"
        plain_clasped.mkdir(parents=True)
        (plain_clasped / "ordinary.md").write_text("---\ntitle: Ordinary\n---\nOrdinary clasped folder note.\n", encoding="utf-8")

        extra = root / "extra-notes"
        extra.mkdir()
        (extra / "garden.md").write_text("---\ntitle: Extra Garden\n---\nExtra lavender note.\n", encoding="utf-8")

        reg = root / ".mypi" / "connectors.yaml"
        reg.write_text(
            f"""schema: cc.tfc.connectors.v1
sku: cc.tfc
connectors:
  - id: dry1
    name: roseDIARY
    path: {json.dumps(str(diary))}
  - id: pl1
    name: Plain
    path: {json.dumps(str(root / "plain"))}
  - id: bad1
    name: BadDirect
    path: {json.dumps(str(night / "clasped"))}
  - id: bad2
    name: BadSymlink
    path: {json.dumps(str(sneaky_dir))}
""",
            encoding="utf-8",
        )

        proc, url = _start_with_registry(root, reg)
        try:
            time.sleep(0.8)
            with urllib.request.urlopen(url + "api/sources", timeout=5) as r:
                srcs = json.load(r)["sources"]
            titles = [s["title"] for s in srcs]
            assert "roseDIARY" in titles
            assert "Plain" in titles
            assert "BadDirect" not in titles
            assert "BadSymlink" not in titles

            with urllib.request.urlopen(url + f"api/search?q={SECRET}", timeout=5) as r:
                sec = json.load(r)
            assert sec["total"] == 0 and sec["items"] == []

            with urllib.request.urlopen(url + "api/search?q=moonphase", timeout=5) as r:
                pub = json.load(r)
            assert pub["total"] == 1
            item = pub["items"][0]
            assert item["host_title"] == "roseDIARY"
            view_key = item["view"].split("k=", 1)[1]

            for rel in ("clasped/photos/ph-11111111.png", "CLASPED/photos/ph-11111111.png"):
                try:
                    urllib.request.urlopen(url + f"api/asset?k={view_key}&p={rel}", timeout=5)
                    raise AssertionError(f"asset should have been refused: {rel}")
                except urllib.error.HTTPError as e:
                    assert e.code in (403, 404)

            with urllib.request.urlopen(url + "api/search?q=Ordinary", timeout=5) as r:
                ord_res = json.load(r)
            assert ord_res["total"] >= 1

            code1, _ = _post(url + "api/sources/add", {"path": str(night / "clasped"), "name": "Nope"})
            code2, _ = _post(url + "api/sources/add", {"path": str(sneaky_dir), "name": "Nope2"})
            assert code1 == 400 and code2 == 400

            code3, res3 = _post(url + "api/sources/add", {"path": str(extra), "name": "Extra Notes"})
            assert code3 == 200 and res3["ok"]
            assert "Extra Notes" in [s["title"] for s in res3["sources"]]
            for _ in range(20):
                with urllib.request.urlopen(url + "api/search?q=lavender", timeout=5) as r:
                    lav = json.load(r)
                if lav["total"] >= 1:
                    break
                time.sleep(0.15)
            assert lav["total"] >= 1
            assert lav["items"][0]["host_title"] == "Extra Notes"
        finally:
            proc.terminate()
            proc.wait(5)
