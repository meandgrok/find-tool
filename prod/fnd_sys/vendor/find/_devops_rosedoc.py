"""ROSEDOC core (trial, OIX only). Stdlib. See the ROSEDOC format notes.

A rosedoc is a folder  <slug>.rosedoc/  holding:
  rosedoc.yaml   marker + format version + crate + title
  file.md        the page
  meta.yaml      cab meta split by house: io / ab / dx / tps
  cu-tags.yaml   CU thoughts
  cabinet.notes  notes, each "---" front matter + body, separated by lines exactly "====="
Rosedocs are the truth; build_index() output is disposable.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

SUFFIX = ".rosedoc"
FORMAT = 1
MARKER = "rosedoc.yaml"
PAGE = "file.md"
META = "meta.yaml"
CU = "cu-tags.yaml"
NOTES = "cabinet.notes"
HOUSES = ("io", "ab", "dx", "tps")
NOTE_SEP = "====="
NOTE_ESC = "\\====="
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


# ---------- small YAML subset (what rosedoc parts use) ----------

_PLAIN_OK = re.compile(r"^[A-Za-z0-9_.@/+-][A-Za-z0-9 _.@/+()-]*$")


def _scalar(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if s == "" or not _PLAIN_OK.match(s) or s.lower() in ("null", "true", "false", "~") or s.strip() != s or re.fullmatch(r"-?\d+(\.\d+)?", s):
        return json.dumps(s, ensure_ascii=False)
    return s


def _flow(lst) -> str:
    return "[" + ", ".join(_scalar(x) for x in lst) + "]"


def dump_yaml(obj, indent: int = 0) -> str:
    pad = " " * indent
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict):
                if not v:
                    out.append(f"{pad}{k}: {{}}")
                else:
                    out.append(f"{pad}{k}:")
                    out.append(dump_yaml(v, indent + 2))
            elif isinstance(v, list):
                if all(not isinstance(x, (dict, list)) for x in v):
                    out.append(f"{pad}{k}: {_flow(v)}")
                else:
                    out.append(f"{pad}{k}:")
                    out.append(dump_yaml(v, indent + 2))
            elif isinstance(v, str) and "\n" in v:
                out.append(f"{pad}{k}: |")
                for line in v.rstrip("\n").split("\n"):
                    out.append(f"{pad}  {line}" if line else "")
            else:
                out.append(f"{pad}{k}: {_scalar(v)}")
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict) and item:
                body = dump_yaml(item, indent + 2).split("\n")
                body[0] = pad + "- " + body[0][indent + 2:]
                out.extend(body)
            else:
                out.append(f"{pad}- {_scalar(item)}")
    return "\n".join(x for x in out if x is not None)


def _parse_scalar(s: str):
    s = s.strip()
    if s == "" or s in ("null", "~"):
        return None if s else ""
    if s == "true":
        return True
    if s == "false":
        return False
    if s == "{}":
        return {}
    if s.startswith('"'):
        return json.loads(s)
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        parts, cur, q = [], "", None
        for ch in inner:
            if q:
                cur += ch
                if ch == q and not cur.endswith("\\" + q):
                    q = None
            elif ch in "\"'":
                q = ch
                cur += ch
            elif ch == ",":
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        parts.append(cur)
        return [_parse_scalar(p) for p in parts]
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def load_yaml(text: str):
    lines = [ln.rstrip("\r") for ln in (text or "").split("\n")]
    lines = [ln for ln in lines if not ln.lstrip().startswith("#")]
    pos = [0]

    def ind(ln: str) -> int:
        return len(ln) - len(ln.lstrip(" "))

    def skip_blank():
        while pos[0] < len(lines) and not lines[pos[0]].strip():
            pos[0] += 1

    def block(level: int):
        skip_blank()
        if pos[0] >= len(lines):
            return None
        first = lines[pos[0]]
        if first.lstrip().startswith("- ") or first.strip() == "-":
            return seq(ind(first))
        return mapping(ind(first))

    def literal(level: int) -> str:
        buf = []
        while pos[0] < len(lines):
            ln = lines[pos[0]]
            if ln.strip() and ind(ln) <= level:
                break
            buf.append(ln[level + 2:] if ln.strip() else "")
            pos[0] += 1
        while buf and not buf[-1]:
            buf.pop()
        return "\n".join(buf) + "\n"

    def value_after(rest: str, level: int):
        rest = rest.strip()
        if rest in ("|", "|-"):
            return literal(level)
        if rest == "":
            skip_blank()
            if pos[0] < len(lines) and (ind(lines[pos[0]]) > level or lines[pos[0]].lstrip().startswith("- ")) and ind(lines[pos[0]]) >= level:
                if ind(lines[pos[0]]) == level and not lines[pos[0]].lstrip().startswith("- "):
                    return None
                return block(level)
            return None
        return _parse_scalar(rest)

    def mapping(level: int) -> dict:
        out: dict = {}
        while True:
            skip_blank()
            if pos[0] >= len(lines):
                return out
            ln = lines[pos[0]]
            if ind(ln) != level or ln.lstrip().startswith("- "):
                return out
            m = re.match(r"^\s*([^:]+?):(?:\s(.*)|$)", ln)
            if not m:
                pos[0] += 1
                continue
            pos[0] += 1
            out[m.group(1).strip()] = value_after(m.group(2) or "", level)

    def seq(level: int) -> list:
        out: list = []
        while True:
            skip_blank()
            if pos[0] >= len(lines):
                return out
            ln = lines[pos[0]]
            if ind(ln) != level or not (ln.lstrip().startswith("- ") or ln.strip() == "-"):
                return out
            rest = ln.lstrip()[2:]
            if re.match(r"^[^\"'\[{][^:]*:(\s|$)", rest):
                lines[pos[0]] = " " * (level + 2) + rest
                out.append(mapping(level + 2))
            else:
                pos[0] += 1
                out.append(_parse_scalar(rest))

    got = block(0)
    return got if got is not None else {}


# ---------- front matter ----------

def split_fm(text: str) -> tuple[dict, str]:
    t = (text or "").replace("\r\n", "\n")
    if t.startswith("\ufeff"):
        t = t[1:]
    if t.startswith("---\n"):
        end = t.find("\n---\n", 3)
        if end >= 0:
            return (load_yaml(t[4:end]) or {}), t[end + 5:]
        if t.endswith("\n---"):
            return (load_yaml(t[4:-4]) or {}), ""
    return {}, t


def join_fm(meta: dict, body: str) -> str:
    head = dump_yaml(meta) if meta else ""
    return "---\n" + (head + "\n" if head else "") + "---\n" + (body or "")


# ---------- cabinet.notes ----------

def parse_notes(text: str) -> list[dict]:
    """Split on lines exactly '=====', parse each chunk's front matter. A body line exactly '\\=====' means '====='."""
    t = (text or "").replace("\r\n", "\n")
    chunks: list[list[str]] = [[]]
    for line in t.split("\n"):
        if line == NOTE_SEP:
            chunks.append([])
        else:
            chunks[-1].append(line)
    out: list[dict] = []
    for ch in chunks:
        raw = "\n".join(ch).strip("\n")
        if not raw.strip():
            continue
        meta, body = split_fm(raw + "\n")
        body = "\n".join(NOTE_SEP if ln == NOTE_ESC else ln for ln in body.split("\n"))
        note = dict(meta)
        note["body"] = body.strip("\n")
        out.append(note)
    return out


