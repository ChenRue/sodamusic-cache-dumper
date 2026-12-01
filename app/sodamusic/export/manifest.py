"""导出清单写入（manifest.json / manifest.csv）。"""

from __future__ import annotations

import csv
import json
from dataclasses import fields as dataclass_fields
from pathlib import Path

from sodamusic.export.models import ExportRecord


def write_manifests(output_dir: Path, rows: list[ExportRecord], dry_run: bool) -> None:
    """写出 JSON 与 CSV 清单；dry-run 时文件名带 .dry-run 后缀。

    CSV 使用 UTF-8 BOM，方便 Excel 直接打开中文。
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_json = output_dir / ("manifest.dry-run.json" if dry_run else "manifest.json")
    manifest_csv = output_dir / ("manifest.dry-run.csv" if dry_run else "manifest.csv")

    data = [row.as_dict() for row in rows]
    manifest_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    fieldnames = list(data[0].keys()) if data else [f.name for f in dataclass_fields(ExportRecord)]
    with manifest_csv.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)
