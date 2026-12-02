"""曲目/音质匹配规则。

分析、监听、目标、批量等工作流都复用这里的匹配函数，保证过滤语义一致。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sodamusic.cache.records import track_identity


@dataclass(frozen=True)
class TrackFilter:
    """曲目过滤条件（全部为「包含」匹配）。"""

    query: str = ""
    track_id: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""


def normalized(value: Any) -> str:
    """统一小写去空白，便于比较。"""
    return str(value or "").strip().lower()


def media_label(value: dict[str, Any]) -> str:
    """生成 "quality/codec" 形式的音质标签。"""
    quality = str(value.get("quality") or "")
    codec = str(value.get("codecType") or value.get("codec_type") or "")
    extension = str(value.get("extension") or value.get("vtype") or "")
    parts = [part for part in (quality, codec or extension) if part]
    return "/".join(parts) if parts else "unknown"


def unique_media_labels(items: list[dict[str, Any]]) -> list[str]:
    """去重后的音质标签列表，保持首次出现顺序。"""
    labels: list[str] = []
    seen: set[str] = set()
    for item in items:
        label = media_label(item)
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def parse_target_label(target: str) -> tuple[str, str, str]:
    """解析 "quality/codec[/extension]" 形式的目标标签。"""
    parts = [normalized(part) for part in str(target or "").split("/") if normalized(part)]
    if not parts:
        return "", "", ""
    if len(parts) == 1:
        return parts[0], "", ""
    if len(parts) == 2:
        return parts[0], parts[1], ""
    return parts[0], parts[1], parts[2]


def query_terms(query: str) -> list[str]:
    """按空白切分关键词，全部命中才算匹配。"""
    return [term for term in normalized(query).split() if term]


def track_search_text(track: dict[str, Any]) -> str:
    """把可搜索字段拼成一个字符串。"""
    return normalized(
        " ".join(
            str(track.get(key) or "")
            for key in ("trackId", "title", "artists", "album")
        )
    )


def field_contains(track: dict[str, Any], field: str, value: str) -> bool:
    """字段包含判断；空值视为不过滤。"""
    needle = normalized(value)
    if not needle:
        return True
    return needle in normalized(track.get(field))


def track_matches_filter(track: dict[str, Any], track_filter: TrackFilter) -> bool:
    """判断曲目是否满足全部过滤条件。"""
    terms = query_terms(track_filter.query)
    if terms and not all(term in track_search_text(track) for term in terms):
        return False
    return (
        field_contains(track, "trackId", track_filter.track_id)
        and field_contains(track, "title", track_filter.title)
        and field_contains(track, "artists", track_filter.artist)
        and field_contains(track, "album", track_filter.album)
    )


def record_matches_track_filter(record: dict[str, Any], track_filter: TrackFilter) -> bool:
    """用媒体记录的曲目身份判断是否命中过滤条件（提前缩小分析范围）。"""
    track_id, title, artists, album, _ = track_identity(record)
    return track_matches_filter(
        {"trackId": track_id, "title": title, "artists": artists, "album": album},
        track_filter,
    )


def filtered_records(
    records: list[dict[str, Any]], track_filter: TrackFilter
) -> list[dict[str, Any]]:
    """在 analyze_records 之前先按曲目条件筛记录，避免为全部缓存文件做磁盘诊断。"""
    if not any((
        track_filter.query,
        track_filter.track_id,
        track_filter.title,
        track_filter.artist,
        track_filter.album,
    )):
        return records
    return [record for record in records if record_matches_track_filter(record, track_filter)]


def indexed_candidate_matches(
    item: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
) -> bool:
    """索引候选（indexedCandidates 元素）是否匹配目标音质。"""
    if quality and normalized(item.get("quality")) != quality:
        return False
    if codec and normalized(item.get("codecType")) != codec:
        return False
    if extension and normalized(item.get("extension")) != extension:
        return False
    return True


def cached_file_matches(
    item: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
) -> bool:
    """已缓存文件是否匹配目标音质（扩展名同时比对实测与索引值）。"""
    if quality and normalized(item.get("quality")) != quality:
        return False
    if codec and normalized(item.get("codecType")) != codec:
        return False
    if extension:
        detected_extension = normalized(item.get("detectedExtension") or item.get("extension"))
        indexed_extension = normalized(item.get("extension"))
        if extension not in {detected_extension, indexed_extension}:
            return False
    return True
