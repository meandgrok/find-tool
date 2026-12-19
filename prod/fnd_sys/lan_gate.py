"""Tiny LAN passphrase gate (FIND's own copy of the cc.srf ROM Surface gate; cookie fnd_lan).

Requests from this PC (loopback) always pass. Anyone else enters the passphrase
once on a small form and gets an HttpOnly cookie signed with that passphrase,
so changing the passphrase signs everyone out. The passphrase itself lives only
in a git-ignored *.local file.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
LOGIN = "/__lan/login"
MAX_AGE = 30 * 24 * 3600


def is_local(h: Any) -> bool:
    try:
        return str(h.client_address[0]) in LOOPBACK
    except (AttributeError, IndexError, TypeError):
        return False


def clean_name(raw: str) -> str:
    name = re.sub(r"[^a-z0-9-]+", "-", str(raw or "").strip().lower()).strip("-")[:24]
    return name or "guest"


def _sign(secret: str, name: str) -> str:
    return hmac.new(secret.encode("utf-8"), ("lan:" + name).encode("utf-8"), hashlib.sha256).hexdigest()


def _cookies(h: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in str(h.headers.get("Cookie") or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def viewer(h: Any, secret: str, cookie: str) -> str | None:
    """'host' for this PC, the guest's name for a good cookie, else None."""
    if is_local(h):
        return "host"
    if not secret:
        return None
    val = _cookies(h).get(cookie, "")
    if "." not in val:
        return None
    name, sig = val.rsplit(".", 1)
    if name != clean_name(name) or name == "host":
        return None
    return name if hmac.compare_digest(sig, _sign(secret, name)) else None


def _send(h: Any, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
    h.close_connection = True
    h.send_response(code)
    h.send_header("Content-Type", ctype)
    h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "no-store")
    for k, v in (extra or {}).items():
        h.send_header(k, v)
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(body)


def _safe_next(raw: str) -> str:
    nxt = str(raw or "/")
    return nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/"


def _form(title: str, nxt: str, err: str = "") -> bytes:
    t = html.escape(title)
    e = f'<p class="err">{html.escape(err)}</p>' if err else ""
    page = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t} · come in</title>
<style>
:root {{ --bg:#0d1117; --card:#161b22; --line:#30363d; --ink:#e6edf3; --dim:#8b949e; --acc:#4b8bf5; --bad:#f07070;
  --font:"Segoe UI",system-ui,sans-serif; }}
body {{ margin:0; min-height:100vh; display:grid; place-items:center; background:var(--bg); color:var(--ink); font-family:var(--font); }}
form {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:24px; width:min(320px,86vw); display:grid; gap:12px; }}
h1 {{ margin:0; font-size:18px; }} p {{ margin:0; color:var(--dim); font-size:13px; }}
input {{ padding:10px; border-radius:8px; border:1px solid var(--line); background:var(--bg); color:var(--ink); font:inherit; }}
button {{ padding:10px; border:0; border-radius:8px; background:var(--acc); color:#fff; font:inherit; cursor:pointer; }}
.err {{ color:var(--bad); }}
</style></head><body>
<form method="post" action="{LOGIN}">
<h1>{t}</h1><p>This desk is shared on the home network. Enter the passphrase to come in.</p>{e}
<input name="name" placeholder="your name (for your own window layout)" autocomplete="nickname" maxlength="24">
<input name="pass" type="password" placeholder="passphrase" autocomplete="current-password" autofocus required>
<input type="hidden" name="next" value="{html.escape(nxt, quote=True)}">
<button type="submit">Come in</button>
</form></body></html>"""
    return page.encode("utf-8")


def gate(h: Any, secret: str, cookie: str, title: str) -> bool:
    """Call after parse_request. True = let the request through.
    False = this answered it (login form, login result, or a refusal)."""
    path = urlparse(h.path).path
    if path == LOGIN:
        if h.command == "POST":
            try:
                n = min(int(h.headers.get("Content-Length") or 0), 8192)
            except ValueError:
                n = 0
            form = parse_qs(h.rfile.read(n).decode("utf-8", "replace")) if n > 0 else {}
            given = (form.get("pass") or [""])[0]
            nxt = _safe_next((form.get("next") or ["/"])[0])
            if secret and hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8")):
                name = clean_name((form.get("name") or [""])[0])
                if name == "host":
                    name = "guest"
                val = f"{name}.{_sign(secret, name)}"
                _send(h, 303, b"", "text/plain", {
                    "Location": nxt,
                    "Set-Cookie": f"{cookie}={val}; Path=/; Max-Age={MAX_AGE}; HttpOnly; SameSite=Lax",
                })
                return False
            time.sleep(1.0)  # slow down guessing
            _send(h, 401, _form(title, nxt, "That passphrase didn't match."), "text/html; charset=utf-8")
            return False
        _send(h, 200, _form(title, _safe_next((parse_qs(urlparse(h.path).query).get("next") or ["/"])[0])),
              "text/html; charset=utf-8")
        return False
    if viewer(h, secret, cookie) is not None:
        return True
    if h.command in ("GET", "HEAD") and not path.startswith("/api/"):
        _send(h, 200, _form(title, _safe_next(h.path)), "text/html; charset=utf-8")
    else:
        _send(h, 401, b'{"ok":false,"error":"passphrase needed"}', "application/json; charset=utf-8",
              {"Location": LOGIN + "?next=" + quote(path)})
    return False
