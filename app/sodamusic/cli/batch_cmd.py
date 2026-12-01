"""批量目标命令（对应 app/batch_target.py）。"""

from __future__ import annotations

import argparse
from pathlib import Path

from sodamusic.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_STABLE_SECONDS,
)
from sodamusic.workflow.batch import run_batch_cli


def build_parser() -> argparse.ArgumentParser:
    """构造批量目标命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description="Run local SodaMusic target exports from a JSON/JSONL/CSV target list."
    )
    parser.add_argument("target_list", type=Path, help="JSON/JSONL/CSV target list.")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--device-node", type=Path, help="Path to SodaMusic device.node.")
    parser.add_argument("--raw-key", default="", help="Advanced fixed AES key as 32 hex characters.")
    parser.add_argument("--stable-seconds", type=float, default=DEFAULT_STABLE_SECONDS)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--timeout", type=float, default=0.0)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--no-wait-index", action="store_true")
    parser.add_argument("--no-export", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--verify-audio", action="store_true")
    parser.add_argument("--export-dry-run", action="store_true")
    parser.add_argument("--allow-size-mismatch", action="store_true")
    output_match_group = parser.add_mutually_exclusive_group()
    output_match_group.add_argument("--require-output-match", dest="require_output_match", action="store_true", default=None)
    output_match_group.add_argument("--no-require-output-match", dest="require_output_match", action="store_false")
    parser.add_argument("--selection-format", choices=("auto", "playable", "mp3", "flac", "original"), default="auto")
    parser.add_argument("--default-format", choices=("auto", "playable", "mp3", "flac", "original"), default="auto")
    parser.add_argument("--mp3-bitrate", type=int, default=192)
    parser.add_argument("--stop-on-error", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Print per-target commands without running them.")
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Only inspect the local index/cache for each target and write a preflight report.",
    )
    parser.add_argument(
        "--preflight-out",
        type=Path,
        help="Write preflight report JSON here. Defaults to output-dir/batch-preflight.json.",
    )
    parser.add_argument(
        "--batch-manifest",
        type=Path,
        help="Write batch manifest JSON here. Defaults to output-dir/batch-manifest.json.",
    )
    return parser


def main() -> int:
    """批量目标主流程。"""
    args = build_parser().parse_args()
    if args.mp3_bitrate <= 0:
        raise SystemExit("--mp3-bitrate must be greater than 0")
    if args.stable_seconds < 0:
        raise SystemExit("--stable-seconds must be zero or greater")
    if args.interval < 0.5:
        raise SystemExit("--interval must be at least 0.5")
    if args.timeout < 0:
        raise SystemExit("--timeout must be zero or greater")
    return run_batch_cli(args)
