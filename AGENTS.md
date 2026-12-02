# AGENTS.md — SodaMusic Cache Dumper

This file is intended for AI coding agents working on the SodaMusic Cache Dumper project. It assumes no prior knowledge of the project.

## Project overview

SodaMusic Cache Dumper is a read-only exporter for the 汽水音乐 (SodaMusic) macOS local cache directory `LunaCacheV2`. The project parses SodaMusic's local `entries.db` index, identifies cached `.bin` media payloads, decrypts CENC-protected MP4/M4A cache files offline using SodaMusic's own native `device.node` helper, and writes playable audio files with recovered metadata, cover art, and lyrics.

Important constraints:

- The tool is read-only with respect to the cache directory. It never modifies `LunaCacheV2`.
- It only exports media already present in the local cache. It does not call SodaMusic media APIs, sign requests, or download remote files.
- Offline CENC decryption requires SodaMusic's local `device.node` and a working `node` executable.

Default macOS cache path:

```text
/Users/<user>/Library/Application Support/SodaMusic/LunaCacheV2
```

Default output path:

```text
/Users/<user>/Music/SodaMusic Export
```

## Technology stack

- **Language:** Python 3 (tested with `python3`)
- **Web UI:** Vue 3 + Vite static build, Tailwind CSS v4, Phosphor Icons
- **Frontend build:** Source lives in `vuecode/`; `npm run build` emits directly into `dist/`, which the Python HTTP server serves
- **HTTP server:** `http.server.ThreadingHTTPServer` with a custom `BaseHTTPRequestHandler`
- **Crypto:** `pycryptodome` for AES-CTR CENC decryption
- **Metadata:** `mutagen` for embedding tags, cover art, and lyrics
- **External tools:**
  - `node` — required to load SodaMusic `device.node` for `spade` decoding
  - `ffmpeg` / `ffprobe` — required for MP3/FLAC export and strict output matching; optional otherwise
  - macOS `afconvert` — fallback audio decoder verification
  - macOS `osascript` / `swiftc` — used by the optional playback recorder
- **Recorder fallback:** `app/capture_audio.swift` uses `ScreenCaptureKit` to capture SodaMusic app audio

## Project structure

```text
soda-music-cache-dumper/
  dev.sh                     Dev helper: install / build / run / check / clean
  requirements.txt           Python dependencies: pycryptodome, mutagen
  app/                       Python entry scripts + core package
    exporter.py              CLI entry: export cache audio (thin wrapper)
    analyzer.py              CLI entry: analyze cache/index (thin wrapper)
    target.py                CLI entry: one-command target workflow (thin wrapper)
    watcher.py               CLI entry: wait for target cache (thin wrapper)
    batch_target.py          CLI entry: batch targets (thin wrapper)
    web_server.py            CLI entry: local web UI (thin wrapper)
    launcher.py              CLI entry: dependency check + start web UI (thin wrapper)
    recorder.py              CLI entry: macOS fallback recorder (thin wrapper)
    capture_audio.swift      ScreenCaptureKit recorder source
    sodamusic/               Core package (all business logic lives here)
      config.py              Paths, defaults, shared constants
      utils.py               Text/path helpers, tool resolution
      dependencies.py        Dependency check/install helpers
      spade.py               Locate device.node and decode spade keys
      launcher.py            Launcher implementation
      cache/                 entries.db parsing (msgpackr) and source matching
      mp4/                   MP4 box parsing, CENC decryption, encryption summary
      media/                 Sniffing, ffprobe output probing, transcoding
      metadata/              Lyrics, cover download, mutagen tagging
      export/                Export pipeline, manifest, selection files
      analyze/               Matching rules, analysis report, report outputs
      workflow/              watcher / target / batch workflows
      web/                   HTTP server, request payloads, preflight, jobs
      recording/             macOS ScreenCaptureKit recorder
      cli/                   argparse definitions + command main() functions
  vuecode/                   Vue 3 + Vite frontend source
    src/App.vue              Dashboard page assembly
    src/components/          UI primitives and dashboard sections
    src/composables/         Polling/state composables
    src/lib/                 API client, formatting, constants
    src/stores/              Shared export config store
    vite.config.ts           Build config; outputs straight into dist
    package.json             Node.js dependencies and build scripts
  dist/                      Built frontend output (served by Python server)
    index.html
    assets/                  Hashed Vue bundles (served under /static/)
```

## Module divisions

Entry scripts in `app/*.py` are thin wrappers: they add `app` to
`sys.path` and call the matching `sodamusic.cli.*` `main()`. Keep them thin.

### Core export logic

`sodamusic/export/pipeline.py` (with its collaborators) is the source of truth:

