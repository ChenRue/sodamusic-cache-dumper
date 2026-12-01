#!/usr/bin/env python3
"""导出入口：把本地缓存的汽水音乐音频导出为可播放文件。

实际实现在 sodamusic 包中，这里只做入口转发，保持 `python3 app/exporter.py` 可用。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 直接以脚本方式运行时，确保能导入同目录下的 sodamusic 包
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.export_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
