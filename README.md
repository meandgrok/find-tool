<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/banner/filefind-banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/banner/filefind-banner-light.png">
  <img alt="fileFIND: One calm search across all your folders and cabinets." src="docs/banner/filefind-banner-light.png" width="100%">
</picture>

# FIND

Version 0.1.3 · [Changes](CHANGELOG.md)

[![Surface System · ROM DECK](https://img.shields.io/badge/Surface%20System-ROM%20DECK-6d28d9?style=flat-square&labelColor=b45309)](https://github.com/meandgrok/rom-deck-surface)

Early-stage production — runs. One local search across your notes, pages, and card collections. Exported in its current working condition.

A Pocket ROM by CC (SKU `cc.fnd`), shared as part of [me & grok](https://github.com/meandgrok).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/filefind-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/filefind-light.png">
  <img alt="fileFIND showing four search results for “morning” across tea notes, letters, and a postcard." src="docs/screenshots/filefind-light.png" width="100%">
</picture>

## What it is

FIND is a small local search app. It builds an index of the folders you point it at and searches all of them at once from one search box. It is read-only: FIND never writes, renames, or deletes anything in the folders it searches.

- **Shared folders.** Inside an updated Rosewood OS, FIND searches the same folders as fileCAB, using the shared folder list. You can add a folder from FIND's source panel. Results show which folder or app they come from. Locked diary content and diary nights in the trash are not searched or shown.
- **Sources.** Each folder FIND searches is a *source*. A source panel lists every source with its state (on, off, missing, or indexing), and you can switch a source on or off from there. Your on/off choices are remembered in FIND's own local state file, never in the source list itself.
- **What it reads.** Markdown, `.sky`, and plain-text pages, `.chip` cards, and `.rosedoc` / `.skydoc` packages (a folder holding a page plus its notes and tags). A package counts as one page, with its notes riding under it. A DEVOPS root (a folder of `~hosts` pages, rosedocs, and codebay banks) can be searched as its own kind of source.
- **Advanced search.** An Advanced panel offers an AO3-style search: match and sort options, include or exclude sources, kinds, tags, and fields, and date or number ranges when a field holds dates or numbers. Its suggestions come from what the index actually uses. Operators can also be typed straight into the box, such as `#tag`, `-word`, `author:name`, `in:source`, `is:chip`, or `-is:note`.
- **Filter chips.** With the Advanced panel closed, every applied filter shows as a chip under the search bar. `×` removes just that one and searches again; `clear all` appears when two or more are active. The address bar always holds the current query, so a search can be bookmarked or shared.
- **Preview.** Picking a result opens a preview with the page text, its details, its notes, and cross-threads to related pages.
- **Keys:** `/` search box · `↑` `↓` pick a result · `Enter` preview · `Esc` close the preview.

## How to run standalone

FIND needs Python 3.10 or newer. It uses only the Python standard library plus a vendored copy of PyYAML, so nothing needs to be installed. Node.js is only needed for the JavaScript tests.

From the repository root:

```
python run-standalone.py
```

This starts the server and opens [http://127.0.0.1:43188/](http://127.0.0.1:43188/) in your browser. Use `python run-standalone.py --no-open` to start it without opening a browser, and press Ctrl+C to stop it. On Windows, `run.bat` does the same thing.

You can also start the server directly:

```
python prod/fnd_sys/server.py
```

The server listens on this computer only.

- `FND_PORT` sets a port other than 43188.
- `FND_HOST` sets a different listen address. The server refuses to listen beyond this computer unless `FIND_LAN_FILE` points at a passphrase file.
- `FIND_SOURCES` points at your own sources list instead of the bundled one.
- `FIND_LIB` points at a specific copy of the search engine library.

## What it searches

Inside an updated Rosewood OS, FIND uses the shared folder list described above. On an earlier version of Rosewood, FIND keeps using the sources described here.

A standalone copy starts out searching the example pages in `samples/`. To search your own folders, edit `prod/fnd_sys/vendor/find/sources.yaml`: each entry has an `id`, a `title`, a `kind` (`folder` or `devops`), and a `root`. A relative `root` is read from that file's folder. Or keep your own list elsewhere and set `FIND_SOURCES` to it.

Your source on/off choices are saved to `prod/fnd_sys/data/sources_state.json`, which is created when you first toggle a source and is ignored by git.

## Shared libraries: Surface and standalone

FIND uses the shared search engine library and the shared skin loader from the Pocket ROM collection it came from.

1. **Search engine.** `FIND_LIB`, then the nearest parent folder that has `.mypi/libs/find` (as when FIND sits inside a Pocket ROM Surface), then the bundled copy in `prod/fnd_sys/vendor/find/`. Inside a Surface, the shared library and its shared `sources.yaml` are used.
2. **Skins.** The Surface's `Maker_CC/ROM_DECK/skins` folder when it is found above FIND, otherwise the bundled copy in `prod/fnd_sys/vendor/skins/`.

FIND never creates a `.mypi/` folder.

## Running inside a ROM desk

Inside the Pocket ROM desk this app came from, FIND opens as a desk-sized window (1100×760) through the desk's window host, or from the FIND button on the ROM Surface. `prod/run-in-deck-host.py` and `rom.manifest` are kept for that setup; they need the desk's window host, which is not part of this repository. On its own, use `run-standalone.py` as above.

## Tests

From `prod/fnd_sys/`:

```
cd prod/fnd_sys
python -m pytest -q tests
node tests/test_md.js
node tests/test_navhist.js
cd vendor/find
python -m pytest -q tests
```

The browser tests use Playwright with Chromium and skip when it is not installed. The DEVOPS parity check in `vendor/find/tests/parity.py` needs a scratch copy of a DEVOPS root.

## Layout

| Path | What it is |
|---|---|
| `run-standalone.py` | starts the server and opens it in the browser |
| `run.bat` | Windows launcher that calls `run-standalone.py` |
| `rom.manifest` | ROM desk manifest (title, window size, port, spawn command) |
| `prod/run-in-deck-host.py` | desk window launcher, for use inside a ROM desk |
| `prod/fnd_sys/server.py` | standard-library server: the page and the JSON API (`/api/search`, `/api/view`, `/api/sources`, `/api/vocab`, `/api/health`, …) |
| `prod/fnd_sys/lan_gate.py` | optional passphrase gate for sharing on a home network |
| `prod/fnd_sys/rom/` | the page: search box, Advanced panel, filter chips, preview |
| `prod/fnd_sys/tests/` | server, API, and browser tests |
| `prod/fnd_sys/vendor/find/` | bundled copy of the shared search engine library, with the standalone sources list |
| `prod/fnd_sys/vendor/cabs/vendor/yaml/` | vendored PyYAML |
| `prod/fnd_sys/vendor/skins/` | bundled copy of the shared skin loader and built-in skins |
| `samples/` | example pages searched by a fresh standalone copy |
| `header.png` | README header banner |

## Current condition

Early-stage production — runs. FIND is shared as-is, in the state it is in now.
