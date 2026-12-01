#!/usr/bin/env python3
"""监听入口：等待目标歌曲/音质写入本地缓存后生成 selection 并导出。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.watch_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
