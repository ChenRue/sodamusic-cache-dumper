"""全局配置：目录定位、默认路径与共享常量。

所有模块都从这里读取路径与常量，避免各自拼装相对路径。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


# app 目录（本文件位于 app/sodamusic/config.py）
APP_DIR = Path(__file__).resolve().parents[1]
# 项目根目录（soda-music-cache-dumper/）
PROJECT_ROOT = APP_DIR.parent
# 前端构建产物目录，由 Web 服务静态托管
DIST_DIR = PROJECT_ROOT / "dist"
# Python 依赖清单（位于项目根目录）
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"

# 供子进程调用的脚本绝对路径（Web 服务与工作流都会 spawn 这些入口）
EXPORTER_SCRIPT = APP_DIR / "exporter.py"
ANALYZER_SCRIPT = APP_DIR / "analyzer.py"
WATCHER_SCRIPT = APP_DIR / "watcher.py"
TARGET_SCRIPT = APP_DIR / "target.py"
WEB_SERVER_SCRIPT = APP_DIR / "web_server.py"
CAPTURE_SWIFT_SOURCE = APP_DIR / "capture_audio.swift"


def default_cache_dir() -> Path:
    """按平台返回汽水音乐默认缓存目录。"""
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/SodaMusic/LunaCacheV2"
    if os.name == "nt":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
        return appdata / "SodaMusic/LunaCacheV2"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "SodaMusic/LunaCacheV2"


def default_output_dir() -> Path:
    """默认导出目录。"""
    return Path.home() / "Music/SodaMusic Export"


DEFAULT_CACHE_DIR = default_cache_dir()
DEFAULT_OUTPUT_DIR = default_output_dir()

# msgpackr 记录扩展标记，SodaMusic 的 entries.db 用它描述字段名
RECORD_MARKER = b"\xd4\x72\x40"

DEFAULT_MP3_BITRATE_KBPS = 192
# 解码验证只取前若干秒，避免整轨解码拖慢导出
DECODE_TEST_SECONDS = 1

# 封面下载限制：短超时 + 少量重试，避免拖住导出流程
IMAGE_DOWNLOAD_TIMEOUT_SECONDS = 5
MAX_COVER_DOWNLOAD_ATTEMPTS = 4
MAX_COVER_BYTES = 5 * 1024 * 1024
IMAGE_REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": "https://music.douyin.com/",
}

# 允许的导出格式
ALLOWED_EXPORT_FORMATS = {"playable", "mp3", "flac", "original"}

# 品质排序权重：数值越大越优先
QUALITY_RANK = {
    "lossless": 60,
    "hi_res": 50,
    "spatial": 40,
    "highest": 30,
    "higher": 20,
    "medium": 10,
}

# 监听工作流默认参数
DEFAULT_STABLE_SECONDS = 1.0
# 等待类流程每隔多少秒输出一次心跳日志，避免长时间无输出看起来像卡死
WAIT_HEARTBEAT_SECONDS = 30.0

# Web API 版本号，前端据此判断服务是否匹配
WEB_API_VERSION = 6
