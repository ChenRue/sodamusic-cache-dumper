"""单曲目标命令（对应 app/target.py）。"""

from __future__ import annotations

import argparse
from pathlib import Path

from sodamusic.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_STABLE_SECONDS,
)
from sodamusic.workflow.target import run_target


def build_parser() -> argparse.ArgumentParser:
    """构造单曲目标命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description=(
            "Search one target in the local SodaMusic index, wait for the requested "
            "local cache quality, then optionally export it."
        )
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--selection-out", type=Path, help="Selection JSON path. Defaults to a temp file.")
    parser.add_argument("--query", default="", help="Search title, artists, album, and trackId.")
    parser.add_argument("--track-id", default="", help="Restrict to one indexed trackId.")
    parser.add_argument("--title", default="", help="Restrict title text.")
    parser.add_argument("--artist", default="", help="Restrict artist text.")
    parser.add_argument("--album", default="", help="Restrict album text.")
    parser.add_argument("--target", required=True, help="Target quality/codec[/extension], e.g. lossless/flac.")
    parser.add_argument("--quality", default="", help="Override target quality.")
    parser.add_argument("--codec", default="", help="Override target codec.")
    parser.add_argument("--extension", default="", help="Override target extension.")
    parser.add_argument(
        "--selection-format",
        choices=("auto", "playable", "mp3", "flac", "original"),
        default="auto",
        help=(
            "Per-item export format written into the selection file. "
            "auto maps target flac/mp3 codecs to native output."
        ),
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Only wait and write the selection file; do not run the exporter.",
    )
    parser.add_argument("--stable-seconds", type=float, default=DEFAULT_STABLE_SECONDS)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--timeout", type=float, default=0.0)
    parser.add_argument("--once", action="store_true", help="Analyze/watch once and exit if cache is not ready.")
    parser.add_argument(
        "--wait-index",
        action="store_true",
        help="Keep scanning until the target track and requested quality appear in the local index.",
    )
    parser.add_argument("--allow-size-mismatch", action="store_true")
    parser.add_argument("--default-format", choices=("auto", "playable", "mp3", "flac", "original"), default="auto")
    parser.add_argument("--mp3-bitrate", type=int, default=192)
    parser.add_argument("--device-node", type=Path, help="Path to SodaMusic device.node.")
    parser.add_argument("--raw-key", default="", help="Advanced fixed AES key as 32 hex characters.")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--verify-audio", action="store_true")
    output_match_group = parser.add_mutually_exclusive_group()
    output_match_group.add_argument(
        "--require-output-match",
        dest="require_output_match",
        action="store_true",
        default=None,
        help="Fail the export if the probed output container/codec does not match the requested format.",
    )
    output_match_group.add_argument(
        "--no-require-output-match",
        dest="require_output_match",
        action="store_false",
        help="Do not automatically require output container/codec matching for target MP3/FLAC exports.",
    )
    parser.add_argument("--export-dry-run", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Print the watcher/export command without running it.")
    parser.add_argument("--list-matches", action="store_true", help="Print matching local-index rows before acting.")
    return parser


def main() -> int:
    """单曲目标主流程。"""
    args = build_parser().parse_args()
    if args.mp3_bitrate <= 0:
        raise SystemExit("--mp3-bitrate must be greater than 0")
    if args.stable_seconds < 0:
        raise SystemExit("--stable-seconds must be zero or greater")
    return run_target(args)
