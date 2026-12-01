"""SodaMusic device.node 定位与 spade 密钥解析。

工具不会携带或分发 device.node，只在本机已安装的汽水音乐应用里查找并调用。
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from sodamusic.utils import compact_error


def sodamusic_app_candidates() -> list[Path]:
    """按平台列出汽水音乐应用的可能安装位置。"""
    if sys.platform == "darwin":
        return [
            Path("/Applications/汽水音乐.app"),
            Path.home() / "Applications/汽水音乐.app",
            Path("/Applications/SodaMusic.app"),
            Path.home() / "Applications/SodaMusic.app",
        ]
    if os.name == "nt":
        local_appdata = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        return [
            local_appdata / "Programs/SodaMusic",
            Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "SodaMusic",
        ]
    return [Path("/opt/SodaMusic")]


def device_node_candidates(app_path: Path) -> list[Path]:
    """在应用目录中推导 device.node 的可能路径（按 CPU 架构选择 unpacked 目录）。"""
    arch = platform.machine().lower()
    unpacked_name = "app-arm64.asar.unpacked" if arch == "arm64" else "app-x64.asar.unpacked"
    mac_candidates = [
        app_path / "Contents/Resources" / unpacked_name / "device.node",
        app_path / "Contents/Resources/app.asar.unpacked/device.node",
        app_path / "device.node",
    ]
    other_candidates = [
        app_path / "resources" / unpacked_name / "device.node",
        app_path / "resources/app.asar.unpacked/device.node",
        app_path / unpacked_name / "device.node",
        app_path / "device.node",
    ]
    # 只要路径看起来像 macOS .app 包，就优先按 macOS 布局查找
    prefer_mac = (
        sys.platform == "darwin"
        or app_path.suffix.lower() == ".app"
        or (app_path / "Contents").is_dir()
    )
    if prefer_mac:
        ordered = mac_candidates + other_candidates
    else:
        ordered = other_candidates + mac_candidates
    deduped: list[Path] = []
    seen: set[Path] = set()
    for candidate in ordered:
        if candidate in seen:
            continue
        seen.add(candidate)
        deduped.append(candidate)
    return deduped


def default_device_node_path(app_path: Path | None = None) -> Path:
    """返回第一个存在的 device.node 路径（都不存在时返回首个候选）。"""
    app_paths = [app_path] if app_path is not None else sodamusic_app_candidates()
    candidates = [
        candidate
        for candidate_app_path in app_paths
        for candidate in device_node_candidates(candidate_app_path)
    ]
    return next((candidate for candidate in candidates if candidate.exists()), candidates[0])


def resolve_device_node_path(value: Path | str | None = None) -> Path:
    """把用户传入的路径解析成 device.node 文件路径。"""
    if value is None or not str(value).strip():
        return default_device_node_path()
    path = Path(value).expanduser()
    if path.name == "device.node" or (path.exists() and path.is_file()):
        return path
    # 传入的是应用目录时，继续在目录内查找
    return default_device_node_path(path)


def decode_spade(spade: str, device_node: Path) -> str:
    """调用 device.node 解码单个 spade，返回 32 位十六进制密钥。"""
    script = """
const deviceNode = process.argv[1];
const spade = process.argv[2];
const device = require(deviceNode);
process.stdout.write(String(device.decodeSpade(spade)));
"""
    result = subprocess.run(
        ["node", "-e", script, str(device_node), spade],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = compact_error(result.stderr or result.stdout)
        raise RuntimeError(message or "device.node decodeSpade failed")
    key_hex = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}", key_hex):
        raise RuntimeError(f"decodeSpade returned an unexpected key: {key_hex!r}")
    return key_hex.lower()


def decode_spades(spades: list[str], device_node: Path) -> dict[str, str]:
    """批量解码 spade（单次启动 node，减少进程开销）。"""
    unique_spades = list(dict.fromkeys(spade for spade in spades if spade))
    if not unique_spades:
        return {}

    script = """
const deviceNode = process.argv[1];
const spades = JSON.parse(process.argv[2]);
const device = require(deviceNode);
const result = {};
for (const spade of spades) {
  result[spade] = String(device.decodeSpade(spade));
}
process.stdout.write(JSON.stringify(result));
"""
    result = subprocess.run(
        ["node", "-e", script, str(device_node), json.dumps(unique_spades)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = compact_error(result.stderr or result.stdout)
        raise RuntimeError(message or "device.node batch decodeSpade failed")

    try:
        decoded = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("device.node batch decodeSpade returned invalid JSON") from exc

    keys: dict[str, str] = {}
    for spade, key_hex in decoded.items():
        if not re.fullmatch(r"[0-9a-fA-F]{32}", str(key_hex)):
            raise RuntimeError(f"decodeSpade returned an unexpected key: {key_hex!r}")
        keys[spade] = str(key_hex).lower()
    return keys