- `sodamusic.cache.msgpackr.MsgpackrReader` — custom MessagePack reader for the msgpackr record-extension marker `\xd4\x72` used in `entries.db`
- `sodamusic.cache.records.parse_entries()` — scans `entries.db`, collects media records and `type=track` metadata records, and attaches metadata by `trackId`
- `sodamusic.cache.sources.source_candidate()` / `source_rows()` — matches records to local `.bin` payloads and ranks candidates by size/quality
- `sodamusic.media.sniff.sniff_extension()` — detects `flac`, `mp3`, `m4a`, `mp4` from file headers
- `sodamusic.mp4.boxes` — MP4 box parsing for CENC (`stsz`, `stsc`, `stco`, `co64`, `senc`, `tenc`, `sinf/frma`)
- `sodamusic.mp4.cenc.decrypt_cenc_mp4()` — AES-CTR decryption and restoration of original sample format
- `sodamusic.spade.decode_spade()` / `decode_spades()` — calls SodaMusic `device.node` via `node` to derive AES keys
- `sodamusic.media.transcode` / `media.probe` — ffmpeg/afconvert integration and output probing
- `sodamusic.metadata.tags.write_*_metadata()` — mutagen-based tagging with cover/lyrics
- `sodamusic.export.pipeline.export_records()` / `sodamusic.export.manifest.write_manifests()` — orchestrates export and writes `manifest.json`/`manifest.csv`

### Analysis and target workflows

- `sodamusic.analyze.report.analyze_records()` inspects cache/index state without exporting; `sodamusic.analyze.outputs` writes JSON/CSV reports, selection files, batch-target lists, and watcher command suggestions.
- `sodamusic.workflow.target` resolves a single target (e.g., `lossless/flac`), optionally waits for it to appear in the index/cache, then launches the watcher/exporter.
- `sodamusic.workflow.watcher` polls `entries.db` until a target track/quality is cached and stable, writes a selection JSON, and optionally runs the exporter.
- `sodamusic.workflow.batch` runs the target workflow for many tracks from JSON/JSONL/CSV input and writes a batch manifest.

### Web UI and launcher

- `web_server.py` binds to `127.0.0.1:8765` by default, serves the built frontend from `dist/`, exposes JSON endpoints, and shells out to the exporter/target scripts as background jobs. It serves `/static/` and `/_next/` assets and falls back unknown paths to `index.html` for SPA behavior.
- `launcher.py` checks/installs dependencies, starts the web server, waits until `/api/preflight-status` reports readiness, and opens the browser. It reuses an already-running service on the same port.
- `dependencies.py` checks for Python packages (`pycryptodome`, `mutagen`) and external tools (`node`, `ffmpeg`). On macOS with Homebrew, it can auto-install missing packages.

### Recorder fallback

- `recorder.py` and `capture_audio.swift` provide a macOS-only fallback that records SodaMusic app audio via `ScreenCaptureKit`. This is independent of the cache export flow.

## Build and test commands

Install Python dependencies manually:

```bash
python3 -m pip install -r requirements.txt
```

There is currently no automated test suite in the repository (`tests/` was removed). When adding one, prefer `unittest` with `tempfile.TemporaryDirectory()` and `unittest.mock.patch`, mocking external binaries (`node`, `ffmpeg`, `afconvert`, `swiftc`) and network calls.

Build the frontend (requires Node.js):

```bash
cd vuecode
npm install
npm run build
```

`npm run build` runs `vue-tsc` then `vite build`, which emits directly into `dist/`. `npm run dev` starts a Vite dev server on `/static/` with `/api` proxied to `127.0.0.1:8765`.

Common dev tasks can also go through `./dev.sh`:

```bash
./dev.sh install   # pip install -r requirements.txt
././dev.sh build     # build frontend into dist
././dev.sh run       # start the web UI (launcher.py)
././dev.sh web       # build frontend, then start the web UI
././dev.sh check     # compileall + `--help` smoke test for every entry script
././dev.sh clean     # remove __pycache__ and dist
```

Start the web UI through the launcher:

```bash
python3 app/launcher.py
```

Override the default port:

```bash
SODAMUSIC_EXPORT_PORT=8876 python3 app/launcher.py
```

Start the web server directly (no automatic dependency installation):

```bash
python3 app/web_server.py
```

Then open:

```text
http://127.0.0.1:8765
```

## Common CLI usage

Analyze the local cache without exporting:

```bash
python3 app/analyzer.py \
  --json-out /tmp/sodamusic-cache-analysis.json \
  --csv-out /tmp/sodamusic-cache-analysis.csv
```

Export all playable cached files:

```bash
python3 app/exporter.py
```

Dry run:

```bash
python3 app/exporter.py --dry-run
```

Export as MP3 or native FLAC:

```bash
python3 app/exporter.py --format mp3
python3 app/exporter.py --format flac --require-output-match
```

Target one song/quality:

```bash
python3 app/target.py \
  --query "零几年听的情歌" \
  --artist "GG啵！" \
  --target lossless/flac \
  --wait-index \
  --output-dir "/Users/<user>/Music/SodaMusic Export"
```

