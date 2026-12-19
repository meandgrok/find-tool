"""LAN bind refusal for FIND (cc.fnd). Does not start a live server or touch data/sources_state.json."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "server.py"


def load_server():
    """Load server.py as a module without binding a port. State is not written at import."""
    name = "fnd_server_lan_bind_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SERVER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_bind_refusal_loopback_ok_without_pass():
    S = load_server()
    assert S.bind_refusal("127.0.0.1", "") == ""
    assert S.bind_refusal("localhost", "") == ""
    assert S.bind_refusal("::1", "") == ""


def test_bind_refusal_lan_needs_pass():
    S = load_server()
    why = S.bind_refusal("0.0.0.0", "")
    assert "refusing to bind 0.0.0.0" in why
    assert S.bind_refusal("10.0.0.28", "")
    assert S.bind_refusal("::", "")
    assert S.bind_refusal("0.0.0.0", "secret") == ""
