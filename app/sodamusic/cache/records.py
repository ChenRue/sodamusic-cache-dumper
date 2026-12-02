"""entries.db 记录读取与字段提取。

本模块只做「读取」，不对缓存目录做任何写操作。
"""

from __future__ import annotations

import mmap
import re
import struct
import threading
from pathlib import Path
from typing import Any

from sodamusic.cache.msgpackr import MsgpackrReader

# msgpackr 记录定义标记（0xD4 0x72 + 记录 id）。媒体记录使用 0x40，
# 曲目元数据记录使用其它 id，因此这里按通用前缀扫描。
RECORD_EXT_PREFIX = b"\xd4\x72"
# 解析时挂到媒体记录上的曲目元数据键
TRACK_METADATA_KEY = "__track"

# 解析结果缓存：监听/等待流程会每隔几秒重扫一次，entries.db 未变时直接复用，
# 避免反复在外置盘上读取 40 MB（单次约 2 秒）。
_entries_cache: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
_entries_cache_lock = threading.Lock()
_ENTRIES_CACHE_LIMIT = 4


def _cached_entries(key: tuple[str, int, int]) -> list[dict[str, Any]] | None:
    with _entries_cache_lock:
        return _entries_cache.get(key)


def _store_entries(key: tuple[str, int, int], records: list[dict[str, Any]]) -> None:
    with _entries_cache_lock:
        if len(_entries_cache) >= _ENTRIES_CACHE_LIMIT:
            _entries_cache.clear()
        _entries_cache[key] = records


def parse_entries(entries_db: Path) -> list[dict[str, Any]]:
    """扫描 entries.db，返回媒体记录（并附带曲目名称/歌手等元数据）。

    entries.db 里媒体记录与曲目元数据是分开的 msgpackr 记录；这里一次扫描
    同时收集两者，再按 trackId 把元数据挂到对应媒体记录上，供后续导出复用。
    """
    try:
        stat = entries_db.stat()
    except OSError:
        return []
    if stat.st_size == 0:
        return []
    cache_key = (str(entries_db.resolve()), stat.st_size, stat.st_mtime_ns)
    cached = _cached_entries(cache_key)
    if cached is not None:
        return cached

    records: list[dict[str, Any]] = []
    tracks: dict[str, dict[str, Any]] = {}
    with entries_db.open("rb") as fh:
        with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
            # 以 msgpackr 记录标记作为每条记录的起点（直接共享 mmap，零拷贝）
            for match in re.finditer(re.escape(RECORD_EXT_PREFIX), data):
                try:
                    reader = MsgpackrReader(data, match.start())
                    obj = reader.unpack()
                except (EOFError, ValueError, struct.error):
                    continue
                if not isinstance(obj, dict):
                    continue
                track = track_object(obj)
                if track:
                    track_id = str(track.get("id") or "")
                    existing = tracks.get(track_id)
                    # 少数记录只有空壳元数据，优先保留带标题/歌手的那条
                    if not existing or (not existing.get("name") and track.get("name")):
                        tracks[track_id] = track
                    continue
                if record_cache_uuid(obj) and obj.get("info"):
                    records.append(obj)

    for record in records:
        info = record.get("info") if isinstance(record.get("info"), dict) else {}
        track = tracks.get(str(info.get("trackId") or ""))
        if track:
            record[TRACK_METADATA_KEY] = {"type": "track", "track": track}
    _store_entries(cache_key, records)
    return records


def track_object(value: dict[str, Any]) -> dict[str, Any] | None:
    """把可能是曲目元数据的对象规范成 track 字典。"""
    if value.get("type") == "track" and isinstance(value.get("track"), dict):
        return value["track"]
    if value.get("media_type") == "track" and "name" in value:
        return value
    return None


