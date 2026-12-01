#!/usr/bin/env python3
"""Web 服务入口：在 127.0.0.1 上提供本地导出界面与 JSON API。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.web.server import main

if __name__ == "__main__":
    raise SystemExit(main())
