"""FIND skips trashed diary nights and still searches ordinary trash."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from test_shared_registry_and_clasp import _post, _start_with_registry


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


@pytest.mark.parametrize("mode", ["parent", "trash"])
def test_trashed_diary_nights_not_added_or_searched(tmp_path, mode):
    root = tmp_path / "files"
    stamp = root / "_trash" / "20261221-101010"
    night = stamp / "2026-12-19.rosedoc"
    (night / "pages").mkdir(parents=True)
    (night / "rosedoc.yaml").write_text("title: Private night" + chr(10))
    (night / "file.md").write_text("trasheddiarysecret")
    (night / "pages" / "page.md").write_text("trasheddiarysecret")
    ordinary = stamp / "ordinary-folder"
    ordinary.mkdir()
    (ordinary / "receipt.md").write_text("ordinarytrashreceipt")
    alias = tmp_path / "alias"
    alias.symlink_to(night, target_is_directory=True)

    parent = root if mode == "parent" else root / "_trash"
    rows = [
        {"id": "parent", "name": "Parent", "path": str(parent)},
        {"id": "night", "name": "Old night", "path": str(night)},
        {"id": "alias", "name": "Alias", "path": str(alias)},
    ]
    reg = tmp_path / ".mypi" / "connectors.yaml"
    reg.parent.mkdir()
    reg.write_text(json.dumps({"schema": "cc.tfc.connectors.v1", "sku": "cc.tfc", "connectors": rows}))

    proc, url = _start_with_registry(tmp_path, reg)
    try:
        code, data = get(url + "api/sources")
        assert code == 200
        assert [s["title"] for s in data["sources"]] == ["Parent"]

        for bad in (night, night / "pages", alias):
            code, _ = _post(url + "api/sources/add", {"path": str(bad), "name": "Private"})
            assert code == 400

        for _ in range(50):
            _, found = get(url + "api/search?q=ordinarytrashreceipt")
            if found.get("total"):
                break
            time.sleep(0.1)
        assert found["total"] >= 1, found
        _, secret = get(url + "api/search?q=trasheddiarysecret")
        assert secret["total"] == 0 and secret["items"] == []

        code, added = _post(url + "api/sources/add", {"path": str(ordinary), "name": "Ordinary"})
        assert code == 200 and added["ok"]
        code, _ = _post(url + "api/sources/add", {"path": str(stamp), "name": "Stamp"})
        assert code == 200
        _, secret = get(url + "api/search?q=trasheddiarysecret")
        assert secret["total"] == 0
    finally:
        proc.terminate()
        proc.wait(5)