def find_track(value: Any) -> dict[str, Any] | None:
    """在嵌套结构中递归查找曲目信息字典。"""
    if isinstance(value, dict):
        track = track_object(value)
        if track:
            return track
        for child in value.values():
            found = find_track(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_track(child)
            if found:
                return found
    return None


def compact_names(items: list[Any]) -> str:
    """把歌手等对象列表压成 "A, B" 形式的字符串。"""
    names: list[str] = []
    for item in items:
        if isinstance(item, dict):
            name = item.get("name") or item.get("simple_display_name")
        else:
            name = str(item)
        if name and name not in names:
            names.append(str(name))
    return ", ".join(names)


def record_cache_uuid(record: dict[str, Any]) -> str:
    """记录里的 chunkId 即缓存文件 uuid（.bin 文件名）。"""
    value = record.get("chunkId")
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    return ""


def video_items(record: dict[str, Any]) -> list[dict[str, Any]]:
    """取出记录中所有可用音质版本（video_list）。"""
    info = record.get("info")
    if isinstance(info, dict):
        media_detail = info.get("mediaDetail")
        if isinstance(media_detail, dict):
            video_model = media_detail.get("video_model")
            if isinstance(video_model, dict):
                video_list = video_model.get("video_list") or []
                items = [item for item in video_list if isinstance(item, dict)]
                if items:
                    return items
    # 兜底：部分版本把每个音质版本的元数据放在顶层 `size` 数组
    sizes = record.get("size")
    if isinstance(sizes, list):
        return [item for item in sizes if isinstance(item, dict)]
    return []


def track_identity(record: dict[str, Any]) -> tuple[str, str, str, str, int | None]:
    """返回曲目身份信息：(trackId, 标题, 歌手, 专辑, 时长毫秒)。"""
    info = record.get("info") or {}
    track = find_track(record) or {}
    cache_uuid = record_cache_uuid(record)
    track_id = str(info.get("trackId") or track.get("id") or cache_uuid)
    title = str(track.get("name") or f"track-{track_id or cache_uuid}")
    artists = compact_names(track.get("artists") or []) or "Unknown Artist"
    album_obj = track.get("album") if isinstance(track.get("album"), dict) else {}
    album = str(album_obj.get("name") or "")
    duration_ms = track.get("duration")
    return track_id, title, artists, album, duration_ms if isinstance(duration_ms, int) else None


def selected_video_item(
    record: dict[str, Any],
    *,
    source_size: int | None,
) -> dict[str, Any]:
    """按缓存文件大小/索引品质选出与本地文件对应的音质版本。"""
    items = video_items(record)
    if not items:
        return {}

    info = record.get("info") or {}
    quality = str(info.get("quality") or "")
    if source_size:
        # 优先按文件字节数精确匹配，避免误判码率相近的版本
        for item in items:
            video_meta = item.get("video_meta") or {}
            if video_meta.get("size") == source_size:
                return item
    if quality:
        for item in items:
            video_meta = item.get("video_meta") or {}
            if video_meta.get("quality") == quality:
                return item
    return items[0]


def is_encrypted(record: dict[str, Any], source_size: int | None = None) -> bool:
    """判断目标版本的媒体是否加密。"""
    item = selected_video_item(record, source_size=source_size)
    if item:
        encrypt_info = item.get("encrypt_info") or {}
        return bool(encrypt_info.get("encrypt"))
    return "audio_encrypt" in str(record.get("resourceId", ""))


def record_spade(record: dict[str, Any], source_size: int | None = None) -> str:
    """取出用于解密该版本的 spade 密文串。"""
    info = record.get("info") or {}
    item = selected_video_item(record, source_size=source_size)
    encrypt_info = item.get("encrypt_info") or {}
    return str(info.get("spade") or encrypt_info.get("spade_a") or "")


def record_indexed_size(record: dict[str, Any], video_meta: dict[str, Any]) -> int | None:
    """索引声明的媒体大小，用于校验缓存文件是否写完整。"""
    if isinstance(video_meta.get("size"), int):
        return video_meta["size"]
    return record.get("size") if isinstance(record.get("size"), int) else None
