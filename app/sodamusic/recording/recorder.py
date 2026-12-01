"""把汽水音乐当前播放的声音录成普通 MP4/AAC 文件。

这是 CENC 加密缓存的兜底路径：由官方客户端完成授权播放，本工具只录制系统输出的音频。
仅支持 macOS，依赖 swiftc 编译 ScreenCaptureKit 录制器。
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from pathlib import Path

from sodamusic.config import CAPTURE_SWIFT_SOURCE


DEFAULT_BINARY = Path("/tmp/capture_audio")


def run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """执行命令并按需检查返回码。"""
    return subprocess.run(command, check=check, capture_output=True, text=True)


def safe_filename(value: str, fallback: str = "sodamusic-recording") -> str:
    """清洗录音输出文件名。"""
    value = re.sub(r"[\\/:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value or fallback


def compile_recorder(binary: Path) -> None:
    """用 swiftc 编译录制器（每次运行前重新编译，保证与源码一致）。"""
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise SystemExit("swiftc not found; install Xcode Command Line Tools")
    command = [
        swiftc,
        "-framework",
        "ScreenCaptureKit",
        "-framework",
        "AVFoundation",
        "-framework",
        "AppKit",
        str(CAPTURE_SWIFT_SOURCE),
        "-o",
        str(binary),
    ]
    result = run(command, check=False)
    if result.returncode != 0:
        raise SystemExit(result.stderr or result.stdout)


def activate_and_toggle_play() -> None:
    """激活汽水音乐并按空格开始播放。"""
    script = """
tell application "汽水音乐" to activate
delay 0.8
tell application "System Events" to tell process "汽水音乐" to set frontmost to true
delay 0.3
tell application "System Events" to keystroke space
"""
    result = run(["osascript", "-e", script], check=False)
    if result.returncode != 0:
        raise SystemExit(result.stderr or result.stdout)


def afinfo(path: Path) -> str:
    """读取录音文件信息（macOS afinfo）。"""
    tool = shutil.which("afinfo")
    if not tool:
        return ""
    result = run([tool, str(path)], check=False)
    if result.returncode != 0:
        raise SystemExit(result.stderr or result.stdout)
    return result.stdout


def run_recorder(args: argparse.Namespace) -> int:
    """录音主流程：编译 → 播放 → 录制 → 输出信息。"""
    output = args.output
    if output is None:
        stem = safe_filename(args.title)
        output = args.output_dir.expanduser() / f"{stem}.mp4"
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    compile_recorder(args.binary)
    if not args.no_toggle_play:
        activate_and_toggle_play()

    result = subprocess.run(
        [
            str(args.binary),
            "--seconds",
            str(args.seconds),
            "--output",
            str(output),
        ],
        text=True,
    )
    if result.returncode != 0:
        return result.returncode

    info = afinfo(output)
    print(f"Output: {output}")
    if info:
        for line in info.splitlines():
            if any(key in line for key in ("estimated duration", "bit rate", "audio bytes")):
                print(line.strip())
    return 0
