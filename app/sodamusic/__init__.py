"""SodaMusic 缓存导出核心包。

目录划分：
- cache：entries.db 解析与缓存候选匹配
- mp4：MP4 盒子解析与 CENC 解密
- media：音频嗅探、探测、转码
- metadata：歌词/封面/标签写入
- export：导出流水线与清单
- analyze：缓存与索引分析
- workflow：单曲目标、监听、批量目标
- web：本地 Web UI 服务
- cli：各命令行入口实现
"""

from __future__ import annotations
