#!/usr/bin/env python3
"""批量目标入口：从 JSON/JSONL/CSV 列表批量执行单曲目标流程。

实际实现在 sodamusic 包中，这里只做入口转发。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodamusic.cli.batch_cmd import main

if __name__ == "__main__":
    raise SystemExit(main())
