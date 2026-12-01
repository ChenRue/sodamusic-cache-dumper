"""Web 请求载荷处理：字段读取、输入校验与子进程命令拼装。

安全约束：所有用户输入都在这里校验后才拼进命令行。
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from sodamusic.config import (
    ALLOWED_EXPORT_FORMATS,
    DEFAULT_CACHE_DIR,
    DEFAULT_MP3_BITRATE_KBPS,
    DEFAULT_OUTPUT_DIR,
    EXPORTER_SCRIPT,
    TARGET_SCRIPT,
)
from sodamusic.media.transcode import find_mp3_transcoder
from sodamusic.spade import resolve_device_node_path
from sodamusic.workflow.target import resolve_target_output_format as resolve_target_format


def as_path(value: Any, fallback: Path | None = None) -> Path:
    """把请求字段转成 Path；缺省时用 fallback。"""
    if isinstance(value, str) and value.strip():
        return Path(value).expanduser()
    if fallback is not None:
        return fallback
    raise ValueError("path is required")


def as_bool(value: Any) -> bool:
    """宽松布尔解析。"""
    return bool(value) if isinstance(value, bool) else str(value).lower() in {"1", "true", "yes", "on"}


def selected_source_items(payload: dict[str, Any]) -> list[dict[str, str]]:
    """解析前端选中的缓存源列表。"""
    raw_items = payload.get("selectedSources")
    if not isinstance(raw_items, list):
        return []

    items: list[dict[str, str]] = []
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            continue
        cache_uuid = str(raw_item.get("cacheUuid") or raw_item.get("cache_uuid") or "").strip()
        output_format = str(raw_item.get("format") or "playable").strip()
        if cache_uuid:
            items.append({"cache_uuid": cache_uuid, "format": output_format})
    return items


def has_source_selection(payload: dict[str, Any]) -> bool:
    """请求里是否带了 selectedSources 字段（即使为空数组）。"""
    return isinstance(payload.get("selectedSources"), list)


def requested_formats(payload: dict[str, Any]) -> set[str]:
    """本次导出实际会用到的格式集合。"""
    items = selected_source_items(payload)
    if items:
        return {item["format"] for item in items}
    return {str(payload.get("format") or "playable")}


def validate_payload(payload: dict[str, Any]) -> list[str]:
    """校验导出请求，返回错误列表（空表示通过）。"""
    errors: list[str] = []
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR)
    output_dir = as_path(payload.get("outputDir"), DEFAULT_OUTPUT_DIR)
    raw_key = str(payload.get("rawKey") or "").strip()
    key_mode = str(payload.get("keyMode") or ("raw" if raw_key else "device"))
    output_format = str(payload.get("format") or "playable")
    formats = requested_formats(payload)
    source_items = selected_source_items(payload)
    limit_value = payload.get("limit")
    bitrate_value = payload.get("mp3Bitrate", DEFAULT_MP3_BITRATE_KBPS)

    if not (cache_dir / "entries.db").exists():
        errors.append(f"缓存目录里没有 entries.db: {cache_dir}")
    if not output_dir:
        errors.append("导出文件夹不能为空")
    if output_format not in ALLOWED_EXPORT_FORMATS:
        errors.append(f"未知导出格式: {output_format}")
    for item in source_items:
        if item["format"] not in ALLOWED_EXPORT_FORMATS:
            errors.append(f"未知导出格式: {item['format']}")
    if has_source_selection(payload) and not source_items:
        errors.append("请选择至少一个可导出的源")
    if formats & {"mp3", "flac"} and not find_mp3_transcoder():
        errors.append("导出 MP3/FLAC 需要安装 ffmpeg")
    if formats - {"original"} and key_mode == "raw":
        if not raw_key:
            errors.append("固定 key 不能为空")
        elif not re.fullmatch(r"[0-9a-fA-F]{32}", raw_key):
            errors.append("固定 key 必须是 32 位十六进制字符")
    if limit_value not in (None, ""):
        try:
            if int(limit_value) < 0:
                errors.append("限制数量不能小于 0")
        except (TypeError, ValueError):
            errors.append("限制数量必须是数字")
    try:
        if int(bitrate_value) <= 0:
            errors.append("MP3 码率必须大于 0")
    except (TypeError, ValueError):
        errors.append("MP3 码率必须是数字")
    return errors


def validate_target_payload(payload: dict[str, Any]) -> list[str]:
    """校验单曲目标请求。"""
    errors: list[str] = []
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR)
    output_dir = as_path(payload.get("outputDir"), DEFAULT_OUTPUT_DIR)
    target = str(payload.get("target") or "").strip()
    selectors = [
        str(payload.get("query") or "").strip(),
        str(payload.get("trackId") or payload.get("track_id") or "").strip(),
        str(payload.get("title") or "").strip(),
        str(payload.get("artist") or "").strip(),
        str(payload.get("album") or "").strip(),
    ]
    output_format = str(payload.get("format") or "auto")
    selection_format = str(payload.get("selectionFormat") or output_format)
    bitrate_value = payload.get("mp3Bitrate", DEFAULT_MP3_BITRATE_KBPS)
    stable_value = payload.get("stableSeconds", 1)
    interval_value = payload.get("interval", 3)
    timeout_value = payload.get("timeout", 0)

    if not (cache_dir / "entries.db").exists():
        errors.append(f"缓存目录里没有 entries.db: {cache_dir}")
    if not output_dir:
        errors.append("导出文件夹不能为空")
    if not any(selectors):
        errors.append("请输入目标歌曲关键词或 trackId")
    if not target:
        errors.append("请选择目标缓存版本")
    elif "/" not in target:
        errors.append("目标缓存版本格式应为 quality/codec")
    resolved_output_format = resolve_target_format(output_format, target=target)
    resolved_selection_format = resolve_target_format(selection_format, target=target)
    if output_format != "auto" and output_format not in ALLOWED_EXPORT_FORMATS:
        errors.append(f"未知导出格式: {output_format}")
    if selection_format != "auto" and selection_format not in ALLOWED_EXPORT_FORMATS:
        errors.append(f"未知导出格式: {selection_format}")
    if {resolved_output_format, resolved_selection_format} & {"mp3", "flac"} and not find_mp3_transcoder():
        errors.append("导出 MP3/FLAC 需要安装 ffmpeg")
    try:
        if int(bitrate_value) <= 0:
            errors.append("MP3 码率必须大于 0")
    except (TypeError, ValueError):
        errors.append("MP3 码率必须是数字")
    for label, value, minimum in (
        ("缓存稳定秒数", stable_value, 0.0),
        ("扫描间隔", interval_value, 0.5),
        ("等待超时", timeout_value, 0.0),
    ):
        try:
            if float(value) < minimum:
                errors.append(f"{label}不能小于 {minimum:g}")
        except (TypeError, ValueError):
            errors.append(f"{label}必须是数字")
    return errors


def write_selection_file(items: list[dict[str, str]]) -> Path:
    """把选中的源写入临时 selection 文件。"""
    fd, path = tempfile.mkstemp(prefix="soda-selection-", suffix=".json")
    selection_file = Path(path)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"items": items}, fh, ensure_ascii=False)
    return selection_file


def create_temp_selection_path(prefix: str = "soda-target-selection-") -> Path:
    """预占一个临时 selection 路径（稍后由目标进程写入）。"""
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".json")
    os.close(fd)
    selection_file = Path(path)
    selection_file.unlink(missing_ok=True)
    return selection_file


def target_requires_output_match(payload: dict[str, Any], *output_formats: str) -> bool:
    """是否要求导出结果与目标格式一致。"""
    if "requireOutputMatch" in payload:
        return as_bool(payload.get("requireOutputMatch"))
    return any(str(output_format or "").strip().lower() in {"mp3", "flac"} for output_format in output_formats)


def build_command(payload: dict[str, Any]) -> tuple[list[str], str, str, Path | None]:
    """拼装 exporter 命令，返回 (命令, 缓存目录, 导出目录, selection 文件)。"""
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR).resolve()
    output_dir = as_path(payload.get("outputDir"), DEFAULT_OUTPUT_DIR).resolve()
    device_node = resolve_device_node_path(payload.get("deviceNode")).resolve()
    output_format = str(payload.get("format") or "playable")
    mp3_bitrate = int(payload.get("mp3Bitrate") or DEFAULT_MP3_BITRATE_KBPS)
    limit = int(payload.get("limit") or 0)
    raw_key = str(payload.get("rawKey") or "").strip().lower()
    key_mode = str(payload.get("keyMode") or ("raw" if raw_key else "device"))
    source_items = selected_source_items(payload)
    formats = requested_formats(payload)
    selection_file = write_selection_file(source_items) if has_source_selection(payload) else None

    command = [
        sys.executable,
        str(EXPORTER_SCRIPT),
        "--cache-dir",
        str(cache_dir),
        "--output-dir",
        str(output_dir),
        "--format",
        output_format,
        "--mp3-bitrate",
        str(mp3_bitrate),
        "--progress",
    ]
    if selection_file:
        command.extend(["--selection-file", str(selection_file)])
    if formats - {"original"} and key_mode == "raw":
        command.extend(["--raw-key", raw_key])
    else:
        command.extend(["--device-node", str(device_node)])
    if as_bool(payload.get("dryRun")):
        command.append("--dry-run")
    if as_bool(payload.get("overwrite")):
        command.append("--overwrite")
    if as_bool(payload.get("verifyAudio")):
        command.append("--verify-audio")
    if as_bool(payload.get("requireOutputMatch")):
        command.append("--require-output-match")
    if limit > 0 and not selection_file:
        command.extend(["--limit", str(limit)])
    return command, str(cache_dir), str(output_dir), selection_file


def build_target_command(payload: dict[str, Any]) -> tuple[list[str], str, str, Path | None]:
    """拼装单曲目标命令（target.py）。"""
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR).resolve()
    output_dir = as_path(payload.get("outputDir"), DEFAULT_OUTPUT_DIR).resolve()
    device_node = resolve_device_node_path(payload.get("deviceNode")).resolve()
    target = str(payload.get("target") or "").strip()
    output_format = resolve_target_format(str(payload.get("format") or "auto"), target=target)
    selection_format = resolve_target_format(str(payload.get("selectionFormat") or "auto"), target=target)
    mp3_bitrate = int(payload.get("mp3Bitrate") or DEFAULT_MP3_BITRATE_KBPS)
    selection_file = create_temp_selection_path()

    command = [
        sys.executable,
        str(TARGET_SCRIPT),
        "--cache-dir",
        str(cache_dir),
        "--output-dir",
        str(output_dir),
        "--selection-out",
        str(selection_file),
        "--target",
        target,
        "--selection-format",
        selection_format,
        "--default-format",
        output_format,
        "--mp3-bitrate",
        str(mp3_bitrate),
        "--device-node",
        str(device_node),
        "--stable-seconds",
        str(float(payload.get("stableSeconds", 1))),
        "--interval",
        str(float(payload.get("interval", 3))),
        "--wait-index",
    ]
    for flag, keys in (
        ("--query", ("query",)),
        ("--track-id", ("trackId", "track_id")),
        ("--title", ("title",)),
        ("--artist", ("artist",)),
        ("--album", ("album",)),
    ):
        value = next((str(payload.get(key) or "").strip() for key in keys if str(payload.get(key) or "").strip()), "")
        if value:
            command.extend([flag, value])
    timeout = float(payload.get("timeout") or 0)
    if timeout > 0:
        command.extend(["--timeout", str(timeout)])
    if as_bool(payload.get("once")):
        command.append("--once")
    if as_bool(payload.get("allowSizeMismatch")):
        command.append("--allow-size-mismatch")
    if as_bool(payload.get("dryRun")):
        command.append("--export-dry-run")
    if as_bool(payload.get("overwrite")):
        command.append("--overwrite")
    if as_bool(payload.get("verifyAudio")):
        command.append("--verify-audio")
    if target_requires_output_match(payload, output_format, selection_format):
        command.append("--require-output-match")
    return command, str(cache_dir), str(output_dir), selection_file
