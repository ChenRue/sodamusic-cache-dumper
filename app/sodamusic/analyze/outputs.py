"""分析结果的落盘与控制台输出，以及派生的选择集/批量目标文件。"""

from __future__ import annotations

import csv
import json
import shlex
import sys
from pathlib import Path
from typing import Any

from sodamusic.analyze.matching import (
    cached_file_matches,
    media_label,
    parse_target_label,
)
from sodamusic.config import APP_DIR, DEFAULT_OUTPUT_DIR


def write_csv_report(path: Path, report: dict[str, Any]) -> None:
    """写出精简 CSV 报告（UTF-8 BOM）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "track_id",
                "title",
                "artists",
                "best_indexed",
                "best_indexed_cached",
                "best_cached",
                "cached_files",
                "indexed_candidates",
            ],
        )
        writer.writeheader()
        for item in report["items"]:
            writer.writerow(
                {
                    "track_id": item["trackId"],
                    "title": item["title"],
                    "artists": item["artists"],
                    "best_indexed": media_label(item["bestIndexed"] or {}),
                    "best_indexed_cached": item["bestIndexedCached"],
                    "best_cached": media_label(item["bestCached"] or {}),
                    "cached_files": "; ".join(item.get("cachedLabels") or []),
                    "indexed_candidates": "; ".join(item.get("indexedLabels") or []),
                }
            )


def selection_items_for_cached_quality(
    report: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
    output_format: str = "playable",
) -> list[dict[str, str]]:
    """把符合音质条件的已缓存文件整理成 exporter selection 条目。"""
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for track in report["items"]:
        matches = [
            item for item in track["cachedFiles"]
            if cached_file_matches(
                item,
                quality=quality,
                codec=codec,
                extension=extension,
            )
        ]
        if not matches:
            continue
        matches.sort(
            key=lambda item: (item.get("bitrate") or 0, item.get("sourceSize") or 0),
            reverse=True,
        )
        cache_uuid = str(matches[0].get("cacheUuid") or "")
        if cache_uuid and cache_uuid not in seen:
            seen.add(cache_uuid)
            items.append({"cache_uuid": cache_uuid, "format": output_format})
    return items


def write_selection_file(path: Path, items: list[dict[str, str]]) -> None:
    """写出 exporter 可读的 selection JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2), encoding="utf-8")


def batch_target_items(
    report: dict[str, Any],
    *,
    target: str = "",
    require_indexed: bool = True,
) -> list[dict[str, str]]:
    """把报告整理成 batch_target 可读的目标列表。"""
    items: list[dict[str, str]] = []
    target_quality, target_codec, target_extension = parse_target_label(target)
    for track in report["items"]:
        resolved_target = target
        if not resolved_target:
            resolved_target = media_label(track.get("bestIndexed") or {})
        if not resolved_target or resolved_target == "unknown":
            continue
        if require_indexed and any((target_quality, target_codec, target_extension)):
            indexed_matches = [
                item for item in track.get("indexedCandidates", [])
                if cached_file_matches(
                    item,
                    quality=target_quality,
                    codec=target_codec,
                    extension=target_extension,
                )
            ]
            if not indexed_matches:
                continue
        items.append(
            {
                "trackId": str(track.get("trackId") or ""),
                "title": str(track.get("title") or ""),
                "artist": str(track.get("artists") or ""),
                "album": str(track.get("album") or ""),
                "target": resolved_target,
            }
        )
    return [item for item in items if item["trackId"] and item["target"]]


def write_batch_target_file(path: Path, items: list[dict[str, str]]) -> None:
    """写出 batch_target 输入 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2), encoding="utf-8")


def print_summary(report: dict[str, Any]) -> None:
    """打印总体统计。"""
    print(f"Cache directory: {report['cacheDir']}")
    print(f"Parsed entries: {report['entries']}")
    print(f"Tracks: {report['tracks']}")
    if "filteredFromTracks" in report:
        print(f"Filtered from tracks: {report['filteredFromTracks']}")
    print(f"Tracks with local cache: {report['cachedTracks']}")
    print(f"Tracks whose best indexed quality is not cached: {report['tracksWithUncachedBest']}")
    print(f"Encrypted cache files: {report['encryptedCacheFiles']}")
    print(f"Cache files with spade material: {report['spadeCacheFiles']}")
    print("Indexed qualities:")
    for label, count in report["indexedByQuality"].items():
        print(f"  {label}: {count}")
    print("Cached qualities:")
    for label, count in report["cachedByQuality"].items():
        print(f"  {label}: {count}")


def print_track_matches(report: dict[str, Any], limit: int) -> None:
    """打印匹配到的曲目及索引/缓存音质。"""
    if not report["items"]:
        print("No matching tracks.")
        return
    print("Matching tracks:")
    rows = report["items"][:limit] if limit > 0 else report["items"]
    for track in rows:
        indexed = ", ".join(track.get("indexedLabels") or []) or "none"
        cached_versions = track.get("cachedVersions") or []
        cached = ", ".join(
            f"{item['label']}:{item['cacheUuid']}"
            for item in cached_versions
        ) or "none"
        print(
            f"  {track['trackId']} | {track['artists']} - {track['title']} | "
            f"indexed: {indexed} | cached: {cached}"
        )
    if limit > 0 and len(report["items"]) > limit:
        print(f"  ... {len(report['items']) - limit} more")


def watcher_command_for_track(
    track: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
    selection_out: Path | None = None,
    output_dir: Path | None = None,
    export_when_found: bool = True,
) -> str:
    """为单曲生成可直接复制的 watcher 命令。"""
    command = [
        sys.executable,
        str(APP_DIR / "watcher.py"),
        "--track-id",
        str(track["trackId"]),
    ]
    if quality and codec and not extension:
        command.extend(["--target", f"{quality}/{codec}"])
    elif quality or codec or extension:
        target_parts = [part for part in (quality, codec, extension) if part]
        if len(target_parts) >= 2:
            command.extend(["--target", "/".join(target_parts)])
        elif quality:
            command.extend(["--quality", quality])
        if codec and len(target_parts) < 2:
            command.extend(["--codec", codec])
    if extension:
        if not (quality and codec):
            command.extend(["--extension", extension])
    command.extend(["--require-indexed", "--require-single-track", "--stable-seconds", "1"])
    command.extend(["--selection-out", str(selection_out or Path("/tmp/sodamusic-target-selection.json"))])
    if export_when_found:
        command.append("--export-when-found")
        command.extend(["--output-dir", str(output_dir or DEFAULT_OUTPUT_DIR)])
    return " ".join(shlex.quote(part) for part in command)


def print_watcher_command(
    report: dict[str, Any],
    *,
    quality: str = "",
    codec: str = "",
    extension: str = "",
    selection_out: Path | None = None,
    output_dir: Path | None = None,
) -> None:
    """仅当「唯一匹配 + 指定音质」时打印 watcher 建议命令。"""
    if len(report["items"]) != 1 or not any((quality, codec, extension)):
        return
    print("Suggested watcher command:")
    print(
        watcher_command_for_track(
            report["items"][0],
            quality=quality,
            codec=codec,
            extension=extension,
            selection_out=selection_out,
            output_dir=output_dir,
        )
    )
