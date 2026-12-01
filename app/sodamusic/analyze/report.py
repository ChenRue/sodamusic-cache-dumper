"""分析报告：按歌曲聚合索引候选、本地缓存文件与加密诊断信息。"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from sodamusic.analyze.matching import (
    TrackFilter,
    media_label,
    track_matches_filter,
    unique_media_labels,
)
from sodamusic.cache.records import (
    record_indexed_size,
    record_spade,
    selected_video_item,
    track_identity,
    video_items,
)
from sodamusic.cache.sources import (
    best_source_candidate,
    build_size_index,
    cached_candidates_for_track,
    quality_rank,
)
from sodamusic.mp4.summary import mp4_encryption_summary
from sodamusic.utils import compact_error


def cached_version_summaries(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把已缓存文件压成「版本摘要」，供控制台与 Web 展示。"""
    versions: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        label = media_label(item)
        cache_uuid = str(item.get("cacheUuid") or "")
        key = (label, cache_uuid)
        if key in seen:
            continue
        seen.add(key)
        versions.append(
            {
                "label": label,
                "cacheUuid": cache_uuid,
                "quality": str(item.get("quality") or ""),
                "codecType": str(item.get("codecType") or ""),
                "extension": str(item.get("detectedExtension") or item.get("extension") or ""),
                "bitrate": item.get("bitrate") if isinstance(item.get("bitrate"), int) else None,
                "sourceSize": item.get("sourceSize") if isinstance(item.get("sourceSize"), int) else None,
                "indexedSize": item.get("indexedSize") if isinstance(item.get("indexedSize"), int) else None,
                "resourceId": str(item.get("resourceId") or ""),
                "encrypted": bool(item.get("encrypted")),
            }
        )
    return versions


def indexed_item_summary(item: dict[str, Any], cached_sizes: set[int]) -> dict[str, Any]:
    """索引中单个音质版本的摘要；cached_sizes 用于判断是否已缓存。"""
    video_meta = item.get("video_meta") or {}
    encrypt_info = item.get("encrypt_info") or {}
    size = video_meta.get("size") if isinstance(video_meta.get("size"), int) else None
    codec_type = str(video_meta.get("codec_type") or "")
    return {
        "quality": str(video_meta.get("quality") or ""),
        "bitrate": video_meta.get("bitrate") if isinstance(video_meta.get("bitrate"), int) else None,
        "extension": "mp4" if codec_type == "flac" else str(video_meta.get("vtype") or ""),
        "codecType": codec_type,
        "indexedSize": size,
        "encrypted": bool(encrypt_info.get("encrypt")),
        "hasSpade": bool(encrypt_info.get("spade_a")),
        "cached": isinstance(size, int) and size in cached_sizes,
    }


def cache_file_summary(
    record: dict[str, Any], cache_dir: Path, size_index: dict[int, list[str]]
) -> dict[str, Any] | None:
    """本地缓存文件摘要，含 MP4 加密诊断信息。"""
    candidate = best_source_candidate(record, cache_dir, size_index)
    if not candidate:
        return None

    source = cache_dir / f"{candidate.cache_uuid}.bin"
    matched_item = selected_video_item(record, source_size=candidate.source_size)
    matched_meta = matched_item.get("video_meta") or {}
    indexed_size = record_indexed_size(record, matched_meta)
    summary: dict[str, Any] = {
        "cacheUuid": candidate.cache_uuid,
        "resourceId": candidate.resource_id,
        "path": str(source),
        "detectedExtension": candidate.extension,
        "codecType": candidate.codec_type,
        "quality": candidate.quality,
        "bitrate": candidate.bitrate,
        "sourceSize": candidate.source_size,
        "indexedSize": indexed_size,
        "indexedQuality": str(matched_meta.get("quality") or ""),
        "indexedCodecType": str(matched_meta.get("codec_type") or ""),
        "indexedExtension": "mp4" if matched_meta.get("codec_type") == "flac" else str(matched_meta.get("vtype") or ""),
        "encrypted": candidate.encrypted,
        "hasSpade": bool(record_spade(record, source_size=candidate.source_size)),
    }
    if candidate.extension in {"m4a", "mp4"}:
        try:
            mp4 = mp4_encryption_summary(source)
        except Exception as exc:
            summary["mp4Error"] = compact_error(str(exc))
        else:
            summary["mp4"] = {
                "scheme": mp4.get("scheme") or "",
                "sampleEntry": mp4.get("sample_entry") or "",
                "originalFormat": mp4.get("original_format") or "",
                "keyId": mp4.get("key_id") or "",
                "hasSampleEncryption": bool(mp4.get("has_sample_encryption")),
            }
    return summary


