"""Web 预检：扫描本地缓存、环境自检、目标搜索与批量预检。"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any

from sodamusic.analyze.matching import (
    TrackFilter as AnalyzeTrackFilter,
    cached_file_matches,
    indexed_candidate_matches,
    parse_target_label,
)
from sodamusic.analyze.report import analyze_records, filter_report
from sodamusic.cache.records import parse_entries
from sodamusic.cache.sources import source_rows
from sodamusic.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_MP3_BITRATE_KBPS,
    DEFAULT_OUTPUT_DIR,
    EXPORTER_SCRIPT,
    WEB_API_VERSION,
)
from sodamusic.dependencies import ensure_dependencies, which as runtime_which
from sodamusic.media.transcode import find_mp3_transcoder
from sodamusic.spade import resolve_device_node_path
from sodamusic.web.payload import as_path
from sodamusic.workflow.batch import (
    BatchOptions as BatchTargetOptions,
    BatchTarget,
    preflight_target as batch_preflight_target,
)


PREFLIGHT_CACHE_TTL_SECONDS = 30

# 源扫描结果缓存：避免前端频繁刷新时反复解析 entries.db
_scan_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_scan_cache_lock = threading.Lock()
SCAN_CACHE_TTL_SECONDS = 120

preflight_lock = threading.Lock()
preflight_cache: tuple[float, dict[str, Any]] | None = None


def check_item(label: str, ok: bool, detail: str = "", path: Path | None = None) -> dict[str, Any]:
    """构造一条预检结果项。"""
    return {
        "label": label,
        "ok": ok,
        "detail": detail,
        "path": str(path) if path else "",
    }


def _scan_sources_uncached(cache_dir: Path) -> dict[str, Any]:
    """真正执行一次扫描（不带缓存）。"""
    entries_db = cache_dir / "entries.db"
    if not entries_db.exists():
        return {
            "rows": [],
            "total": 0,
            "exportable": 0,
            "uncachedHigher": 0,
            "indexedQualities": [],
            "cachedQualities": [],
            "error": f"缓存目录里没有 entries.db: {cache_dir}",
        }
    records = parse_entries(entries_db)
    rows = source_rows(records, cache_dir)
    report = analyze_records(records, cache_dir)
    return {
        "rows": rows,
        "total": len(rows),
        "exportable": sum(1 for row in rows if row.get("cacheUuid")),
        "uncachedHigher": sum(1 for row in rows if row.get("uncachedBest")),
        "indexedQualities": list((report.get("indexedByQuality") or {}).keys()),
        "cachedQualities": list((report.get("cachedByQuality") or {}).keys()),
        "error": "",
    }


def scan_sources(cache_dir: Path) -> dict[str, Any]:
    """带 TTL 缓存的源扫描。"""
    key = str(Path(cache_dir).resolve())
    now = time.time()
    with _scan_cache_lock:
        cached = _scan_cache.get(key)
        if cached and now - cached[0] < SCAN_CACHE_TTL_SECONDS:
            return cached[1]
        result = _scan_sources_uncached(cache_dir)
        _scan_cache[key] = (now, result)
        return result


def target_track_summary(
    track: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
) -> dict[str, Any]:
    """目标搜索用的单曲摘要：标出目标音质是否已索引/已缓存。"""
    indexed_matches = [
        item for item in track.get("indexedCandidates", [])
        if indexed_candidate_matches(item, quality=quality, codec=codec, extension=extension)
    ]
    cached_matches = [
        item for item in track.get("cachedFiles", [])
        if cached_file_matches(item, quality=quality, codec=codec, extension=extension)
    ]
    target_indexed = bool(indexed_matches) if any((quality, codec, extension)) else False
    target_cached = bool(cached_matches) if any((quality, codec, extension)) else False
    target_cached_files = [
        {
            "cacheUuid": str(item.get("cacheUuid") or ""),
            "resourceId": str(item.get("resourceId") or ""),
            "quality": str(item.get("quality") or ""),
            "codecType": str(item.get("codecType") or ""),
            "extension": str(item.get("detectedExtension") or item.get("extension") or ""),
            "sourceSize": item.get("sourceSize") if isinstance(item.get("sourceSize"), int) else None,
            "indexedSize": item.get("indexedSize") if isinstance(item.get("indexedSize"), int) else None,
            "encrypted": bool(item.get("encrypted")),
            "hasSpade": bool(item.get("hasSpade")),
        }
        for item in cached_matches
    ]
    return {
        "trackId": str(track.get("trackId") or ""),
        "title": str(track.get("title") or ""),
        "artists": str(track.get("artists") or ""),
        "album": str(track.get("album") or ""),
        "durationMs": track.get("durationMs") if isinstance(track.get("durationMs"), int) else None,
        "indexedLabels": track.get("indexedLabels") or [],
        "cachedLabels": track.get("cachedLabels") or [],
        "targetIndexed": target_indexed,
        "targetCached": target_cached,
        # 排序权重：已缓存 > 已索引 > 都没有
        "targetRank": 2 if target_cached else 1 if target_indexed else 0,
        "targetCacheUuids": [
            item["cacheUuid"]
            for item in target_cached_files
            if item["cacheUuid"]
        ],
        "targetCachedFiles": target_cached_files,
    }


def search_target_tracks(payload: dict[str, Any]) -> dict[str, Any]:
    """按关键词/条件搜索本地索引中的目标歌曲。"""
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR).resolve()
    entries_db = cache_dir / "entries.db"
    if not entries_db.exists():
        return {
            "matches": [],
            "total": 0,
            "error": f"缓存目录里没有 entries.db: {cache_dir}",
        }
    limit = int(payload.get("limit") or 20)
    limit = min(max(limit, 1), 50)
    quality, codec, extension = parse_target_label(str(payload.get("target") or ""))
    report = filter_report(
        analyze_records(parse_entries(entries_db), cache_dir),
        AnalyzeTrackFilter(
            query=str(payload.get("query") or "").strip(),
            track_id=str(payload.get("trackId") or payload.get("track_id") or "").strip(),
            title=str(payload.get("title") or "").strip(),
            artist=str(payload.get("artist") or "").strip(),
            album=str(payload.get("album") or "").strip(),
        ),
    )
    tracks = report.get("items") or []
    matches = [
        target_track_summary(
            track,
            quality=quality,
            codec=codec,
            extension=extension,
        )
        for track in tracks
    ]
    # 先按目标命中程度排序，再按歌手/标题
    matches.sort(
        key=lambda match: (
            -int(match.get("targetRank") or 0),
            str(match.get("artists") or "").lower(),
            str(match.get("title") or "").lower(),
        ),
    )
    matches = matches[:limit]
    return {
        "matches": matches,
        "total": len(tracks),
        "limit": limit,
        "target": str(payload.get("target") or ""),
        "error": "",
    }


def batch_target_from_payload(item: dict[str, Any], index: int) -> BatchTarget:
    """把 Web 请求里的目标项转换成 BatchTarget。"""
    target = BatchTarget(
        query=str(item.get("query") or "").strip(),
        track_id=str(item.get("trackId") or item.get("track_id") or "").strip(),
        title=str(item.get("title") or "").strip(),
        artist=str(item.get("artist") or item.get("artists") or "").strip(),
        album=str(item.get("album") or "").strip(),
        target=str(item.get("target") or "").strip(),
    )
    if not target.target:
        raise ValueError(f"第 {index} 项缺少目标缓存版本")
    if not any((target.query, target.track_id, target.title, target.artist, target.album)):
        raise ValueError(f"第 {index} 项缺少歌曲选择条件")
    return target


def batch_preflight_status_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    """统计各预检状态的数量。"""
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("status") or "unknown")
        counts[status] = counts.get(status, 0) + 1
    return counts


def preflight_batch_targets(payload: dict[str, Any]) -> dict[str, Any]:
    """批量预检多个目标歌曲。"""
    cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR).resolve()
    entries_db = cache_dir / "entries.db"
    if not entries_db.exists():
        return {
            "rows": [],
            "total": 0,
            "ok": False,
            "counts": {},
            "error": f"缓存目录里没有 entries.db: {cache_dir}",
        }
    raw_targets = payload.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        return {
            "rows": [],
            "total": 0,
            "ok": False,
            "counts": {},
            "error": "请提供至少一个目标歌曲",
        }
    limit = int(payload.get("limit") or 200)
    limit = min(max(limit, 1), 500)
    targets = [
        batch_target_from_payload(item, index)
        for index, item in enumerate(raw_targets[:limit], start=1)
        if isinstance(item, dict)
    ]
    options = BatchTargetOptions(cache_dir=cache_dir)
    rows = [
        batch_preflight_target(index, target, options)
        for index, target in enumerate(targets, start=1)
    ]
    counts = batch_preflight_status_counts(rows)
    return {
        "rows": rows,
        "total": len(rows),
        "limit": limit,
        "truncated": len(raw_targets) > limit,
        "ok": all(row.get("status_code") == 0 for row in rows),
        "counts": counts,
        "error": "",
    }


def build_preflight_payload(*, force: bool = False) -> dict[str, Any]:
    """汇总环境自检结果（带短 TTL 缓存）。"""
    global preflight_cache

    with preflight_lock:
        now = time.time()
        if not force and preflight_cache and now - preflight_cache[0] < PREFLIGHT_CACHE_TTL_SECONDS:
            return preflight_cache[1]

        cache_dir = DEFAULT_CACHE_DIR.expanduser().resolve()
        output_dir = DEFAULT_OUTPUT_DIR.expanduser().resolve()
        device_node = resolve_device_node_path().resolve()
        node_path = runtime_which("node")
        mp3_transcoder = find_mp3_transcoder()

        try:
            sources = scan_sources(cache_dir)
        except Exception as exc:
            sources = {
                "rows": [],
                "total": 0,
                "exportable": 0,
                "uncachedHigher": 0,
                "error": str(exc),
            }

        dependency_report = ensure_dependencies(auto_install=False)
        entries_found = (cache_dir / "entries.db").exists()
        checks = [
            check_item(
                "缓存",
                entries_found,
                "已找到本机 SodaMusic 缓存索引" if entries_found else "未找到本机缓存索引",
                cache_dir,
            ),
            check_item(
                "解密模块",
                device_node.exists(),
                "已从 SodaMusic 应用内找到 device.node" if device_node.exists() else "未在已安装应用内找到 device.node",
                device_node,
            ),
            check_item(
                "Node",
                bool(node_path),
                "可加载 SodaMusic 解密模块" if node_path else "缺少 node，无法解码加密缓存",
                Path(node_path) if node_path else None,
            ),
            check_item(
                "转码",
                bool(mp3_transcoder),
                "可转码 MP3/FLAC" if mp3_transcoder else "未安装 ffmpeg，MP3/FLAC 选项会禁用",
                Path(mp3_transcoder) if mp3_transcoder else None,
            ),
        ]
        payload = {
            "apiVersion": WEB_API_VERSION,
            "ready": bool(sources["exportable"] and device_node.exists() and node_path),
            "cacheDir": str(cache_dir),
            "outputDir": str(output_dir),
            "deviceNode": str(device_node),
            "checks": checks,
            "warnings": dependency_report.warnings,
            "errors": dependency_report.errors,
            "sources": sources,
            "mp3Bitrate": DEFAULT_MP3_BITRATE_KBPS,
            "mp3TranscoderFound": bool(mp3_transcoder),
            "nodeFound": bool(node_path),
            "platform": sys.platform,
            "script": str(EXPORTER_SCRIPT),
        }
        preflight_cache = (now, payload)
        return payload


def preflight_status_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """精简版预检结果（供启动器轮询就绪状态）。"""
    sources = payload.get("sources") if isinstance(payload.get("sources"), dict) else {}
    return {
        **{key: value for key, value in payload.items() if key != "sources"},
        "sources": {
            "total": sources.get("total", 0),
            "exportable": sources.get("exportable", 0),
            "uncachedHigher": sources.get("uncachedHigher", 0),
            "indexedQualities": sources.get("indexedQualities", []),
            "cachedQualities": sources.get("cachedQualities", []),
            "error": sources.get("error", ""),
        },
    }
