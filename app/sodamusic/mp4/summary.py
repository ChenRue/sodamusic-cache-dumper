"""MP4 加密信息诊断：判断是否为 CENC 加密并提取方案/密钥 ID。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sodamusic.mp4.boxes import iter_mp4_boxes, mp4_child_start


def has_encrypted_mp4_sample_entry(path: Path) -> bool:
    """快速判断前 1 MiB 是否包含加密采样描述（enca/encv + sinf）。"""
    with path.open("rb") as fh:
        head = fh.read(1024 * 1024)

    return (b"enca" in head or b"encv" in head) and b"sinf" in head


def mp4_encryption_summary(path: Path) -> dict[str, Any]:
    """扫描 MP4 盒子，汇总加密方案、密钥 ID 以及是否存在 senc。"""
    with path.open("rb") as fh:
        data = fh.read(1024 * 1024)

    summary: dict[str, Any] = {
        "sample_entry": "",
        "original_format": "",
        "scheme": "",
        "key_id": "",
        "has_sample_encryption": False,
    }

    def walk(start: int, end: int) -> None:
        for offset, size, box_type, header_size in iter_mp4_boxes(data, start, end):
            payload_start = offset + header_size
            payload_end = offset + size
            if box_type in {"enca", "encv"}:
                summary["sample_entry"] = box_type
            elif box_type == "frma" and payload_start + 4 <= payload_end:
                summary["original_format"] = data[payload_start : payload_start + 4].decode(
                    "latin1", "replace"
                )
            elif box_type == "schm" and payload_start + 12 <= payload_end:
                # schm: version/flags(4) + scheme_type(4) + scheme_version(4)
                summary["scheme"] = data[payload_start + 4 : payload_start + 8].decode(
                    "latin1", "replace"
                )
            elif box_type == "tenc" and payload_end - payload_start >= 20:
                # tenc 尾部 16 字节为默认密钥 ID
                summary["key_id"] = data[payload_end - 16 : payload_end].hex()
            elif box_type == "senc":
                summary["has_sample_encryption"] = True

            child_start = mp4_child_start(box_type, offset, header_size)
            if child_start is not None and child_start < payload_end:
                walk(child_start, payload_end)

    walk(0, len(data))
    return summary
