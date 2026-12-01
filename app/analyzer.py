#!/usr/bin/env python3
"""分析入口：只读查看本地缓存/索引状态并生成报告。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.analyze_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
