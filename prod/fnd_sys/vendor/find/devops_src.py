"""DEVOPS as a FIND source: runs the lifted DEVOPS search code (devops_lift.py) for one DEVOPS root.

Each root gets its own namespace, exactly like DEVOPS's server.py does for its components:
__file__ is set to <root>/prod/www_sys/server.py so SYS / ROOT / HOSTS_ROOT come out the same.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

_LIFT = HERE / "devops_lift.py"
_CODE = None


def _code():
    global _CODE
    if _CODE is None:
        _CODE = compile(_LIFT.read_text(encoding="utf-8"), str(_LIFT), "exec", dont_inherit=True)
    return _CODE


class Devops:
    """One DEVOPS pocket. `ns` is the lifted namespace (search_run, _search_index_ready, tag_slug, ...)."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        fake = self.root / "prod" / "www_sys" / "server.py"
        import types
        name = "find_devops_lift_%x" % (hash(str(self.root).lower()) & 0xFFFFFFFF)
        mod = types.ModuleType(name)
        mod.__file__ = str(fake)
        sys.modules[name] = mod  # dataclasses look their module up here
        self.ns: dict = mod.__dict__
        exec(_code(), self.ns)

    def __getattr__(self, name):
        try:
            return self.ns[name]
        except KeyError:
            raise AttributeError(name) from None

    # ---- the exact DEVOPS answer (parity mode) ----
    def search_run(self, q: str, limit: int = 20, unlocked: set[str] | None = None) -> dict:
        return self.ns["search_run"](q, limit, unlocked)

    def index(self) -> dict:
        return self.ns["_search_index_ready"]()

    def locked(self, row: dict, unlocked: set[str], memo: dict) -> bool:
        """search_run's codeword rule for one row."""
        idx = self.index()
        lk = (row["host"], row["folder"])
        got = memo.get(lk)
        if got is None:
            lock = self.ns["_search_lock_for"](row, idx.get("locks") or {})
            got = bool(lock) and self.ns["cw_token"](row["host"], lock[0], lock[1]) not in unlocked
            memo[lk] = got
        return got

    def file_rows(self):
        """(path, mtime_ns, size, [rows]) for every indexed file: the page row plus rosedoc part rows."""
        idx = self.index()
        files = idx.get("files") or {}
        for path_s, ent in files.items():
            if path_s.endswith("#rosedoc"):
                continue
            mt, size, row = ent
            if row is None:
                continue
            extra = files.get(path_s + "#rosedoc")
            rows = [row] + (list(extra[2]) if extra and extra[1] is row else [])
            yield path_s, mt, size, rows

    def codes_root(self) -> Path | None:
        try:
            return self.ns["codes_host_root"]()
        except Exception:
            return None
