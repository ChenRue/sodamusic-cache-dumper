"""通用工具函数：错误信息裁剪、文件名清洗、唯一路径分配、外部工具查找。"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any


def compact_error(value: str, limit: int = 400) -> str:
    """把多行错误压成单行并截断，便于写入日志与清单。"""
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) <= limit:
        return value
    return f"{value[: limit - 3]}..."


def safe_filename(value: str, fallback: str = "Unknown") -> str:
    """清洗文件名中的非法字符，并压缩空白。"""
    value = re.sub(r"[\\/:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value or fallback


def unique_path(path: Path) -> Path:
    """若目标路径已存在，追加 "(2)"、"(3)" 等序号直到不冲突。"""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    index = 2
    while True:
        candidate = parent / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def reserve_unique_path(path: Path, reserved: set[Path]) -> Path:
    """在批量导出时预留唯一路径，兼顾磁盘上已存在的文件与本次已占用的名字。"""
    candidate = unique_path(path)
    if candidate not in reserved:
        reserved.add(candidate)
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    parent = candidate.parent
    index = 2
    while True:
        next_candidate = parent / f"{stem} ({index}){suffix}"
        if next_candidate not in reserved and not next_candidate.exists():
            reserved.add(next_candidate)
            return next_candidate
        index += 1


def unique_strings(values: list[str]) -> tuple[str, ...]:
    """去空白、去重并保持顺序。"""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = value.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return tuple(result)


def first_dict(*values: Any) -> dict[str, Any]:
    """返回第一个字典参数，否则返回空字典。"""
    for value in values:
        if isinstance(value, dict):
            return value
    return {}


def resolve_tool(command: str) -> str | None:
    """在补充 Homebrew 路径后查找外部命令，找不到返回 None。"""
    try:
        # 延迟导入，避免 utils 与 dependencies 之间形成循环依赖
        from sodamusic.dependencies import ensure_tool_path

        ensure_tool_path()
    except ImportError:
        pass
    return shutil.which(command)
