"""ffprobe 输出探测与「导出格式是否匹配」判断。"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sodamusic.utils import compact_error, resolve_tool


@dataclass(frozen=True)
class AudioProbeResult:
    container: str = ""
    codec_type: str = ""
    sample_rate: int | None = None
    bits_per_sample: int | None = None
    error: str = ""


def probe_audio_output(path: Path) -> AudioProbeResult:
    """调用 ffprobe 读取容器/编码/采样率信息；ffprobe 缺失时返回带 error 的结果。"""
    ffprobe = resolve_tool("ffprobe")
    if not ffprobe:
        return AudioProbeResult(error="ffprobe not found")

    command = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "format=format_name:stream=codec_name,sample_rate,bits_per_raw_sample,bits_per_sample",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        return AudioProbeResult(error=compact_error(result.stderr or result.stdout))
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        return AudioProbeResult(error=f"ffprobe returned invalid JSON: {exc}")

    streams = payload.get("streams") if isinstance(payload, dict) else None
    stream = streams[0] if isinstance(streams, list) and streams and isinstance(streams[0], dict) else {}
    fmt = payload.get("format") if isinstance(payload, dict) and isinstance(payload.get("format"), dict) else {}

    def parse_int(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    return AudioProbeResult(
        container=str(fmt.get("format_name") or ""),
        codec_type=str(stream.get("codec_name") or ""),
        sample_rate=parse_int(stream.get("sample_rate")),
        bits_per_sample=parse_int(stream.get("bits_per_raw_sample") or stream.get("bits_per_sample")),
    )


def output_match_result(
    *,
    output_format: str,
    extension: str,
    probe: AudioProbeResult,
) -> tuple[bool | None, str]:
    """判断导出文件是否满足请求格式；None 表示不做判断（original）。"""
    if output_format == "original":
        return None, ""
    if probe.error:
        return False, probe.error
    if not probe.codec_type:
        return False, "no audio codec detected"

    normalized_format = output_format.lower()
    normalized_extension = extension.lower()
    normalized_container = probe.container.lower()
    normalized_codec = probe.codec_type.lower()

    if normalized_format == "flac":
        if normalized_codec == "flac" and "flac" in normalized_container:
            return True, ""
        return False, f"expected flac/flac, got {probe.container or 'unknown'}/{probe.codec_type}"
    if normalized_format == "mp3":
        if normalized_codec == "mp3":
            return True, ""
        return False, f"expected mp3 codec, got {probe.codec_type}"
    if normalized_format == "playable":
        if normalized_extension == "flac" and normalized_codec != "flac":
            return False, f"expected flac codec, got {probe.codec_type}"
        if normalized_extension == "mp3" and normalized_codec != "mp3":
            return False, f"expected mp3 codec, got {probe.codec_type}"
        return True, ""
    return None, ""
