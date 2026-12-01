"""缓存候选匹配：把 entries.db 记录与磁盘上的 .bin 文件对应起来。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sodamusic.cache.records import (
    is_encrypted,
    record_cache_uuid,
    selected_video_item,
    track_identity,
    video_items,
)
from sodamusic.config import QUALITY_RANK
from sodamusic.media.sniff import sniff_extension


@dataclass(frozen=True)
class SourceCandidate:
    """一条「记录 + 本地缓存文件」的候选。"""

    record: dict[str, Any]
    track_id: str
    title: str
    artists: str
    album: str
    duration_ms: int | None
    cache_uuid: str
    resource_id: str
    quality: str
    bitrate: int | None
    extension: str
    codec_type: str
    source_size: int
    encrypted: bool


def quality_rank(quality: str, codec_type: str = "", extension: str = "") -> int:
    """品质排序权重；FLAC 一律视为无损。"""
    normalized_quality = quality.lower()
    normalized_codec = codec_type.lower()
    normalized_extension = extension.lower()
    if normalized_codec == "flac" or normalized_extension == "flac":
        return QUALITY_RANK["lossless"]
    return QUALITY_RANK.get(normalized_quality, 0)


def _build_candidate(
    record: dict[str, Any], cache_dir: Path, cache_uuid: str
) -> SourceCandidate | None:
    """按 uuid 定位 .bin 文件并组装候选；文件不存在返回 None。"""
    source = cache_dir / f"{cache_uuid}.bin"
    if not cache_uuid or not source.exists():
        return None
    source_size = source.stat().st_size
    item = selected_video_item(record, source_size=source_size)
    video_meta = item.get("video_meta") or {}
    info = record.get("info") or {}
    track_id, title, artists, album, duration_ms = track_identity(record)
    extension = sniff_extension(source, video_meta.get("vtype"), video_meta.get("codec_type"))
    quality = str(info.get("quality") or video_meta.get("quality") or "")
    bitrate = info.get("bitrate") or video_meta.get("bitrate")
    return SourceCandidate(
        record=record,
        track_id=track_id,
        title=title,
        artists=artists,
        album=album,
        duration_ms=duration_ms,
        cache_uuid=cache_uuid,
        resource_id=str(record.get("resourceId") or ""),
        quality=quality,
        bitrate=bitrate if isinstance(bitrate, int) else None,
        extension=extension,
        codec_type=str(video_meta.get("codec_type") or ""),
        source_size=source_size,
        encrypted=is_encrypted(record, source_size=source_size),
    )


def source_candidate(record: dict[str, Any], cache_dir: Path) -> SourceCandidate | None:
    """按记录自带 chunkId 匹配缓存文件。"""
    cache_uuid = record_cache_uuid(record)
    return _build_candidate(record, cache_dir, cache_uuid)


def build_size_index(cache_dir: Path) -> dict[int, list[str]]:
    """建立「文件字节数 -> .bin 文件名（即缓存 uuid）」索引。"""
    index: dict[int, list[str]] = {}
    for path in cache_dir.glob("*.bin"):
        index.setdefault(path.stat().st_size, []).append(path.stem)
    return index


def source_candidates_by_size(
    record: dict[str, Any], cache_dir: Path, size_index: dict[int, list[str]]
) -> list[SourceCandidate]:
    """chunkId 不可用时的兜底：用索引声明的大小反查本地 .bin 文件。"""
    out: list[SourceCandidate] = []
    seen: set[str] = set()
    for item in video_items(record):
        video_meta = item.get("video_meta") or {}
        declared = video_meta.get("size")
        if not isinstance(declared, int):
            continue
        stems = size_index.get(declared)
        if not stems:
            continue
        cache_uuid = stems[0]
        if cache_uuid in seen:
            continue
        seen.add(cache_uuid)
        candidate = _build_candidate(record, cache_dir, cache_uuid)
        if candidate:
            out.append(candidate)
    return out


def candidate_sort_key(candidate: SourceCandidate) -> tuple[int, int, int]:
    """已缓存候选排序键：品质 > 码率 > 文件大小。"""
    return (
        quality_rank(candidate.quality, candidate.codec_type, candidate.extension),
        candidate.bitrate or 0,
        candidate.source_size,
    )


def indexed_candidate_sort_key(item: dict[str, Any]) -> tuple[int, int, int]:
    """索引候选（video_list 元素）排序键。"""
    video_meta = item.get("video_meta") or {}
    return (
        quality_rank(
            str(video_meta.get("quality") or ""),
            str(video_meta.get("codec_type") or ""),
            str(video_meta.get("vtype") or ""),
        ),
        video_meta.get("bitrate") if isinstance(video_meta.get("bitrate"), int) else 0,
        video_meta.get("size") if isinstance(video_meta.get("size"), int) else 0,
    )


def candidate_summary_sort_key(summary: dict[str, Any]) -> tuple[int, int, int]:
    """摘要字典（camelCase 字段）排序键。"""
    return (
        quality_rank(
            str(summary.get("quality") or ""),
            str(summary.get("codecType") or ""),
            str(summary.get("extension") or ""),
        ),
        summary.get("bitrate") if isinstance(summary.get("bitrate"), int) else 0,
        summary.get("sourceSize") if isinstance(summary.get("sourceSize"), int) else 0,
    )


def uncached_best_candidate(
    record: dict[str, Any],
    cached_best: SourceCandidate,
    cached_sizes: set[int],
) -> dict[str, Any] | None:
    """找出「索引里存在但本地未缓存」的更优版本，用于提示用户。"""
    cached_key = candidate_sort_key(cached_best)
    candidates: list[dict[str, Any]] = []
    for item in video_items(record):
        video_meta = item.get("video_meta") or {}
        size = video_meta.get("size")
        if isinstance(size, int) and size in cached_sizes:
            continue
        key = indexed_candidate_sort_key(item)
        if key <= cached_key:
            continue
        candidates.append(item)
    if not candidates:
        return None
    best = max(candidates, key=indexed_candidate_sort_key)
    video_meta = best.get("video_meta") or {}
    encrypt_info = best.get("encrypt_info") or {}
    return {
        "quality": str(video_meta.get("quality") or ""),
        "bitrate": video_meta.get("bitrate") if isinstance(video_meta.get("bitrate"), int) else None,
        "extension": "mp4" if video_meta.get("codec_type") == "flac" else str(video_meta.get("vtype") or ""),
        "codecType": str(video_meta.get("codec_type") or ""),
        "sourceSize": video_meta.get("size") if isinstance(video_meta.get("size"), int) else None,
        "encrypted": bool(encrypt_info.get("encrypt")),
    }


def cached_candidates_for_track(
    records: list[dict[str, Any]], cache_dir: Path, size_index: dict[int, list[str]]
) -> list[SourceCandidate]:
    """同一首歌的所有已缓存候选，按品质从高到低排序。"""
    candidates: list[SourceCandidate] = []
    for record in records:
        candidates.extend(resolve_candidates(record, cache_dir, size_index))
    return sorted(candidates, key=candidate_sort_key, reverse=True)


def resolve_candidates(
    record: dict[str, Any], cache_dir: Path, size_index: dict[int, list[str]]
) -> list[SourceCandidate]:
    """解析一条记录对应的本地缓存文件：先按 chunkId 精确匹配，再按大小兜底。"""
    candidate = source_candidate(record, cache_dir)
    if candidate:
        return [candidate]
    return source_candidates_by_size(record, cache_dir, size_index)


def best_source_candidate(
    record: dict[str, Any], cache_dir: Path, size_index: dict[int, list[str]]
) -> SourceCandidate | None:
    """质量最好的本地缓存候选；没有缓存文件时返回 None。"""
    candidates = resolve_candidates(record, cache_dir, size_index)
    if not candidates:
        return None
    return max(candidates, key=candidate_sort_key)


def source_rows(records: list[dict[str, Any]], cache_dir: Path) -> list[dict[str, Any]]:
    """按歌曲聚合出 Web UI 需要的行数据（含已缓存/未缓存候选）。"""
    size_index = build_size_index(cache_dir)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        track_id, _, _, _, _ = track_identity(record)
        grouped.setdefault(track_id, []).append(record)

    rows: list[dict[str, Any]] = []
    for track_id, group in grouped.items():
        cached_candidates = cached_candidates_for_track(group, cache_dir, size_index)
        if not cached_candidates:
            # 索引里有、但本地还没有任何缓存文件
            first_track_id, title, artists, album, duration_ms = track_identity(group[0])
            rows.append(
                {
                    "trackId": first_track_id,
                    "title": title,
                    "artists": artists,
                    "album": album,
                    "durationMs": duration_ms,
                    "cacheUuid": "",
                    "quality": "",
                    "bitrate": None,
                    "extension": "",
                    "codecType": "",
                    "sourceSize": 0,
                    "encrypted": is_encrypted(group[0]),
                    "selected": False,
                    "defaultFormat": "playable",
                    "cachedCandidates": [],
                    "uncachedBest": None,
                }
            )
            continue

        best = cached_candidates[0]
        uncached_best = None
        cached_sizes = {candidate.source_size for candidate in cached_candidates}
        for record in group:
            record_uncached = uncached_best_candidate(record, best, cached_sizes)
            if record_uncached and (
                not uncached_best
                or candidate_summary_sort_key(record_uncached) > candidate_summary_sort_key(uncached_best)
            ):
                uncached_best = record_uncached

        rows.append(
            {
                "trackId": track_id,
                "title": best.title,
                "artists": best.artists,
                "album": best.album,
                "durationMs": best.duration_ms,
                "cacheUuid": best.cache_uuid,
                "quality": best.quality,
                "bitrate": best.bitrate,
                "extension": best.extension,
                "codecType": best.codec_type,
                "sourceSize": best.source_size,
                "encrypted": best.encrypted,
                "selected": True,
                "defaultFormat": "playable",
                "cachedCandidates": [
                    {
                        "cacheUuid": candidate.cache_uuid,
                        "quality": candidate.quality,
                        "bitrate": candidate.bitrate,
                        "extension": candidate.extension,
                        "codecType": candidate.codec_type,
                        "sourceSize": candidate.source_size,
                        "encrypted": candidate.encrypted,
                    }
                    for candidate in cached_candidates
                ],
                "uncachedBest": uncached_best,
            }
        )

    return sorted(rows, key=lambda row: (str(row["artists"]).lower(), str(row["title"]).lower()))
