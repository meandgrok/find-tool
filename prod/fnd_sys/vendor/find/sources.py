r"""FIND sources besides DEVOPS: any folder of pages, packages and chips (read-only).

What a folder source reads:
  - packages: <name>.rosedoc\ and <name>.skydoc\ (marker rosedoc.yaml or skydoc.yaml; page file.sky,
    else file.md; sidecars meta.yaml, cu-tags.yaml, cabinet.notes, notes\*.chip carbons). One page per
    package, its notes ride under it, CU words and cab meta give "also in" hits (DEVOPS's rosedoc rules).
  - plain pages: .md .sky .txt
  - chips: .chip (YAML or front-matter). Bins: <name>.rosebin\ (bin.yaml names the bin).
Skipped: dot and tilde folders, .git, node_modules, __pycache__, .trash, _bak, files over 2 MB,
and any folder under a _shell codeword lock (FIND has no unlock).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

PAGE_EXT = (".md", ".sky", ".txt")
CHIP_EXT = ".chip"
PKG_SUFFIX = (".rosedoc", ".skydoc")
PKG_MARKERS = ("rosedoc.yaml", "skydoc.yaml")
PKG_PAGES = ("file.sky", "file.md")
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".trash", "_bak"}
MAX_BYTES = 2 * 1024 * 1024
SHELLS = ("_shell.sky", "_shell.md", "_index.md")

SKY_SAY_RE = re.compile(r'<(?:outlink|link|out|img|image):\s*[^<>"\n]*?"([^"<>\n]*)"\s*>', re.I)
SKY_TAGLIKE_RE = re.compile(r"</?[A-Za-z][^<>\n]*>|</>")


def sky_plain(text: str) -> str:
    """A .sky body before DEVOPS's plain-text pass: keep link labels, drop <verb: ...> actions."""
    s = SKY_SAY_RE.sub(lambda m: " " + m.group(1) + " ", text or "")
    return SKY_TAGLIKE_RE.sub(" ", s)


def is_package(p: Path) -> bool:
    return p.name.lower().endswith(PKG_SUFFIX) and any((p / m).is_file() for m in PKG_MARKERS)


def package_page(p: Path) -> Path | None:
    return next((p / n for n in PKG_PAGES if (p / n).is_file()), None)


def load_yaml(text: str):
    try:
        import yaml  # vendored PyYAML (libs\cabs\vendor) or site
        return yaml.safe_load(text)
    except Exception:
        return None


def read_chip(text: str, parse_fm) -> tuple[dict, str]:
    """(meta, body) for a .chip: front matter + body, or one YAML mapping."""
    if text.lstrip("\ufeff").startswith("---"):
        meta, body = parse_fm(text)
        if meta:
            return meta, body
    obj = load_yaml(text)
    if not isinstance(obj, dict):
        return {}, text
    meta: dict = {}
    bits: list[str] = []

    def flat(v) -> list[str]:
        if isinstance(v, dict):
            return [s for x in v.values() for s in flat(x)]
        if isinstance(v, list):
            return [s for x in v for s in flat(x)]
        return [str(v)] if v not in (None, "") and not isinstance(v, bool) else []

    for k, v in obj.items():
        kl = str(k).lower()
        if kl in ("body", "notes", "note", "text", "description", "desc", "content"):
            bits.extend(flat(v))
        elif isinstance(v, (dict, list)):
            if kl in ("tags", "pins", "cites", "edges"):
                meta[kl] = ", ".join(flat(v))
            else:
                bits.extend(flat(v))
                if kl == "chip" and isinstance(v, dict):  # Desk World chip: block
                    for kk, vv in v.items():
                        meta.setdefault(str(kk).lower(), str(vv))
        else:
            meta[str(k)] = "" if v is None else str(v)
    if "title" not in meta and meta.get("name"):
        meta["title"] = meta["name"]
    return meta, "\n".join(bits)


def codeword_locked(folder: Path, root: Path, meta_codeword, parse_fm, memo: dict) -> bool:
    """True if this folder or one above it (inside root) has a shell with a codeword."""
    cur = folder
    chain = []
    while True:
        key = os.path.normcase(str(cur))
        if key in memo:
            got = memo[key]
            break
        chain.append(key)
        got = False
        for n in SHELLS:
            f = cur / n
            if f.is_file():
                try:
                    got = bool(meta_codeword(parse_fm(f.read_text(encoding="utf-8-sig", errors="replace"))[0]))
                except OSError:
                    got = False
                break
        if got or cur == root or root not in cur.parents:
            break
        cur = cur.parent
    for k in chain:
        memo[k] = got
    return got



_OLD_DIARY_PHOTO = re.compile(r"ph-[0-9a-f]{8}(?:-[0-9]+)?\.(?:png|jpe?g|webp|gif|svg)", re.IGNORECASE)


def _clasped_parts(parts) -> bool:
    norm = [str(p).casefold().rstrip(". ") for p in parts]
    for i in range(1, len(norm)):
        if norm[i] == "clasped" and norm[i - 1].endswith(".rosedoc"):
            return True
    for i in range(len(norm) - 3):
        if (
            norm[i] == "_trash"
            and re.fullmatch(r"[0-9]{8}-[0-9]{6}", norm[i + 1])
            and norm[i + 2].endswith(".rosedoc")
            and _OLD_DIARY_PHOTO.fullmatch(norm[i + 3])
        ):
            return True
    return False


def is_clasped_path(path: Path | str | None) -> bool:
    """True if path is inside (or resolves to) a roseDIARY clasped/ folder or old trashed diary photo."""
    if path is None:
        return False
    raw = str(path).strip()
    if not raw:
        return False
    try:
        for val in (os.path.expanduser(raw), os.path.expandvars(os.path.expanduser(raw))):
            p = Path(val).absolute()
            if _clasped_parts(p.parts) or _clasped_parts(Path(os.path.normpath(str(p))).parts):
                return True
            if _clasped_parts(p.resolve().parts):
                return True
    except (OSError, ValueError, RuntimeError):
        return True
    return False


def walk(root: Path):
    """Yield ('pkg', folder) / ('file', path, mtime_ns, size), skipping noise and clasped diary content."""
    if is_clasped_path(root):
        return
    try:
        with os.scandir(root) as it:
            entries = sorted(it, key=lambda e: e.name.lower())
    except OSError:
        return
    dirs = []
    for e in entries:
        name = e.name
        p = Path(e.path)
        if is_clasped_path(p):
            continue
        try:
            is_dir = e.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if is_dir:
            if name[:1] in ".~" or name in SKIP_DIRS:
                continue
            if is_package(p):
                yield ("pkg", p)
            else:
                dirs.append(p)
            continue
        low = name.lower()
        if low.endswith(PAGE_EXT) or low.endswith(CHIP_EXT):
            try:
                st = e.stat()
            except OSError:
                continue
            if st.st_size <= MAX_BYTES:
                yield ("file", p, st.st_mtime_ns, st.st_size)
    for d in dirs:
        yield from walk(d)
