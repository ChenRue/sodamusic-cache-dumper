#!/usr/bin/env python3
"""单曲目标入口：一条命令完成「查索引 → 等缓存 → 导出」。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.target_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
