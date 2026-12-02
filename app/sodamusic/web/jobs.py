"""后台导出任务管理：进程启动、日志采集、进度解析与清理。"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sodamusic.config import APP_DIR


@dataclass
class ExportJob:
    """一个后台导出/目标任务的运行时状态。"""

    id: str
    command: list[str]
    cache_dir: str
    output_dir: str
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    status: str = "running"
    returncode: int | None = None
    logs: list[str] = field(default_factory=list)
    error: str = ""
    process: subprocess.Popen[str] | None = None
    selection_file: Path | None = None


jobs: dict[str, ExportJob] = {}
jobs_lock = threading.Lock()


STARTUP_LOG_LINE = "任务已启动，正在扫描本地缓存索引…"


def job_phase_from_line(line: str) -> tuple[str, str] | None:
    """把子进程日志行翻译成前端展示的阶段文案。"""
    if line.startswith("任务已启动"):
        return "starting", "正在扫描本地缓存索引"
    if line.startswith("本地索引里还没有匹配歌曲") or line == "no matching track in local index yet":
        return "waiting-index", "等待本地索引出现"
    if line.startswith("目标品质不在本地索引里") or "requested quality is not in the local index" in line:
        return "waiting-index", "等待目标品质进入本地索引"
    if "target quality is indexed but not cached yet" in line:
        return "waiting-cache", "等待目标品质写入本地缓存"
    if line.startswith("matched cached item(s), waiting for cache size to match indexed size"):
        return "waiting-cache-complete", "等待缓存文件写完整"
    if line.startswith("matched cached item(s), waiting for file size to stay unchanged"):
        return "waiting-cache-stable", "等待缓存文件稳定"
    if line.startswith("Running exporter:"):
        return "exporting", "正在导出目标缓存"
    if line.startswith("Preparing records:") or line.startswith("Progress:"):
        return "exporting", "正在处理缓存"
    return None


def parse_job_metrics(logs: list[str]) -> dict[str, int | str]:
    """从日志中解析进度指标（总数/当前/成功/跳过/阶段）。"""
    total = 0
    current = 0
    exported = 0
    skipped = 0
    phase = ""
    message = ""

    for line in logs:
        parsed_phase = job_phase_from_line(line)
        if parsed_phase:
            phase, message = parsed_phase

        prepare = re.match(r"^Preparing records:\s+(\d+)", line)
        if prepare:
            total = int(prepare.group(1))

        progress = re.match(r"^Progress:\s+(\d+)/(\d+)\s+([\w-]+):", line)
        if progress:
            current = int(progress.group(1))
            total = int(progress.group(2))
            if progress.group(3) == "exported":
                exported += 1
            elif progress.group(3) == "skipped":
                skipped += 1

        exported_line = re.match(r"^Exported files:\s+(\d+)", line)
        if exported_line:
            exported = int(exported_line.group(1))

        skipped_line = re.match(r"^Skipped files:\s+(\d+)", line)
        if skipped_line:
            skipped = int(skipped_line.group(1))

    return {
        "total": total,
        "current": current,
        "exported": exported,
        "skipped": skipped,
        "phase": phase,
        "message": message,
    }


def job_snapshot(job: ExportJob) -> dict[str, Any]:
    """给前端的任务快照（日志只回传最后 500 行）。"""
    return {
        "id": job.id,
        "status": job.status,
        "returncode": job.returncode,
        "cacheDir": job.cache_dir,
        "outputDir": job.output_dir,
        "startedAt": job.started_at,
        "finishedAt": job.finished_at,
        "logs": job.logs[-500:],
        "metrics": parse_job_metrics(job.logs),
        "error": job.error,
    }


COMPLETED_JOB_MAX_AGE_SECONDS = 3600  # 已完成任务最多保留 1 小时
COMPLETED_JOB_MAX_COUNT = 50


def latest_job_snapshot() -> dict[str, Any] | None:
    """最近一次任务的快照，供页面刷新后恢复进度显示。"""
    with jobs_lock:
        latest = max(jobs.values(), key=lambda job: job.started_at, default=None)
        return job_snapshot(latest) if latest else None


def cleanup_old_jobs() -> None:
    """按时间与数量上限清理已完成任务，避免内存无限增长。"""
    now = time.time()
    with jobs_lock:
        completed_jobs = [
            (jid, j)
            for jid, j in jobs.items()
            if j.status in ("completed", "failed") and j.finished_at is not None
        ]
        for jid, job in completed_jobs:
            if now - (job.finished_at or 0) > COMPLETED_JOB_MAX_AGE_SECONDS:
                del jobs[jid]

        remaining_completed = [
            (jid, j)
            for jid, j in jobs.items()
            if j.status in ("completed", "failed") and j.finished_at is not None
        ]
        if len(remaining_completed) > COMPLETED_JOB_MAX_COUNT:
            remaining_completed.sort(key=lambda item: item[1].finished_at or 0)
            for jid, _ in remaining_completed[:-COMPLETED_JOB_MAX_COUNT]:
                del jobs[jid]


def run_job(job: ExportJob) -> None:
    """在线程中运行子进程并逐行收集输出，结束时清理临时 selection 文件。"""
    try:
        # 子进程解析 entries.db 可能耗时较久，先写入一行启动日志，避免前端长时间空白
        with jobs_lock:
            job.logs.append(STARTUP_LOG_LINE)
        process = subprocess.Popen(
            job.command,
            cwd=APP_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        with jobs_lock:
            job.process = process

        assert process.stdout is not None
        for line in process.stdout:
            with jobs_lock:
                job.logs.append(line.rstrip())

        returncode = process.wait()
        with jobs_lock:
            job.returncode = returncode
            job.status = "completed" if returncode == 0 else "failed"
            job.finished_at = time.time()
    except Exception as exc:
        with jobs_lock:
            job.status = "failed"
            job.error = str(exc)
            job.logs.append(traceback.format_exc())
            job.finished_at = time.time()
    finally:
        if job.selection_file:
            job.selection_file.unlink(missing_ok=True)
        cleanup_old_jobs()