def analyze_records(records: list[dict[str, Any]], cache_dir: Path) -> dict[str, Any]:
    """生成完整分析报告（按歌手/标题排序）。"""
    size_index = build_size_index(cache_dir)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        track_id, _, _, _, _ = track_identity(record)
        grouped.setdefault(track_id, []).append(record)

    tracks: list[dict[str, Any]] = []
    indexed_counter: Counter[str] = Counter()
    cached_counter: Counter[str] = Counter()
    encrypted_cache_files = 0
    spade_cache_files = 0

    for track_id, group in grouped.items():
        _first_track_id, title, artists, album, duration_ms = track_identity(group[0])
        cached = cached_candidates_for_track(group, cache_dir, size_index)
        cached_sizes = {candidate.source_size for candidate in cached}
        indexed_items: list[dict[str, Any]] = []
        for record in group:
            for item in video_items(record):
                indexed_items.append(indexed_item_summary(item, cached_sizes))
        indexed_items.sort(
            key=lambda item: (
                quality_rank(item["quality"], item["codecType"], item["extension"]),
                item["bitrate"] or 0,
                item["indexedSize"] or 0,
            ),
            reverse=True,
        )

        cached_files: list[dict[str, Any]] = []
        for record in group:
            summary = cache_file_summary(record, cache_dir, size_index)
            if summary:
                cached_files.append(summary)
        cached_files.sort(
            key=lambda item: (
                quality_rank(
                    item.get("quality") or "",
                    item.get("codecType") or "",
                    item.get("detectedExtension") or "",
                ),
                item.get("bitrate") or 0,
                item.get("sourceSize") or 0,
            ),
            reverse=True,
        )

        best_cached = cached[0] if cached else None
        best_indexed = indexed_items[0] if indexed_items else None
        for item in indexed_items:
            indexed_counter[media_label(item)] += 1
        for item in cached_files:
            cached_counter[media_label(item)] += 1
            if item["encrypted"]:
                encrypted_cache_files += 1
            if item["hasSpade"]:
                spade_cache_files += 1

        tracks.append(
            {
                "trackId": track_id,
                "title": title,
                "artists": artists,
                "album": album,
                "durationMs": duration_ms,
                "indexedCandidates": indexed_items,
                "indexedLabels": unique_media_labels(indexed_items),
                "cachedFiles": cached_files,
                "cachedLabels": unique_media_labels(cached_files),
                "cachedVersions": cached_version_summaries(cached_files),
                "bestIndexed": best_indexed,
                "bestCached": {
                    "cacheUuid": best_cached.cache_uuid,
                    "quality": best_cached.quality,
                    "bitrate": best_cached.bitrate,
                    "extension": best_cached.extension,
                    "codecType": best_cached.codec_type,
                    "sourceSize": best_cached.source_size,
                    "encrypted": best_cached.encrypted,
                } if best_cached else None,
                "bestIndexedCached": bool(best_indexed and best_indexed.get("cached")),
            }
        )

    tracks.sort(key=lambda item: (str(item["artists"]).lower(), str(item["title"]).lower()))
    return {
        "cacheDir": str(cache_dir),
        "entries": len(records),
        "tracks": len(tracks),
        "cachedTracks": sum(1 for item in tracks if item["cachedFiles"]),
        "tracksWithUncachedBest": sum(
            1 for item in tracks
            if item["bestIndexed"] and not item["bestIndexed"].get("cached")
        ),
        "encryptedCacheFiles": encrypted_cache_files,
        "spadeCacheFiles": spade_cache_files,
        "indexedByQuality": dict(sorted(indexed_counter.items())),
        "cachedByQuality": dict(sorted(cached_counter.items())),
        "items": tracks,
    }


def filter_report(report: dict[str, Any], track_filter: TrackFilter) -> dict[str, Any]:
    """按 TrackFilter 过滤报告并重算统计。"""
    if not any((
        track_filter.query,
        track_filter.track_id,
        track_filter.title,
        track_filter.artist,
        track_filter.album,
    )):
        return report
    filtered_items = [
        item for item in report["items"]
        if track_matches_filter(item, track_filter)
    ]
    filtered = dict(report)
    filtered["items"] = filtered_items
    filtered["tracks"] = len(filtered_items)
    filtered["cachedTracks"] = sum(1 for item in filtered_items if item["cachedFiles"])
    filtered["tracksWithUncachedBest"] = sum(
        1 for item in filtered_items
        if item["bestIndexed"] and not item["bestIndexed"].get("cached")
    )
    indexed_counter: Counter[str] = Counter()
    cached_counter: Counter[str] = Counter()
    encrypted_cache_files = 0
    spade_cache_files = 0
    for track in filtered_items:
        for item in track["indexedCandidates"]:
            indexed_counter[media_label(item)] += 1
        for item in track["cachedFiles"]:
            cached_counter[media_label(item)] += 1
            if item["encrypted"]:
                encrypted_cache_files += 1
            if item["hasSpade"]:
                spade_cache_files += 1
    filtered["indexedByQuality"] = dict(sorted(indexed_counter.items()))
    filtered["cachedByQuality"] = dict(sorted(cached_counter.items()))
    filtered["encryptedCacheFiles"] = encrypted_cache_files
    filtered["spadeCacheFiles"] = spade_cache_files
    filtered["filteredFromTracks"] = report["tracks"]
    return filtered
