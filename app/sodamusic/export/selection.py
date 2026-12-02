"""导出选择集：读取 selection 文件、映射记录、批量解码 spade。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from sodamusic.cache.records import record_cache_uuid, record_spade, video_items
from sodamusic.cache.sources import source_candidates_by_size
from sodamusic.config import ALLOWED_EXPORT_FORMATS
from sodamusic.spade import decode_spades
from sodamusic.utils import compact_error, resolve_tool


def load_selection_file(selection_file: Path) -> list[dict[str, str]]:
    """读取并校验 selection JSON。"""
    try:
        payload = json.loads(selection_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid selection JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("selection file must contain an items array")

    items: list[dict[str, str]] = []
    for index, item in enumerate(payload["items"], start=1):
        if not isinstance(item, dict):
            raise ValueError(f"selection item {index} must be an object")
        cache_uuid = str(item.get("cache_uuid") or item.get("cacheUuid") or "").strip()
        output_format = str(item.get("format") or "playable").strip()
        if not cache_uuid:
            raise ValueError(f"selection item {index} is missing cache_uuid")
        if output_format not in ALLOWED_EXPORT_FORMATS:
            raise ValueError(
                f"selection item {index} has unsupported format: {output_format}"
            )
        items.append({"cache_uuid": cache_uuid, "format": output_format})
    return items


def selected_records(
    records: list[dict[str, Any]],
    selection_items: list[dict[str, str]] | None,
    cache_dir: Path | None = None,
    size_index: dict[int, list[str]] | None = None,
) -> tuple[list[tuple[dict[str, Any], str, str]], list[str]]:
    """把 selection 条目映射为 (记录, 格式, cache_uuid)，并返回未知 uuid 列表。"""
    if selection_items is None:
        return [(record, "", record_cache_uuid(record)) for record in records], []

    wanted = {item["cache_uuid"] for item in selection_items}
    by_uuid: dict[str, dict[str, Any]] = {}
    for record in records:
        primary = record_cache_uuid(record)
        if primary in wanted:
            by_uuid.setdefault(primary, record)

    # chunkId 不可用的记录需要按文件大小反查；只对「声明的大小与选中文件一致」的记录
    # 做嗅探，避免为全部缓存文件做一遍磁盘随机读（外置盘上要几十秒）。
    if cache_dir is not None and size_index is not None:
        pending = wanted - set(by_uuid)
        if pending:
            pending_sizes: set[int] = set()
            for cache_uuid in pending:
                source = cache_dir / f"{cache_uuid}.bin"
                if source.exists():
                    pending_sizes.add(source.stat().st_size)
            if pending_sizes:
                for record in records:
                    declared_sizes = {
                        item.get("video_meta", {}).get("size")
                        for item in video_items(record)
                        if isinstance(item.get("video_meta", {}).get("size"), int)
                    }
                    if not declared_sizes & pending_sizes:
                        continue
                    for cand in source_candidates_by_size(record, cache_dir, size_index):
                        if cand.cache_uuid in pending:
                            by_uuid.setdefault(cand.cache_uuid, record)

    selected: list[tuple[dict[str, Any], str, str]] = []
    missing: list[str] = []
    for item in selection_items:
        cache_uuid = item["cache_uuid"]
        record = by_uuid.get(cache_uuid)
        if not record:
            missing.append(cache_uuid)
            continue
        selected.append((record, item["format"], cache_uuid))
    return selected, missing


def prepare_decoded_spades(
    records: list[tuple[dict[str, Any], str]],
    cache_dir: Path,
    *,
    output_formats: set[str],
    raw_key: str,
    device_node: Path | None,
    progress: bool,
) -> dict[str, str]:
    """批量预解码 spade 密钥；失败时回退到逐条解码，不阻断导出。"""
    if output_formats <= {"original"} or raw_key or not device_node or not resolve_tool("node"):
        return {}

    spades: list[str] = []
    for record, cache_uuid in records:
        source = cache_dir / f"{cache_uuid}.bin"
        source_size = source.stat().st_size if source.exists() else None
        spade = record_spade(record, source_size=source_size)
        if spade:
            spades.append(spade)
    try:
        return decode_spades(spades, device_node)
    except RuntimeError as exc:
        if progress:
            print(
                f"Warning: batch spade decode failed; falling back to per-record decode: {compact_error(str(exc))}",
                file=sys.stderr,
                flush=True,
            )
        return {}
