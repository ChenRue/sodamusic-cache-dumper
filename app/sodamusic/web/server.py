"""本地 HTTP 服务：托管前端静态文件并提供 JSON API。

服务默认绑定 127.0.0.1，只做「校验 + 拼命令 + 起子进程」，业务逻辑仍在 CLI 脚本里。
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import threading
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sodamusic.config import DEFAULT_CACHE_DIR, DEFAULT_OUTPUT_DIR, DIST_DIR, WEB_API_VERSION
from sodamusic.dependencies import ensure_dependencies, ensure_tool_path
from sodamusic.web.jobs import (
    ExportJob,
    job_snapshot,
    jobs,
    jobs_lock,
    latest_job_snapshot,
    run_job,
)
from sodamusic.web.payload import (
    as_bool,
    as_path,
    build_command,
    build_target_command,
    validate_payload,
    validate_target_payload,
)
from sodamusic.web.preflight import (
    build_preflight_payload,
    preflight_batch_targets,
    preflight_status_payload,
    scan_sources,
    search_target_tracks,
)


STATIC_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".map": "application/json",
}

MAX_REQUEST_BODY_BYTES = 1 * 1024 * 1024


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    """返回 JSON 响应。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def text_response(handler: BaseHTTPRequestHandler, status: int, body: bytes, content_type: str) -> None:
    """返回原始字节响应（静态文件）。"""
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    """读取并解析 JSON 请求体，带长度上限保护。"""
    raw_length = handler.headers.get("Content-Length") or "0"
    try:
        length = int(raw_length)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid Content-Length") from exc
    if length < 0:
        raise ValueError("invalid Content-Length")
    if length == 0:
        return {}
    if length > MAX_REQUEST_BODY_BYTES:
        raise ValueError("request body too large")
    body = handler.rfile.read(length)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("request body must be UTF-8") from exc
    return json.loads(text)


def open_path(path: str, create: bool = False) -> bool:
    """在文件管理器中打开路径（仅允许缓存目录与默认导出目录内）。"""
    target = Path(path).expanduser()
    try:
        target = target.resolve()
    except (OSError, RuntimeError):
        return False

    allowed_roots = {DEFAULT_CACHE_DIR.resolve(), DEFAULT_OUTPUT_DIR.resolve()}
    if not any(target == root or target.is_relative_to(root) for root in allowed_roots):
        return False

    if create and not target.exists():
        target.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        return False
    if sys.platform == "darwin":
        subprocess.run(["open", str(target)], check=False)
    elif os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    else:
        subprocess.run(["xdg-open", str(target)], check=False)
    return True


def start_job(command: list[str], cache_dir: str, output_dir: str, selection_file: Path | None) -> ExportJob:
    """登记并异步启动一个后台任务。"""
    job = ExportJob(
        id=uuid.uuid4().hex,
        command=command,
        cache_dir=cache_dir,
        output_dir=output_dir,
        selection_file=selection_file,
    )
    with jobs_lock:
        jobs[job.id] = job
    thread = threading.Thread(target=run_job, args=(job,), daemon=True)
    thread.start()
    return job


