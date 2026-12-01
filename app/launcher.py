#!/usr/bin/env python3
"""一键启动入口：检查依赖 → 启动 Web 服务 → 打开浏览器。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
