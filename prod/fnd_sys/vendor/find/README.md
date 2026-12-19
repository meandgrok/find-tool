# find: one search engine (shared lib)

Used by the FIND rom (`Maker_CC\FIND`, cc.fnd). Read-only over every source.

| file | what |
| --- | --- |
| `find_engine.py` | `Engine.from_yaml()`; `search(q, params)`, `view(key)`, `threads()`, `devops_search()` (exact DEVOPS) |
| `query.py` | the query language + URL params (AO3-style advanced search) |
| `vocab.py` | what the index actually uses: field names (counts, inferred date/number/text), values, tags, crates, cites, authors ... ranked suggestions |
| `sources.py` | readers: .md .sky .txt .chip pages, `.rosedoc` / `.skydoc` packages, `_shell` codeword locks, walk rules |
| `devops_src.py` | runs the lifted DEVOPS search code over one DEVOPS root |
| `devops_lift.py` | GENERATED: DEVOPS search functions copied verbatim (`tools/lift_devops.py`) |
| `_devops_rosedoc.py` | verbatim copy of DEVOPS `prod\www_sys\rosedoc.py` |
| `sources.yaml` | which roots are searched (`on: false` = listed, not searched; `never:` = never read) |
| `tests/` | `test_find.py`, `test_vocab.py` (unit, temp fixtures) and `parity.py` (DEVOPS parity gate) |

## Parity with DEVOPS

DEVOPS code is not imported or changed. `tools/lift_devops.py <DEVOPS>\prod\www_sys` copies the
search functions verbatim into `devops_lift.py` (header carries a sha256 of the components). After any
DEVOPS search change: re-lift, then run the gate on a scratch copy of DEVOPS:

    python tools\lift_devops.py <DEVOPS root>\prod\www_sys
    python tests\parity.py <scratch copy of the DEVOPS root> --mutate --report parity.json

Level 1: real DEVOPS components vs the lift, every query x limits 8/20/50/100 x locked/unlocked.
Level 2: FIND's merged engine (DEVOPS rows only) vs DEVOPS on DEVOPS's result keys.
`--mutate` writes a probe note in the scratch copy and checks every engine sees it within 1.6 s.

`plain=1` returns the exact DEVOPS answer. Without it, plain words still rank exactly like DEVOPS;
operators (`-word`, `#tag`, `is:` ...) are FIND's additions and only apply when used.

## Packages

`.rosedoc` and `.skydoc` are packages (a folder with `rosedoc.yaml` or `skydoc.yaml`, `file.md` or
`file.sky`, `meta.yaml`, `cu-tags.yaml`, `cabinet.notes`, `notes\*.chip`). A `.sky` becomes a `.skydoc`
when its first cab item is strung (that conversion lives in the cabinet writer, not here; FIND only reads).
Everything else is a plain page.

## Query language

See the docstring at the top of `query.py` (FIND's `?` button shows it).