class Handler(BaseHTTPRequestHandler):
    server_version = "SodaMusicExportWeb/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        """关闭默认访问日志（输出由 SPA 与任务日志承载）。"""
        return

    def do_GET(self) -> None:
        request_path = urlsplit(self.path).path
        if request_path == "/":
            self.serve_static("index.html")
            return
        if request_path == "/api/health":
            # 轻量健康检查：不触发缓存扫描，启动器可据此秒级判定就绪
            json_response(self, HTTPStatus.OK, {"ok": True, "apiVersion": WEB_API_VERSION})
            return
        if request_path == "/api/defaults":
            json_response(self, HTTPStatus.OK, build_preflight_payload())
            return
        if request_path == "/api/preflight":
            json_response(self, HTTPStatus.OK, build_preflight_payload(force="force=1" in self.path))
            return
        if request_path == "/api/preflight-status":
            payload = build_preflight_payload(force="force=1" in self.path)
            json_response(self, HTTPStatus.OK, preflight_status_payload(payload))
            return
        if request_path == "/api/jobs":
            # 页面刷新后恢复最近一次任务的进度显示
            json_response(self, HTTPStatus.OK, {"job": latest_job_snapshot()})
            return
        if request_path.startswith("/api/jobs/"):
            job_id = request_path.rsplit("/", 1)[-1]
            with jobs_lock:
                job = jobs.get(job_id)
                payload = job_snapshot(job) if job else None
            if not payload:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "job not found"})
                return
            json_response(self, HTTPStatus.OK, payload)
            return
        if request_path.startswith("/static/"):
            self.serve_static(request_path.removeprefix("/static/"))
            return
        if request_path.startswith("/_next/"):
            self.serve_static(request_path.lstrip("/"))
            return
        if request_path.startswith("/favicon") or request_path == "/manifest.json" or request_path == "/robots.txt":
            self.serve_static(request_path.removeprefix("/"))
            return
        # 其余路径交给前端路由（静态导出 SPA 行为）
        self.serve_static("index.html")

    def do_POST(self) -> None:
        try:
            payload = read_json_body(self)
        except json.JSONDecodeError:
            json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return
        except ValueError as exc:
            json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/validate":
            json_response(self, HTTPStatus.OK, {"errors": validate_payload(payload)})
            return
        if self.path == "/api/sources":
            cache_dir = as_path(payload.get("cacheDir"), DEFAULT_CACHE_DIR).resolve()
            try:
                sources = scan_sources(cache_dir)
            except Exception as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if sources["error"]:
                json_response(self, HTTPStatus.BAD_REQUEST, {"errors": [sources["error"]]})
                return
            json_response(self, HTTPStatus.OK, sources)
            return
        if self.path == "/api/target-search":
            try:
                result = search_target_tracks(payload)
            except Exception as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if result["error"]:
                json_response(self, HTTPStatus.BAD_REQUEST, {"errors": [result["error"]]})
                return
            json_response(self, HTTPStatus.OK, result)
            return
        if self.path == "/api/batch-target-preflight":
            try:
                result = preflight_batch_targets(payload)
            except Exception as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if result["error"]:
                json_response(self, HTTPStatus.BAD_REQUEST, {"errors": [result["error"]]})
                return
            json_response(self, HTTPStatus.OK, result)
            return
        if self.path == "/api/jobs":
            errors = validate_payload(payload)
            if errors:
                json_response(self, HTTPStatus.BAD_REQUEST, {"errors": errors})
                return
            command, cache_dir, output_dir, selection_file = build_command(payload)
            job = start_job(command, cache_dir, output_dir, selection_file)
            json_response(self, HTTPStatus.CREATED, job_snapshot(job))
            return
        if self.path == "/api/target-jobs":
            errors = validate_target_payload(payload)
            if errors:
                json_response(self, HTTPStatus.BAD_REQUEST, {"errors": errors})
                return
            command, cache_dir, output_dir, selection_file = build_target_command(payload)
            job = start_job(command, cache_dir, output_dir, selection_file)
            json_response(self, HTTPStatus.CREATED, job_snapshot(job))
            return
        if self.path == "/api/open":
            path = str(payload.get("path") or "")
            create = as_bool(payload.get("create"))
            if open_path(path, create=create):
                json_response(self, HTTPStatus.OK, {"opened": True})
            else:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": f"path not found: {path}"})
            return
        json_response(self, HTTPStatus.NOT_FOUND, {"error": "not found"})

    def serve_static(self, relative: str) -> None:
        """安全地返回 dist 目录下的静态文件（阻止目录穿越）。"""
        target = (DIST_DIR / relative).resolve()
        static_root = DIST_DIR.resolve()
        if static_root not in target.parents and target != static_root:
            json_response(self, HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        if not target.exists() or not target.is_file():
            json_response(self, HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        content_type = STATIC_MIME_TYPES.get(target.suffix, "text/html; charset=utf-8")
        text_response(self, HTTPStatus.OK, target.read_bytes(), content_type)


def main() -> int:
    """启动 Web 服务（阻塞运行）。"""
    parser = argparse.ArgumentParser(description="Run the local SodaMusic export web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser automatically.")
    args = parser.parse_args()

    ensure_tool_path()
    dependency_report = ensure_dependencies(auto_install=False)
    for item in dependency_report.installed:
        print(f"已安装: {item}", flush=True)
    for warning in dependency_report.warnings:
        print(f"提示: {warning}", flush=True)
    if not dependency_report.ok:
        for error in dependency_report.errors:
            print(error, file=sys.stderr, flush=True)
        if dependency_report.missing:
            print(f"缺失依赖: {', '.join(dependency_report.missing)}", file=sys.stderr, flush=True)
        return 1

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}"
    print(f"SodaMusic export web UI: {url}", flush=True)
    print(f"Command: {shlex.join([sys.executable, str(Path(__file__).resolve()), '--port', str(args.port)])}", flush=True)
    if not args.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
