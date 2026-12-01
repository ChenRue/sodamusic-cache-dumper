"""歌词提取与格式归一化（KRC/逐字歌词转 LRC）。"""

from __future__ import annotations

import re
from typing import Any

from sodamusic.utils import first_dict


def format_lrc_time(milliseconds: int) -> str:
    """把毫秒格式化为 LRC 时间戳 mm:ss.xx。"""
    minutes = milliseconds // 60000
    seconds = (milliseconds % 60000) // 1000
    centiseconds = (milliseconds % 1000) // 10
    return f"{minutes:02}:{seconds:02}.{centiseconds:02}"


def krc_to_lrc(content: str) -> str:
    """把 KRC（[起始,时长] 与 <字偏移,时长,0>）转换成标准 LRC。"""
    lines: list[str] = []
    for raw_line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        match = re.match(r"^\[(\d+),\d+\](.*)$", line)
        if not match:
            lines.append(line)
            continue
        # 去掉逐字时间标签，只保留整行文本
        text = re.sub(r"<\d+,\d+,\d+>", "", match.group(2)).strip()
        if text:
            lines.append(f"[{format_lrc_time(int(match.group(1)))}]{text}")
    return "\n".join(lines)


def normalize_lyrics(content: str, lyric_type: str = "") -> str:
    """统一换行；识别到 KRC 时转换为 LRC。"""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ""
    if lyric_type.lower() == "krc" or re.search(r"(?m)^\[\d+,\d+\]", normalized):
        return krc_to_lrc(normalized)
    return normalized


def looks_like_lyric_text(value: str) -> bool:
    """判断字符串是否像歌词：索引里有些 lyrics 字段其实只存了 resourceId。"""
    text = value.strip()
    if not text:
        return False
    # 形如 v10ad6g5... 的资源 id 不含空格/时间戳，直接排除
    if " " not in text and "\n" not in text and "\t" not in text and not text.startswith("["):
        return False
    return True


def lyrics_from_value(value: Any) -> str:
    """从歌词字段中取出可用文本。"""
    if isinstance(value, str):
        if not looks_like_lyric_text(value):
            return ""
        return normalize_lyrics(value)
    if not isinstance(value, dict):
        return ""
    for key in ("content", "lrc", "lyric", "original_lyric", "originalLyric"):
        raw = value.get(key)
        if isinstance(raw, str) and looks_like_lyric_text(raw):
            return normalize_lyrics(raw, str(value.get("type") or ""))
    return ""


def extract_lyrics(record: dict[str, Any]) -> str:
    """从记录中提取歌词文本。"""
    info = record.get("info") or {}
    detail = info.get("mediaDetail") or {}
    response = first_dict(detail.get("response"))
    for value in (detail.get("lyrics"), response.get("lyric")):
        lyrics = lyrics_from_value(value)
        if lyrics:
            return lyrics
    return ""