def dump_notes(notes: list[dict]) -> str:
    parts = []
    for n in notes:
        meta = {k: v for k, v in n.items() if k != "body"}
        body = "\n".join(NOTE_ESC if ln == NOTE_SEP else ln for ln in str(n.get("body") or "").split("\n"))
        parts.append(join_fm(meta, body.strip("\n") + "\n"))
    return (NOTE_SEP + "\n").join(parts)


def new_note_id(house: str) -> str:
    return f"n-{house}." + os.urandom(8).hex().upper()


# ---------- package I/O ----------

def is_rosedoc(p: Path) -> bool:
    return p.is_dir() and p.name.lower().endswith(SUFFIX) and (p / MARKER).is_file()


def rosedoc_of(p: Path) -> Path | None:
    """The rosedoc folder that contains p (or is p)."""
    try:
        cur = p.resolve()
    except OSError:
        return None
    for c in (cur, *cur.parents):
        if c.name.lower().endswith(SUFFIX) and (c / MARKER).is_file():
            return c
    return None


def lock_for(folder: Path) -> threading.RLock:
    key = str(folder.resolve()).lower()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{threading.get_ident()}")
    data = text if text.endswith("\n") or not text else text + "\n"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def read_marker(folder: Path) -> dict:
    return load_yaml(_read(folder / MARKER)) or {}


def read_meta(folder: Path) -> dict:
    m = load_yaml(_read(folder / META)) or {}
    return m if isinstance(m, dict) else {}


def write_meta(folder: Path, meta: dict) -> None:
    ordered = {h: meta[h] for h in HOUSES if h in meta}
    ordered.update({k: v for k, v in meta.items() if k not in ordered})
    with lock_for(folder):
        atomic_write(folder / META, dump_yaml(ordered))


