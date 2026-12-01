"""分析命令（对应 app/analyzer.py）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sodamusic.analyze.matching import TrackFilter, normalized, parse_target_label
from sodamusic.analyze.outputs import (
    batch_target_items,
    print_summary,
    print_track_matches,
    print_watcher_command,
    selection_items_for_cached_quality,
    write_batch_target_file,
    write_csv_report,
    write_selection_file,
)
from sodamusic.analyze.report import analyze_records, filter_report
from sodamusic.cache.records import parse_entries
from sodamusic.config import DEFAULT_CACHE_DIR


def build_parser() -> argparse.ArgumentParser:
    """构造分析命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description="Analyze local SodaMusic cache/index protocol state."
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--query", default="", help="Search title, artists, album, and trackId.")
    parser.add_argument("--track-id", default="", help="Restrict output to trackId containing this text.")
    parser.add_argument("--title", default="", help="Restrict output to title containing this text.")
    parser.add_argument("--artist", default="", help="Restrict output to artist text containing this text.")
    parser.add_argument("--album", default="", help="Restrict output to album text containing this text.")
    parser.add_argument(
        "--match-limit",
        type=int,
        default=20,
        help="Maximum matching tracks to print in the console summary. Use 0 for all.",
    )
    parser.add_argument("--json-out", type=Path, help="Write full JSON report.")
    parser.add_argument("--csv-out", type=Path, help="Write compact CSV report.")
    parser.add_argument(
        "--selection-out",
        type=Path,
        help="Write an exporter selection file for locally cached files matching the filters.",
    )
    parser.add_argument(
        "--batch-target-out",
        type=Path,
        help="Write a batch target JSON list for app/batch_target.py.",
    )
    parser.add_argument("--quality", default="", help="Filter cached files by quality, e.g. lossless.")
    parser.add_argument("--codec", default="", help="Filter cached files by codec, e.g. flac or aac.")
    parser.add_argument("--extension", default="", help="Filter cached files by detected/indexed extension.")
    parser.add_argument(
        "--target",
        default="",
        help="Shortcut for --quality/--codec[/--extension], e.g. lossless/flac.",
    )
    parser.add_argument(
        "--suggest-watcher",
        action="store_true",
        help="Print a watcher command when the filters match exactly one track and a target quality/codec is supplied.",
    )
    parser.add_argument(
        "--suggest-selection-out",
        type=Path,
        help="Selection file path to put in the suggested watcher command.",
    )
    parser.add_argument(
        "--suggest-output-dir",
        type=Path,
        help="Output directory to put in the suggested watcher command.",
    )
    parser.add_argument(
        "--selection-format",
        choices=("playable", "mp3", "flac", "original"),
        default="playable",
        help="Export format to write into --selection-out.",
    )
    parser.add_argument(
        "--allow-unindexed-batch-targets",
        action="store_true",
        help="Include filtered tracks in --batch-target-out even when --target is not indexed for them.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Analyze at most N parsed entries.")
    return parser


def main() -> int:
    """分析主流程。"""
    args = build_parser().parse_args()

    cache_dir = args.cache_dir.expanduser().resolve()
    entries_db = cache_dir / "entries.db"
    if not entries_db.exists():
        raise SystemExit(f"entries.db not found: {entries_db}")
    records = parse_entries(entries_db)
    if args.limit > 0:
        records = records[: args.limit]
    report = analyze_records(records, cache_dir)
    target_quality, target_codec, target_extension = parse_target_label(args.target)
    quality = normalized(args.quality) or target_quality
    codec = normalized(args.codec) or target_codec
    extension = normalized(args.extension) or target_extension
    track_filter = TrackFilter(
        query=args.query.strip(),
        track_id=args.track_id.strip(),
        title=args.title.strip(),
        artist=args.artist.strip(),
        album=args.album.strip(),
    )
    report = filter_report(report, track_filter)

    print_summary(report)
    if any((track_filter.query, track_filter.track_id, track_filter.title, track_filter.artist, track_filter.album)):
        print_track_matches(report, args.match_limit)
    if args.suggest_watcher:
        print_watcher_command(
            report,
            quality=quality,
            codec=codec,
            extension=extension,
            selection_out=args.suggest_selection_out,
            output_dir=args.suggest_output_dir,
        )
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON report: {args.json_out}")
    if args.csv_out:
        write_csv_report(args.csv_out, report)
        print(f"CSV report: {args.csv_out}")
    if args.selection_out:
        items = selection_items_for_cached_quality(
            report,
            quality=quality,
            codec=codec,
            extension=extension,
            output_format=args.selection_format,
        )
        write_selection_file(args.selection_out, items)
        print(f"Selection items: {len(items)}")
        print(f"Selection file: {args.selection_out}")
    if args.batch_target_out:
        batch_items = batch_target_items(
            report,
            target=args.target.strip(),
            require_indexed=not args.allow_unindexed_batch_targets,
        )
        write_batch_target_file(args.batch_target_out, batch_items)
        print(f"Batch target items: {len(batch_items)}")
        print(f"Batch target file: {args.batch_target_out}")
    return 0