## Code style guidelines

- **Python version:** Use Python 3 type hints and `from __future__ import annotations` at the top of each module.
- **Imports:** Standard library first, then third-party, then project modules.
- **Naming:**
  - Modules: `snake_case.py`
  - Functions/variables: `snake_case`
  - Classes/dataclasses: `PascalCase`
  - Constants: `SCREAMING_SNAKE_CASE`
- **Path handling:** Use `pathlib.Path` rather than string paths.
- **Error handling:**
  - CLI entry points use `raise SystemExit("...")` for fatal input errors.
  - Many helpers return `(success: bool, error: str)` tuples rather than raising.
  - Export errors are captured in `skipped_reason` / `metadata_error` fields instead of crashing the batch.
- **Logging:** The project does not use the `logging` module. User-facing output is via `print(..., flush=True)`, often in Chinese for launcher/web/target scripts. Keep this convention; do not introduce `logging` unless explicitly requested.
- **Subprocess:** Prefer `subprocess.run(..., check=False)` and inspect return codes.
- **CSV output:** Write UTF-8 with BOM (`utf-8-sig`) for Excel compatibility.
- **JSON output:** Use `ensure_ascii=False` for Chinese metadata.
- **Web UI:** Vue 3 + Vite (source in `vuecode/`), Tailwind CSS v4, Phosphor Icons. The Python server serves the built output in `dist/`.
- **Module layout:** entry scripts live in `app/` and only forward to `sodamusic.cli.*`; all logic lives in the `app/sodamusic/` package and imports by absolute package path (`from sodamusic.x import y`). When adding a CLI flag, update both `sodamusic/cli/*_cmd.py` and the matching validators/builders in `sodamusic/web/payload.py`.

## Security considerations

- **Read-only cache access:** Never write to `LunaCacheV2`. All output goes to a user-specified output directory.
- **Local-only decryption:** The tool loads SodaMusic's own `device.node` locally via `node`. It does not ship or redistribute that binary. The `device.node` path is resolved from the installed SodaMusic app bundle.
- **No network media downloads:** The project does not implement SodaMusic server authentication, URL signing, or remote media fetching. Cover art downloads use a short timeout and limited retries; do not broaden this behavior.
- **Local web server:** `web_server.py` binds to `127.0.0.1` by default. Do not change this to `0.0.0.0` without explicit user request.
- **Subprocess boundaries:** The web server builds CLI commands and runs them in subprocesses. Validate all user input on the server before passing it to shell commands; the existing validators in `web_server.py` must be kept in sync with CLI options.
- **Temporary files:** Selection files are written to temp space and unlinked after a web job finishes. Ensure this cleanup is preserved.
- **Raw key mode:** `--raw-key` accepts a 32-character hex AES key for diagnostics. This is an advanced option; the default should remain `device.node` key derivation.

## Runtime dependencies

`requirements.txt` (project root):

```text
pycryptodome>=3.20
mutagen>=1.47
```

System tools:

- `node` — required for encrypted cache export
- `ffmpeg` / `ffprobe` — required for MP3/FLAC and strict output matching
- macOS `afconvert` — optional fallback for playable-copy verification
- macOS `osascript` / `swiftc` — optional, for playback recording

On macOS with Homebrew, the launcher can auto-install `node` and `ffmpeg`. Use `--skip-dependency-install` to check without installing.

## Key data formats

### Selection file

A JSON file passed via `--selection-file`:

```json
{
  "items": [
    {"cache_uuid": "<uuid>", "format": "playable"},
    {"cache_uuid": "<uuid>", "format": "flac"}
  ]
}
```

### Batch target file

Accepted as JSON array, JSON object with `items`/`targets`, JSONL, or CSV. Example:

```json
{
  "items": [
    {"query": "...", "artist": "...", "target": "lossless/flac"},
    {"trackId": "...", "target": "highest/aac"}
  ]
}
```

### Manifest

The exporter writes `manifest.json` and `manifest.csv` (UTF-8-BOM) in the output directory. Each row records source/output paths, track metadata, quality, cache UUID, encryption flags, CENC diagnostics, output probe results, embedded cover/lyrics status, and any skip reason.

## Deployment process

There is no compiled build or package step. Deployment is:

1. Ensure Python 3 is available.
2. Install `requirements.txt`.
3. Install `node` (required) and `ffmpeg` (for MP3/FLAC).
4. Run the launcher or web server directly.

## Notes for agents

- Do not introduce new build tools, bundlers, or frontend frameworks for the web UI unless explicitly requested.
- Keep business logic in the CLI scripts; the web server should remain a thin wrapper that validates input and shells out.
- When adding CLI flags, mirror them in `web_server.py` validators and command builders.
- Preserve the read-only cache invariant and the local-only operation model.