def set_house(folder: Path, house: str, section: dict) -> None:
    with lock_for(folder):
        meta = read_meta(folder)
        meta[house] = section
        write_meta(folder, meta)


def read_cu(folder: Path) -> dict:
    c = load_yaml(_read(folder / CU)) or {}
    if not isinstance(c, dict):
        c = {}
    c.setdefault("next", 1)
    c.setdefault("thoughts", [])
    return c


def write_cu(folder: Path, cu: dict) -> None:
    with lock_for(folder):
        atomic_write(folder / CU, dump_yaml(cu))


def read_notes(folder: Path) -> list[dict]:
    return parse_notes(_read(folder / NOTES))


def write_notes(folder: Path, notes: list[dict]) -> None:
    with lock_for(folder):
        atomic_write(folder / NOTES, dump_notes(notes))


def add_note(folder: Path, house: str, title: str, body: str, classification: str = "",
             spawned: list | None = None, date: int | None = None) -> dict:
    note = {"note_id": new_note_id(house), "house": house, "title": title}
    if classification:
        note["classification"] = classification
    note["date"] = int(date if date is not None else time.time())
    if spawned:
        note["spawned"] = list(spawned)
    note["body"] = body
    with lock_for(folder):
        notes = read_notes(folder)
        notes.append(note)
        write_notes(folder, notes)
    return note


def read_page(folder: Path) -> tuple[dict, str]:
    return split_fm(_read(folder / PAGE))


def mint(parent: Path, slug: str, title: str, crate: str, body: str = "") -> Path:
    """Create <slug>.rosedoc/ with all parts. Refuses an existing folder. No environment: anywhere."""
    folder = parent / (slug + SUFFIX)
    if folder.exists():
        raise FileExistsError(str(folder))
    folder.mkdir(parents=True)
    with lock_for(folder):
        atomic_write(folder / MARKER, dump_yaml({"rosedoc": FORMAT, "crate": crate, "title": title,
                                                 "created": int(time.time())}))
        atomic_write(folder / PAGE, join_fm({"title": title}, body or f"# {{{{title}}}}\n"))
        atomic_write(folder / META, "")
        atomic_write(folder / CU, dump_yaml({"next": 1, "thoughts": []}))
        atomic_write(folder / NOTES, "")
    return folder


# ---------- disposable index ----------

def _tag_slugs(text: str) -> list[str]:
    return sorted({m.group(1).lower() for m in re.finditer(r"(?<![\w&])#([A-Za-z][\w-]*)", text or "")})


def scan(roots: list[Path]):
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.rglob("*" + SUFFIX):
            if is_rosedoc(p):
                yield p


def build_index(roots: list[Path], old: dict | None = None) -> dict:
    """crate -> folder, notes, meta rows, tag -> users. Reuses entries whose part mtimes+sizes match."""
    old_docs = (old or {}).get("docs") or {}
    docs: dict[str, dict] = {}
    for folder in scan(roots):
        key = str(folder)
        stamp = []
        for part in (MARKER, PAGE, META, CU, NOTES):
            try:
                st = (folder / part).stat()
                stamp.append((part, st.st_mtime_ns, st.st_size))
            except OSError:
                stamp.append((part, 0, 0))
        prev = old_docs.get(key)
        if prev and prev["stamp"] == stamp:
            docs[key] = prev
            continue
        mk = read_marker(folder)
        fm, body = read_page(folder)
        cu = read_cu(folder)
        notes = read_notes(folder)
        cu_tags = sorted({str(t.get("id") or "").lower() for t in cu.get("thoughts") or [] if isinstance(t, dict) and t.get("id")})  # the thought word is the tag
        docs[key] = {
            "stamp": stamp,
            "folder": key,
            "crate": str(mk.get("crate") or ""),
            "title": str(mk.get("title") or fm.get("title") or folder.name[: -len(SUFFIX)]),
            "meta": read_meta(folder),
            "cu_tags": cu_tags,
            "body_tags": _tag_slugs(body),
            "notes": [{k: v for k, v in n.items() if k != "body"} | {"tags": _tag_slugs(n.get("body") or "")} for n in notes],
        }
    by_crate = {d["crate"]: k for k, d in docs.items() if d["crate"]}
    by_tag: dict[str, list[str]] = {}
    for k, d in docs.items():
        for t in set(d["cu_tags"]) | set(d["body_tags"]) | {t for n in d["notes"] for t in n["tags"]}:
            by_tag.setdefault(t, []).append(k)
    return {"docs": docs, "by_crate": by_crate, "by_tag": by_tag, "built": time.time()}
