"""音频格式嗅探与导出扩展名决策。"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable

# 文件头读取缓存：缓存文件常位于外置盘，单次 32 字节随机读约 60ms，
# 而一次预检/扫描会对同一个文件反复嗅探，按 (路径, 大小, mtime) 记忆化。
_HEAD_CACHE_LIMIT = 4096
_head_cache: dict[tuple[str, int, int], bytes] = {}
_head_cache_lock = threading.Lock()
# 外置盘随机小读的延迟主要来自寻道/唤醒，并发读取能显著缩短整体耗时
_HEAD_WARM_WORKERS = 32


def _read_head(path: Path) -> bytes:
    """读取文件前 32 字节（带进程内缓存，文件变化后自动失效）。"""
    try:
        stat = path.stat()
    except OSError:
        return b""
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _head_cache_lock:
        cached = _head_cache.get(key)
    if cached is not None:
        return cached

    with path.open("rb") as fh:
        head = fh.read(32)

    with _head_cache_lock:
        if len(_head_cache) >= _HEAD_CACHE_LIMIT:
            _head_cache.clear()
        _head_cache[key] = head
    return head


def warm_head_cache(paths: Iterable[Path], *, workers: int = _HEAD_WARM_WORKERS) -> None:
    """并发预热文件头缓存，减少后续逐个嗅探的等待。"""
    pending: list[Path] = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        with _head_cache_lock:
            if key in _head_cache:
                continue
        pending.append(path)
    if not pending:
        return
    with ThreadPoolExecutor(max_workers=min(workers, len(pending))) as pool:
        list(pool.map(_read_head, pending))


def looks_like_mp3_frame(head: bytes) -> bool:
    """MP3 帧同步字判断（0xFFEx）。"""
    return len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0


def sniff_extension(path: Path, indexed_vtype: str | None, codec: str | None) -> str:
    """根据文件头推断真实容器类型，索引信息仅作兜底。"""
    head = _read_head(path)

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
