"""监听命令（对应 app/watcher.py）。"""

from __future__ import annotations

import argparse
from pathlib import Path

from sodamusic.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_STABLE_SECONDS,
)
from sodamusic.workflow.watcher import run_watcher


def build_parser() -> argparse.ArgumentParser:
    """构造监听命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description=(
            "Watch the local SodaMusic cache and write an exporter selection file "
            "once a matching cached track/quality appears."
        )
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument(
        "--query",
        default="",
        help="Track search terms matched against title, artists, album, and trackId.",
    )
    parser.add_argument("--track-id", default="", help="Restrict matches to a specific indexed trackId.")
    parser.add_argument("--title", default="", help="Restrict matches to title containing this text.")
    parser.add_argument("--artist", default="", help="Restrict matches to artist text containing this text.")
    parser.add_argument("--album", default="", help="Restrict matches to album text containing this text.")
    parser.add_argument("--quality", default="", help="Required cached quality, e.g. lossless.")
    parser.add_argument("--codec", default="", help="Required cached codec, e.g. flac or aac.")
    parser.add_argument("--extension", default="", help="Required cached detected/indexed extension.")
    parser.add_argument(
        "--target",
        default="",
        help="Shortcut for --quality/--codec[/--extension], e.g. lossless/flac.",
    )
    parser.add_argument(
        "--require-indexed",
        action="store_true",
        help="Exit with code 3 if matching tracks do not advertise the requested indexed quality.",
    )
    parser.add_argument(
        "--require-single-track",
        action="store_true",
        help="Exit with code 4 if filters match more than one track.",
    )
    parser.add_argument(
        "--stable-seconds",
        type=float,
        default=DEFAULT_STABLE_SECONDS,
        help="Wait until matching cache file sizes stay unchanged for N seconds. Use 0 to disable.",
    )
    parser.add_argument(
        "--allow-size-mismatch",
        action="store_true",
        help="Allow export even when cache file size differs from the indexed media size.",
    )
    parser.add_argument(
        "--selection-out",
        type=Path,
        required=True,
        help="Write the matching exporter selection file here.",
    )
    parser.add_argument(
        "--selection-format",
        choices=("playable", "mp3", "flac", "original"),
        default="playable",
        help="Export format to write into the selection file.",
    )
    parser.add_argument(
        "--export-when-found",
        action="store_true",
        help="Run the local exporter immediately after a matching cache file is found.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Exporter output directory when --export-when-found is used.",
    )
    parser.add_argument(
        "--default-format",
        choices=("playable", "mp3", "flac", "original"),
        default="playable",
        help="Exporter default format when a selection item does not specify one.",
    )
    parser.add_argument(
        "--mp3-bitrate",
        type=int,
        default=192,
        help="Exporter MP3 bitrate in kbps when MP3 output is requested.",
    )
    parser.add_argument(
        "--device-node",
        type=Path,
        help="Path to SodaMusic's device.node for cached spade decoding.",
    )
    parser.add_argument(
        "--raw-key",
        default="",
        help="Advanced: fixed 16-byte AES key as 32 hex characters for local cache decryption.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Pass --overwrite to the exporter when --export-when-found is used.",
    )
    parser.add_argument(
        "--verify-audio",
        action="store_true",
        help="Pass --verify-audio to the exporter when --export-when-found is used.",
    )
    parser.add_argument(
        "--require-output-match",
        action="store_true",
        help="Pass --require-output-match to the exporter when --export-when-found is used.",
    )
    parser.add_argument(
        "--export-dry-run",
        action="store_true",
        help="Pass --dry-run to the exporter when --export-when-found is used.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="Seconds between scans while watching.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="Stop after N seconds. Use 0 to wait until interrupted.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Scan once and exit instead of waiting.",
    )
    return parser


def main() -> int:
    """监听主流程。"""
    parser = build_parser()
    args = parser.parse_args()
    if args.mp3_bitrate <= 0:
        parser.error("--mp3-bitrate must be greater than 0")
    if args.stable_seconds < 0:
        parser.error("--stable-seconds must be zero or greater")
    return run_watcher(args)
