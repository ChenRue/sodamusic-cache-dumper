"""音频转码与解码验证（依赖外部 ffmpeg / afconvert）。"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from sodamusic.config import DECODE_TEST_SECONDS
from sodamusic.media.sniff import sniff_extension
from sodamusic.utils import compact_error, resolve_tool


def find_mp3_transcoder() -> str | None:
    """目前仅支持 ffmpeg 作为转码器。"""
    return resolve_tool("ffmpeg")


def run_media_command(command: list[str]) -> tuple[bool, str]:
    """执行媒体命令，返回 (是否成功, 错误摘要)。"""
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode == 0:
        return True, ""
    return False, compact_error(result.stderr or result.stdout)


def can_decode_audio(path: Path, extension: str) -> tuple[bool, str]:
    """验证音频能否被本地解码器解码，避免导出「看起来成功但放不出声」的文件。"""
    if extension == "mp3":
        return True, ""

    if ffmpeg := resolve_tool("ffmpeg"):
        # 只解码开头若干秒到 null，成本极低
        return run_media_command(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-t",
                str(DECODE_TEST_SECONDS),
                "-i",
                str(path),
                "-f",
                "null",
                "-",
            ]
        )

    if afconvert := resolve_tool("afconvert"):
        # macOS 自带 afconvert 作为兜底解码器
        with tempfile.NamedTemporaryFile(prefix="soda-decode-", suffix=".wav", delete=False) as fh:
            temp_output = Path(fh.name)
        try:
            return run_media_command(
                [
                    afconvert,
                    "--offset",
                    "0",
                    str(path),
                    str(temp_output),
                    "-f",
                    "WAVE",
                    "-d",
                    "LEI16",
                ]
            )
        finally:
            temp_output.unlink(missing_ok=True)

    return False, "audio decoder not found; install ffmpeg"


def transcode_to_mp3(
    source: Path,
    destination: Path,
    *,
    bitrate_kbps: int,
    transcoder: str,
) -> None:
    """转码为 MP3：先写临时文件，校验通过后再原子替换。"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_output = destination.parent / f".{destination.stem}.tmp.mp3"
    temp_output.unlink(missing_ok=True)

    transcoder_name = Path(transcoder).name
    if transcoder_name == "ffmpeg":
        command = [
            transcoder,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            f"{bitrate_kbps}k",
            str(temp_output),
        ]
    else:
        raise RuntimeError(f"unsupported transcoder: {transcoder}")

    try:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            message = compact_error(result.stderr or result.stdout)
            raise RuntimeError(message or f"{transcoder_name} exited {result.returncode}")
        if not temp_output.exists() or temp_output.stat().st_size == 0:
            raise RuntimeError(f"{transcoder_name} did not create an MP3 file")
        # 再校验一次文件头，防止外部工具静默产出错误格式
        if sniff_extension(temp_output, "mp3", None) != "mp3":
            raise RuntimeError(f"{transcoder_name} output is not an MP3 file")
        temp_output.replace(destination)
    finally:
        temp_output.unlink(missing_ok=True)


def transcode_to_flac(
    source: Path,
    destination: Path,
    *,
    transcoder: str,
) -> None:
    """转码为 FLAC（最高压缩等级），流程同 MP3。"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_output = destination.parent / f".{destination.stem}.tmp.flac"
    temp_output.unlink(missing_ok=True)

    transcoder_name = Path(transcoder).name
    if transcoder_name == "ffmpeg":
        command = [
            transcoder,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-vn",
            "-codec:a",
            "flac",
            "-compression_level",
            "8",
            str(temp_output),
        ]
    else:
        raise RuntimeError(f"unsupported transcoder: {transcoder}")

    try:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            message = compact_error(result.stderr or result.stdout)
            raise RuntimeError(message or f"{transcoder_name} exited {result.returncode}")
        if not temp_output.exists() or temp_output.stat().st_size == 0:
            raise RuntimeError(f"{transcoder_name} did not create a FLAC file")
        if sniff_extension(temp_output, "flac", None) != "flac":
            raise RuntimeError(f"{transcoder_name} output is not a FLAC file")
        temp_output.replace(destination)
    finally:
        temp_output.unlink(missing_ok=True)
