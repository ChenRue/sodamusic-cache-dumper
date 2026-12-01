"""音频格式嗅探与导出扩展名决策。"""

from __future__ import annotations

from pathlib import Path


def looks_like_mp3_frame(head: bytes) -> bool:
    """MP3 帧同步字判断（0xFFEx）。"""
    return len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0


def sniff_extension(path: Path, indexed_vtype: str | None, codec: str | None) -> str:
    """根据文件头推断真实容器类型，索引信息仅作兜底。"""
    with path.open("rb") as fh:
        head = fh.read(32)

    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"ID3") or looks_like_mp3_frame(head):
        return "mp3"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        # FLAC 装进 MP4 容器时仍按 mp4 处理
        if codec == "flac":
            return "mp4"
        if indexed_vtype:
            return indexed_vtype.lower()
        return "m4a"

    return (indexed_vtype or "bin").lower()


def export_extension(source_extension: str, output_format: str) -> str:
    """按导出格式决定最终文件扩展名。"""
    normalized_source = source_extension.lower()
    if output_format == "flac":
        return "flac"
    if output_format == "mp3":
        return "mp3"
    if output_format == "original":
        return normalized_source
    if normalized_source == "mp4":
        return "m4a"
    return normalized_source
