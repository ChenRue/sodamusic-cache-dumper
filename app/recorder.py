#!/usr/bin/env python3
"""录音回退入口：录制汽水音乐当前播放的声音（仅 macOS）。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.record_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
