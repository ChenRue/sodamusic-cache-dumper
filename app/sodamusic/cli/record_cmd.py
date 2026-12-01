"""录音回退命令（对应 app/recorder.py）。"""

from __future__ import annotations

import argparse
from pathlib import Path

from sodamusic.recording.recorder import DEFAULT_BINARY, run_recorder


def build_parser() -> argparse.ArgumentParser:
    """构造录音命令参数解析器。"""
    parser = argparse.ArgumentParser(
        description="Record decoded SodaMusic playback to a normal MP4/AAC file."
    )
    parser.add_argument("--seconds", type=int, required=True, help="Recording duration.")
    parser.add_argument("--title", default="", help="Output filename stem.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path.home() / "Music/SodaMusic Playback Recordings",
    )
    parser.add_argument("--output", type=Path, help="Exact output file path.")
    parser.add_argument(
        "--no-toggle-play",
        action="store_true",
        help="Do not activate SodaMusic and press Space before recording.",
    )
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    return parser


def main() -> int:
    """录音主流程。"""
    parser = build_parser()
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be greater than 0")
    return run_recorder(args)
