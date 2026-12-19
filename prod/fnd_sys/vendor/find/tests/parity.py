"""Parity gate: the lifted DEVOPS search must answer exactly like DEVOPS.

    python tests/parity.py <DEVOPS root, a SCRATCH COPY> [--report out.json] [--mutate]

Level 1  DEVOPS's own components (exec'd like its server.py does) vs devops_lift.py: search_run JSON
         (minus the ms timer) for every query x limits (8, 20, 50, 100) x unlock sets (none, all rooms),
         plus the sigil / slug helpers on every token found.
Level 2  FIND's merged engine with only DEVOPS rows (Engine(devops_only=True)) vs DEVOPS, item for item
         on the DEVOPS keys, for every query that uses no FIND operators.
--mutate writes one note INTO THE SCRATCH COPY and checks both engines see it within 1.6 s.
Exit code 0 only when every comparison matched.
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import devops_src  # noqa: E402
import find_engine  # noqa: E402
import query as fq  # noqa: E402

PARTS = ['core', 'rosedoc_wire', 'sky_wire', 'util_io', 'shells_render', 'cabinets', 'cu', 'notes_blotter',
         'lookups', 'dictionary', 'readme_mira', 'routes_http', 'boot']
WORD_RE = re.compile(r"[^\W_][\w'\-]{1,}", re.U)


def load_devops(root: Path) -> dict:
    www = root / "prod" / "www_sys"
    if str(www) not in sys.path:
        sys.path.insert(0, str(www))
    import types
    mod = types.ModuleType("devops_reference")
    mod.__file__ = str(www / "server.py")
    sys.modules["devops_reference"] = mod  # dataclasses look their module up here
    ns = mod.__dict__
    for part in PARTS:
        f = www / "components" / (part + ".py")
        exec(compile(f.read_text(encoding="utf-8"), str(f), "exec", dont_inherit=True), ns)
    return ns


def make_queries(rows: list[dict], n_target: int = 2000, seed: int = 7) -> list[str]:
    rnd = random.Random(seed)
    qs: list[str] = ["", " ", "a", "zzqqxx-no-such-word", "\u00e9t\u00e9", "ROSE", "the", '"', '""', '"unclosed',
                     " ".join(["w%d" % i for i in range(14)]), "-", "--", "#", "^", "$", "?", "*", "crate.",
                     "\u2014", "\u00b7", "note:", "oix.", "/", "\\"]
    titles = [r["title"] for r in rows if r.get("title")]
    df: Counter = Counter()
    bodies = []
    for r in rows:
        toks = WORD_RE.findall(r.get("body") or "")
        bodies.append(toks)
        df.update(set(t.lower() for t in toks))
    common = [w for w, _ in df.most_common(300)]
    rare = [w for w, c in df.items() if c <= 2]
    rnd.shuffle(rare)
    sig = set()
    for r in rows:
        for m in re.finditer(r"[#^$][A-Za-z0-9][\w./:-]*", r.get("body") or ""):
            sig.add(m.group(0).rstrip(".,;:"))
    crates = sorted({r["crate"] for r in rows if r.get("crate")})
    hosts = sorted({r["host"] for r in rows})
    addrs = [r["address"] for r in rows]
    qs += titles[:400]
    qs += [t.upper() for t in titles[:60]] + [t.lower()[:max(3, len(t) // 2)] for t in titles[:120]]
    qs += common + rare[:300]
    qs += sorted(sig)[:200]
    qs += crates[:60] + [c[6:14] for c in crates[:30]]
    qs += hosts + rnd.sample(addrs, min(80, len(addrs)))
    for toks in rnd.sample(bodies, min(250, len(bodies))):
        if len(toks) >= 3:
            i = rnd.randrange(0, len(toks) - 2)
            qs.append('"' + " ".join(toks[i:i + 2]) + '"')
            qs.append(" ".join(toks[i:i + 3]))
    seen, out = set(), []
    for q in qs:
        if q not in seen:
            seen.add(q)
            out.append(q)
    tries = 0
    while len(out) < n_target and common and tries < n_target * 20:  # fill with unique mixes
        tries += 1
        pick = rnd.randrange(4)
        if pick == 0 and len(common) > 1:
            q = " ".join(rnd.sample(common, 2))
        elif pick == 1 and rare:
            q = rnd.choice(common) + " " + rnd.choice(rare)
        elif pick == 2 and titles:
            q = rnd.choice(titles).lower().split(" ")[0] + " " + rnd.choice(common)
        else:
            toks = rnd.choice(bodies) or [rnd.choice(common)]
            i = rnd.randrange(0, len(toks))
            q = " ".join(toks[i:i + rnd.randint(1, 4)])
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out[: max(n_target, 2000)]


def strip_ms(res: dict) -> dict:
    res = dict(res)
    res.pop("ms", None)
    return res


def l2_view(res: dict) -> dict:
    return {"terms": res.get("terms"), "total": res.get("total"),
            "items": [{k: it.get(k) for k in find_engine.DEVOPS_KEYS} for it in res.get("items") or []]}


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    root = Path(args[0])
    report = args[args.index("--report") + 1] if "--report" in args else ""
    t0 = time.time()
    ref = load_devops(root)
    lift = devops_src.Devops(root)
    idx = lift.index()
    rows = [r for r in idx.get("rows") or []]
    locks = idx.get("locks") or {}
    all_tokens = {lift.ns["cw_token"](h, f, cw) for (h, f), cw in locks.items()}
    queries = make_queries(rows)
    eng = find_engine.Engine([find_engine.Source("devops", "devops", str(root))], devops_only=True)
    fails: list[dict] = []
    n1 = n2 = skipped2 = 0
    for q in queries:
        for unlocked in (set(), all_tokens):
            for lim in (8, 20, 50, 100):
                a = strip_ms(ref["search_run"](q, lim, unlocked))
                b = strip_ms(lift.search_run(q, lim, unlocked))
                n1 += 1
                if a != b:
                    fails.append({"level": 1, "q": q, "limit": lim, "unlocked": bool(unlocked),
                                  "devops_total": a.get("total"), "lift_total": b.get("total")})
        spec = fq.parse(q)
        if spec.get("advanced"):
            skipped2 += 1
            continue
        for unlocked in (set(), all_tokens):
            a = l2_view(ref["search_run"](q, 50, unlocked))
            b = l2_view(eng.search(q, {}, 50, unlocked))
            n2 += 1
            if a != b:
                fails.append({"level": 2, "q": q, "unlocked": bool(unlocked), "devops_total": a.get("total"),
                              "find_total": b.get("total")})
    # helpers on every sigil token seen
    toks = set()
    for r in rows:
        toks.update(re.findall(r"[#^$]?[A-Za-z0-9][\w./:*-]*", r.get("body") or "")[:200])
    nh = 0
    for t in sorted(toks):
        for fn in ("tag_slug", "chip_codes_from_blob", "cb_norm", "chip_code_norm", "norm_crate", "en_slug"):
            nh += 1
            if ref[fn](t) != lift.ns[fn](t):
                fails.append({"level": "helper", "fn": fn, "token": t})
    mut = None
    if "--mutate" in args:
        hosts = [h for h in lift.ns["_search_hosts"]()]
        if hosts:
            note = hosts[0].root / "zz-find-parity-probe.md"
            note.write_text("---\ntitle: find parity probe\n---\nqqfindprobe zebra\n", encoding="utf-8")
            time.sleep(1.6)
            a = ref["search_run"]("qqfindprobe", 5, set())
            b = lift.search_run("qqfindprobe", 5, set())
            c = eng.search("qqfindprobe", {}, 5)
            mut = {"devops": a["total"], "lift": b["total"], "find": c["total"]}
            note.unlink()
            if not (a["total"] == b["total"] == c["total"] == 1):
                fails.append({"level": "mutate", **mut})
    out = {"root": str(root), "rows": len(rows), "locks": len(locks), "queries": len(queries),
           "level1_compares": n1, "level2_compares": n2, "level2_skipped_operator_queries": skipped2,
           "helper_compares": nh, "mutate": mut, "fails": len(fails), "fail_samples": fails[:40],
           "seconds": round(time.time() - t0, 1)}
    print(json.dumps({k: v for k, v in out.items() if k != "fail_samples"}, indent=1))
    for f in fails[:15]:
        print("FAIL", json.dumps(f, ensure_ascii=False)[:300])
    if report:
        Path(report).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
