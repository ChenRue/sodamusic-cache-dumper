"""封面地址解析与下载。

下载行为刻意保守：短超时、有限重试、5 MiB 上限，并缓存结果避免重复请求。
"""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from sodamusic.cache.records import find_track
from sodamusic.config import (
    IMAGE_DOWNLOAD_TIMEOUT_SECONDS,
    IMAGE_REQUEST_HEADERS,
    MAX_COVER_BYTES,
    MAX_COVER_DOWNLOAD_ATTEMPTS,
)
from sodamusic.utils import compact_error, first_dict, unique_strings


@dataclass(frozen=True)
class CoverImage:
    data: bytes
    mime_type: str


# 下载结果缓存：命中 CoverImage 为成功，命中 str 为上次的错误信息
_cover_cache_lock = threading.Lock()
COVER_IMAGE_CACHE: dict[str, CoverImage | str] = {}


def image_url_root(base_url: str, uri: str) -> str:
    """把图片根地址与相对 uri 拼成完整地址。"""
    base_url = base_url.strip()
    uri = uri.strip()
    if not uri:
        return base_url
    if uri.startswith(("http://", "https://")):
        return uri
    if base_url.endswith("/") or uri.startswith("/"):
        return f"{base_url}{uri.lstrip('/')}"
    return f"{base_url}/{uri}"


def cover_urls_from_value(value: Any) -> tuple[str, ...]:
    """从多种封面字段结构里推导出候选下载地址（含不同尺寸后缀）。"""
    if isinstance(value, str):
        return (value.strip(),) if value.strip().startswith(("http://", "https://")) else ()
    if not isinstance(value, dict):
        return ()

    direct_urls: list[str] = []
    for key in ("url", "cover_url", "download_url"):
        raw = value.get(key)
        if isinstance(raw, str) and raw.strip().startswith(("http://", "https://")):
            direct_urls.append(raw.strip())

    raw_urls = value.get("urls") or value.get("url_list") or value.get("urlList") or []
    if isinstance(raw_urls, str):
        raw_urls = [raw_urls]
    if not isinstance(raw_urls, list):
        raw_urls = []

    uri = str(value.get("uri") or "").strip()
    template_prefix = str(value.get("template_prefix") or "").strip()
    roots = [
        image_url_root(str(raw_url), uri)
        for raw_url in raw_urls
        if isinstance(raw_url, str) and raw_url.strip().startswith(("http://", "https://"))
    ]

    candidates: list[str] = [*direct_urls]
    if uri:
        # 常见尺寸后缀优先，最后回退到原始地址
        candidates.extend(f"{root}~300x300.image" for root in roots)
        candidates.extend(f"{root}~noop.image" for root in roots)
        if template_prefix:
            candidates.extend(f"{root}~{template_prefix}-image.image" for root in roots)
        candidates.extend(roots)
    else:
        candidates.extend(roots)

    return unique_strings(candidates)


def extract_cover_urls(record: dict[str, Any]) -> tuple[str, ...]:
    """从记录各层结构中收集封面候选地址。"""
    info = record.get("info") or {}
    detail = info.get("mediaDetail") or {}
    playable = first_dict(detail.get("playable"))
    playable_track = first_dict(playable.get("track"))
    response = first_dict(detail.get("response"))
    response_track = first_dict(response.get("track"))
    track = find_track(record) or {}

    values = [
        playable.get("cover_url"),
        first_dict(playable.get("album")).get("url_cover"),
        first_dict(playable_track.get("album")).get("url_cover"),
        first_dict(response_track.get("album")).get("url_cover"),
        first_dict(track.get("album")).get("url_cover"),
    ]
    urls: list[str] = []
    for value in values:
        urls.extend(cover_urls_from_value(value))
    return unique_strings(urls)


def infer_image_mime_type(data: bytes, content_type: str = "") -> str:
    """按文件头判断图片类型，未知类型返回空串。"""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    normalized_content_type = content_type.split(";", 1)[0].strip().lower()
    if normalized_content_type in {"image/jpeg", "image/png", "image/webp"}:
        return normalized_content_type
    return ""


def download_cover_image(urls: tuple[str, ...]) -> tuple[CoverImage | None, str]:
    """依次尝试候选地址下载封面，返回 (图片, 错误信息)。"""
    last_error = ""
    for url in urls[:MAX_COVER_DOWNLOAD_ATTEMPTS]:
        with _cover_cache_lock:
            cached = COVER_IMAGE_CACHE.get(url)
        if isinstance(cached, CoverImage):
            return cached, ""
        if isinstance(cached, str):
            last_error = cached
            continue

        try:
            request = urllib.request.Request(url, headers=IMAGE_REQUEST_HEADERS)
            with urllib.request.urlopen(request, timeout=IMAGE_DOWNLOAD_TIMEOUT_SECONDS) as response:
                content_type = response.headers.get("Content-Type", "")
                content_length = response.headers.get("Content-Length")
                if content_length:
                    try:
                        if int(content_length) > MAX_COVER_BYTES:
                            raise RuntimeError("image is larger than 5 MiB")
                    except ValueError:
                        pass
                # 多读 1 字节用于判断是否超限
                data = response.read(MAX_COVER_BYTES + 1)
        except (OSError, RuntimeError, urllib.error.URLError) as exc:
            last_error = compact_error(str(exc))
            with _cover_cache_lock:
                COVER_IMAGE_CACHE[url] = last_error
            continue

        if len(data) > MAX_COVER_BYTES:
            last_error = "image is larger than 5 MiB"
            with _cover_cache_lock:
                COVER_IMAGE_CACHE[url] = last_error
            continue
        mime_type = infer_image_mime_type(data, content_type)
        if not mime_type:
            last_error = f"unsupported image response: {content_type or 'unknown content type'}"
            with _cover_cache_lock:
                COVER_IMAGE_CACHE[url] = last_error
            continue

        image = CoverImage(data=data, mime_type=mime_type)
        with _cover_cache_lock:
            COVER_IMAGE_CACHE[url] = image
        return image, ""
    return None, last_error
