"""导出命令（对应 app/exporter.py）。"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from sodamusic.cache.records import parse_entries
from sodamusic.cache.sources import build_size_index
from sodamusic.config import DEFAULT_CACHE_DIR, DEFAULT_MP3_BITRATE_KBPS
from sodamusic.dependencies import ensure_tool_path
from sodamusic.export.manifest import write_manifests
from sodamusic.export.pipeline import export_records
from sodamusic.export.selection import (
    load_selection_file,
    prepare_decoded_spades,
    selected_records,
)
from sodamusic.media.transcode import find_mp3_transcoder
from sodamusic.spade import default_device_node_path, resolve_device_node_path


def build_parser() -> argparse.ArgumentParser:
    """构造导出命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description="Export playable SodaMusic LunaCacheV2 cache audio with recovered names."
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path.home() / "Music/SodaMusic Export",
    )
    parser.add_argument("--dry-run", action="store_true", help="Only write manifests.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite matching output names.")
    parser.add_argument("--limit", type=int, default=0, help="Export at most N records.")
    parser.add_argument(
        "--selection-file",
        type=Path,
        help="JSON file with selected cache_uuid values and per-item export formats.",
    )
    parser.add_argument(
        "--format",
        choices=("playable", "mp3", "flac", "original"),
        default="playable",
        help=(
            "playable writes audio-friendly files; mp3/flac transcode "
            "decodable audio; original copies cache media even when it may not play."
        ),
    )
    parser.add_argument(
        "--mp3-bitrate",
        type=int,
        default=DEFAULT_MP3_BITRATE_KBPS,
        help="MP3 bitrate in kbps when --format mp3 is used.",
    )
    parser.add_argument(
        "--device-node",
        type=Path,
        default=default_device_node_path(),
        help="Path to SodaMusic's device.node used to decode cached spade keys.",
    )
    parser.add_argument(
        "--raw-key",
        default="",
        help=(
            "Advanced: fixed 16-byte AES key as 32 hex characters. "
            "Normally leave this empty and use --device-node."
        ),
    )
    parser.add_argument(
        "--verify-audio",
        action="store_true",
        help="Run a decoder check for each exported playable file. Slower but stricter.",
    )
    parser.add_argument(
        "--require-output-match",
        action="store_true",
        help="Skip exported files whose probed container/codec does not match the requested format.",
    )
    parser.add_argument(
        "--allow-size-mismatch",
        action="store_true",
        help="Allow export when cache file size differs from the indexed media size.",
    )
    parser.add_argument(
        "--progress",
        action="store_true",
        help="Print one progress line per parsed cache record.",
    )
    return parser


def main() -> int:
    """导出主流程。"""
    parser = build_parser()
    args = parser.parse_args()
    ensure_tool_path()
    if args.mp3_bitrate <= 0:
        parser.error("--mp3-bitrate must be greater than 0")
    raw_key = args.raw_key.strip().lower()
    if raw_key and not re.fullmatch(r"[0-9a-f]{32}", raw_key):
        parser.error("--raw-key must be 32 hexadecimal characters")

    cache_dir = args.cache_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    entries_db = cache_dir / "entries.db"
    device_node = resolve_device_node_path(args.device_node).resolve()
    if not device_node.exists():
        device_node = None

    if not entries_db.exists():
        raise SystemExit(f"entries.db not found: {entries_db}")

    records = parse_entries(entries_db)
    if args.limit > 0:
        records = records[: args.limit]

    selection_items = None
    if args.selection_file:
        try:
            selection_items = load_selection_file(args.selection_file.expanduser().resolve())
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

    size_index = build_size_index(cache_dir)
    selected, missing_cache_uuids = selected_records(
        records, selection_items, cache_dir, size_index
    )
    if missing_cache_uuids:
        missing = ", ".join(missing_cache_uuids[:10])
        suffix = "" if len(missing_cache_uuids) <= 10 else f" (+{len(missing_cache_uuids) - 10} more)"
        raise SystemExit(f"selection file references unknown cache_uuid values: {missing}{suffix}")

    output_formats = {selected_format or args.format for _, selected_format, _ in selected}
    transcoding_formats = {"mp3", "flac"}
    mp3_transcoder = find_mp3_transcoder() if output_formats & transcoding_formats else None
    if args.progress:
        print(f"Preparing records: {len(selected)}", flush=True)

    decoded_spades = prepare_decoded_spades(
        [(record, cache_uuid) for record, _, cache_uuid in selected],
        cache_dir,
        output_formats=output_formats,
        raw_key=raw_key,
        device_node=device_node,
        progress=args.progress,
    )

    rows = export_records(
        selected,
        cache_dir,
        output_dir,
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        default_format=args.format,
        mp3_bitrate_kbps=args.mp3_bitrate,
        mp3_transcoder=mp3_transcoder,
        device_node=device_node,
        fixed_key_hex=raw_key or None,
        decoded_spades=decoded_spades,
        verify_audio=args.verify_audio,
        allow_size_mismatch=args.allow_size_mismatch,
        require_output_match=args.require_output_match,
        progress=args.progress,
    )
    write_manifests(output_dir, rows, args.dry_run)

    copied = sum(1 for row in rows if row.copied)
    decrypted = sum(1 for row in rows if row.decrypted)
    missing = sum(1 for row in rows if row.skipped_reason == "cache file missing")
    encrypted = sum(1 for row in rows if row.encrypted)
    skipped = sum(1 for row in rows if row.skipped_reason and row.skipped_reason != "dry run")
    print(f"Parsed records: {len(records)}")
    print(f"Exported files: {copied}")
    print(f"Offline decrypted files: {decrypted}")
    print(f"Missing cache files: {missing}")
    print(f"Encrypted media files: {encrypted}")
    print(f"Skipped files: {skipped}")
    if output_formats & transcoding_formats:
        print(f"Audio transcoder: {mp3_transcoder or 'not found'}")
    if output_formats - {"original"} and raw_key:
        print("CENC key source: raw key")
    if output_formats - {"original"}:
        print(f"SodaMusic device.node: {device_node or 'not found'}")
    print(f"Output directory: {output_dir}")
    if args.dry_run:
        print("Dry run: no audio files were copied.")
    return 0
