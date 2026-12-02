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
    filtered_records,
    indexed_candidate_matches,
    media_label,
    parse_target_label,
)
from sodamusic.analyze.report import (
    analyze_records,
    filter_report,
    indexed_item_summary,
)
from sodamusic.cache.records import (
    parse_entries,
    video_items,
)
from sodamusic.cache.sources import source_rows
from sodamusic.config import (
    DEFAULT_CACHE_DIR,
    DEFAULT_MP3_BITRATE_KBPS,
    DEFAULT_OUTPUT_DIR,
    EXPORTER_SCRIPT,
    WEB_API_VERSION,
)
from sodamusic.dependencies import ensure_dependencies, which as runtime_which
from sodamusic.media.sniff import warm_head_cache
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

# 正在后台执行的扫描：缓存文件常在外置盘，一次扫描可能要十几秒，
# 预检不应阻塞等待；这里用单飞（single-flight）避免并发请求重复扫描。
_scan_pending: set[str] = set()
_scan_events: dict[str, threading.Event] = {}
_scan_state_lock = threading.Lock()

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
    # 缓存常在外置盘，先并发预热文件头，避免逐个嗅探时串行等待磁盘
    warm_head_cache(cache_dir.glob("*.bin"))
    rows = source_rows(records, cache_dir)
    # 音质标签直接从记录与已匹配候选中汇总，避免为此再跑一遍完整分析
    # （analyze_records 会对每个缓存文件再做一次 MP4 诊断，冷启动要多花一分钟）
    indexed_qualities = {
        media_label(indexed_item_summary(item, frozenset()))
        for record in records
        for item in video_items(record)
    }
    cached_qualities = {
        media_label(candidate)
        for row in rows
        for candidate in (row.get("cachedCandidates") or [])
    }
    return {
        "rows": rows,
        "total": len(rows),
        "exportable": sum(1 for row in rows if row.get("cacheUuid")),
        "uncachedHigher": sum(1 for row in rows if row.get("uncachedBest")),
        "indexedQualities": sorted(indexed_qualities),
        "cachedQualities": sorted(cached_qualities),
        "error": "",
    }


def scan_sources(cache_dir: Path) -> dict[str, Any]:
    """带 TTL 缓存的源扫描（阻塞直到结果可用）。"""
    key = str(Path(cache_dir).resolve())
    cached = _fresh_scan(key)
    if cached is not None:
        return cached
    # 交给后台线程扫描：并发请求会复用同一次扫描，避免重复解析 entries.db
    start_background_scan(cache_dir)
    with _scan_state_lock:
        event = _scan_events.get(key)
    if event is not None:
        event.wait()
    cached = _fresh_scan(key)
    if cached is not None:
        return cached
    result = _scan_sources_uncached(cache_dir)
    _store_scan(key, result)
    return result


def _fresh_scan(key: str) -> dict[str, Any] | None:
    """读取仍在有效期内的扫描结果。"""
    now = time.time()
    with _scan_cache_lock:
        cached = _scan_cache.get(key)
    if cached and now - cached[0] < SCAN_CACHE_TTL_SECONDS:
        return cached[1]
    return None


def _store_scan(key: str, result: dict[str, Any]) -> None:
    with _scan_cache_lock:
        _scan_cache[key] = (time.time(), result)


def start_background_scan(cache_dir: Path) -> None:
    """后台扫描缓存（同一目录只跑一个），完成后写入扫描缓存。"""
    resolved = Path(cache_dir).resolve()
    key = str(resolved)
    with _scan_state_lock:
        if key in _scan_pending:
            return
        done = threading.Event()
        _scan_pending.add(key)
        _scan_events[key] = done

    def run() -> None:
        try:
            result = _scan_sources_uncached(resolved)
        except Exception as exc:  # 后台线程不能把异常抛给调用方
            result = {
                "rows": [],
                "total": 0,
                "exportable": 0,
                "uncachedHigher": 0,
                "indexedQualities": [],
                "cachedQualities": [],
                "error": str(exc),
            }
        _store_scan(key, result)
        with _scan_state_lock:
            _scan_pending.discard(key)
            _scan_events.pop(key, None)
        done.set()

    threading.Thread(target=run, name="sodamusic-cache-scan", daemon=True).start()


def scanning_sources() -> dict[str, Any]:
    """扫描尚未完成时的占位结果。"""
    return {
        "rows": [],
        "total": 0,
        "exportable": 0,
        "uncachedHigher": 0,
        "indexedQualities": [],
        "cachedQualities": [],
        "scanning": True,
        "error": "",
    }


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
    track_filter = AnalyzeTrackFilter(
        query=str(payload.get("query") or "").strip(),
        track_id=str(payload.get("trackId") or payload.get("track_id") or "").strip(),
        title=str(payload.get("title") or "").strip(),
        artist=str(payload.get("artist") or "").strip(),
        album=str(payload.get("album") or "").strip(),
    )
    records = parse_entries(entries_db)
    # 先按关键词筛记录，只对命中的曲目做 MP4 诊断；
    # 否则每次搜索都要为全部缓存文件做一遍加密封装解析（冷启动要几十秒）。
    report = filter_report(analyze_records(filtered_records(records, track_filter), cache_dir), track_filter)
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

        # 环境检查只做轻量判断；缓存扫描放到后台，避免首次打开页面要等十几秒
        sources = _fresh_scan(str(cache_dir))
        scanning = sources is None
        if scanning:
            sources = scanning_sources()
        else:
            sources = {**sources, "scanning": False}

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
            # 就绪只看缓存索引与解密条件，不等完整扫描（扫描在后台补数量）
            "ready": bool(entries_found and device_node.exists() and node_path),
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
        # 扫描未完成时不缓存，下一次预检才能及时拿到最新数量
        preflight_cache = None if scanning else (now, payload)
        if scanning:
            # 先返回轻量结果，再在后台扫描，避免解析 entries.db 拖慢响应
            start_background_scan(cache_dir)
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
            "scanning": bool(sources.get("scanning")),
            "error": sources.get("error", ""),
        },
    }
