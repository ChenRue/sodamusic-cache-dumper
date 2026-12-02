# 汽水音乐缓存导出工具（SodaMusic Cache Dumper）

> 将汽水音乐（SodaMusic）macOS 本地缓存导出为可播放音频的只读工具。

解析汽水音乐在 macOS 留下的 `LunaCacheV2` 缓存目录，识别已缓存的 `.bin` 媒体文件，对受 CENC 保护的 MP4/M4A 缓存做**离线解密**，输出带元数据、封面和歌词的可播放音频（playable / MP3 / FLAC）。

---

## 功能特性

- **只读访问缓存目录**，不修改 `LunaCacheV2`，所有输出写入指定目录
- 仅导出已缓存到本地的媒体，不调用汽水音乐媒体 API、不做远程下载
- 使用本机已安装的汽水音乐自带 `device.node` 做离线密钥派生
- 支持原始容器导出（playable）、MP3 转码、FLAC 导出
- 自动写入标题、艺术家、专辑、封面和歌词
- 提供本地 Web UI、缓存分析脚本、目标歌曲监听等待、批量导出流程
- 生成 `manifest.json` 与 `manifest.csv` 便于审计与追踪

---

## 环境要求

**必需**

- Python 3（建议 3.10+）
- `pycryptodome`（AES 解密）
- `mutagen`（写入音频标签）

**离线解密必需**

- `node`（加载汽水音乐的 `device.node` 做 spade 密钥派生）

**导出 MP3 / FLAC 或严格校验必需**

- `ffmpeg` / `ffprobe`（转码与输出校验）

**macOS 可选**

- `afconvert`：音频解码校验的备用方案
- `osascript`：目录选择器（弹窗选目录）
- `swiftc`：录音回退方案的编译

> 若 `ffmpeg` 由 Homebrew 安装，升级后可能出现 `dyld: Library not loaded: libx265.xxx.dylib` 导致转码失败，执行 `brew reinstall ffmpeg` 修复（详见「常见问题」）。

---

## 项目结构

```text
soda-music-cache-dumper/
├── dev.sh                                # 开发脚本：install / build / run / stop / check / clean
├── requirements.txt                      # Python 依赖：pycryptodome、mutagen
├── app/                                  # Python 入口脚本（只做转发）
│   ├── exporter.py                       # 入口：导出核心流程
│   ├── analyzer.py                       # 入口：缓存分析
│   ├── target.py                         # 入口：单首目标工作流
│   ├── watcher.py                        # 入口：轮询缓存等待目标出现
│   ├── batch_target.py                   # 入口：批量目标工作流
│   ├── web_server.py                     # 入口：本地 Web UI 服务（127.0.0.1:8765）
│   ├── launcher.py                       # 入口：依赖检查 + 启动 + 打开浏览器
│   ├── recorder.py                       # 入口：macOS 录音回退
│   ├── capture_audio.swift               # 录音回退方案的 Swift 源文件
│   └── sodamusic/                        # 核心包（业务逻辑都在这里）
│       ├── config.py                     # 路径、默认值与共享常量
│       ├── utils.py                      # 通用工具（文本裁剪、文件名、工具查找）
│       ├── dependencies.py               # 运行依赖检查 / 自动安装（Homebrew）
│       ├── spade.py                      # 定位 device.node 并解析 spade 密钥
│       ├── launcher.py                   # 启动器实现
│       ├── cache/                        # entries.db 解析与缓存候选匹配
│       ├── mp4/                          # MP4 盒子解析、CENC 解密与加密诊断
│       ├── media/                        # 格式嗅探、输出探测、转码
│       ├── metadata/                     # 歌词、封面下载、mutagen 标签写入
│       ├── export/                       # 导出流水线、manifest、selection
│       ├── analyze/                      # 匹配规则、分析报告与导出辅助文件
│       ├── workflow/                     # watcher / target / batch 工作流
│       ├── web/                          # HTTP 服务、请求校验、预检、任务管理
│       ├── recording/                    # macOS ScreenCaptureKit 录音
│       └── cli/                          # 各命令的 argparse 定义与 main()
├── vuecode/                              # Vue 3 + Vite 前端源码
│   ├── src/App.vue                       # 仪表盘页面组装
│   ├── src/components/                   # 基础 UI 组件与各功能区块
│   ├── src/composables/                  # 轮询与状态 composables
│   ├── src/lib/                          # API 客户端、格式化、常量
│   ├── src/stores/                       # 导出配置 store
│   └── package.json
├── dist/                                 # 前端构建产物（Python 服务从这里读取）
│   ├── index.html
│   └── assets/                           # 带哈希的 Vue 产物（/static/ 路径）
├── AGENTS.md                             # AI 代理开发约定
└── README.md
```

默认缓存目录：`~/Library/Application Support/SodaMusic/LunaCacheV2`
默认输出目录：`~/Music/SodaMusic Export`

---

## 核心实现逻辑

整条导出管线如下：

```text
扫 entries.db（Msgpackr 二进制索引）
   └─ 解析媒体记录 info 与配套的曲目元数据（标题/歌手/专辑/歌词）
按文件大小匹配本地 .bin 媒体
   └─ 缓存 chunkId 全部为字面量 "audio"，无法按名对应，改用字节大小匹配
用 device.node 解 spade → 得到 16 字节 AES 密钥
   └─ 通过 node 加载汽水音乐 App 自带的 device.node，调 decodeSpade()
解密 CENC（AES-CTR）的 .bin → 还原原始 MP4/M4A
（可选）ffmpeg 转码为 MP3 / FLAC
用 mutagen 把元数据写回文件（标题/歌手/专辑/封面/歌词）
生成 manifest.json / manifest.csv
```

### 解析缓存索引 `entries.db`

`entries.db` 约 30MB，不是普通数据库，而是 **Msgpackr 序列化**的二进制。
`parse_entries()` 将其 `mmap` 进内存，扫描通用的记录标记前缀 `\xd4\x72`，对每次命中尝试 `MsgpackrReader.unpack()`：解出带 `chunkId` + `info` 字段的合并为媒体记录，解出 `type=track` 的合并为曲目元数据，最后按 `trackId` 把元数据挂到对应媒体记录上。

### 元数据提取

媒体记录的 `info` 包含品质、码率、`mediaDetail.lyrics` 等；歌曲标题、歌手、专辑、时长来自同一文件中的 `track` 元数据记录（`name` / `artists[].name` / `album.name` / `duration`）。两处信息按 `info.trackId` 关联，缺失时才回退到 `track-xxx` / `Unknown Artist` 占位。

### `.bin` 媒体匹配

汽水音乐缓存的 `chunkId` 对所有文件都写成字面量 `"audio"`，无法按文件名对应到具体歌曲。工具改用**文件大小匹配**：记录的 `size[i].video_meta.size` 与 `.bin` 文件的字节数一致即认作同一首。这是为兼容该缓存格式设计的 workaround。

### 离线解密

`.bin` 是 **CENC（AES-CTR）加密**。每首歌的密钥包（spade）藏在记录里，需用汽水音乐 `device.node`（通过 Node.js 加载）解出真正的 16 字节 AES 密钥，再调 `decrypt_cenc_mp4` 还原为可播放/可转码的文件。

### 转码与标签写入

- `playable`：直接解密原地输出，不调用 ffmpeg
- `mp3` / `flac`：用 ffmpeg 转码，再用 mutagen 写入元数据
- 封面：`download_cover_image` 联网下载后嵌入（仅当记录含封面 URL 时）
- 歌词：写入对应标签（FLAC→`lyrics`、MP3→`USLT`、M4A→`©lyr`）

### 清单生成

导出后在输出目录生成 `manifest.json`（机器可读）和 `manifest.csv`（UTF-8-BOM，Excel 友好），每行记录来源/输出路径、曲目元数据、品质、cache UUID、加密标志、CENC 诊断、输出校验结果、封面/歌词嵌入状态、跳过原因。

---

## 模块与接口说明

### 命令行脚本（`app/`）

下表脚本均为入口文件，实现位于 `app/sodamusic/`（`cli/` 放参数解析，其余按职责分包）。

| 脚本 | 作用 |
| --- | --- |
| `exporter.py` | 核心导出器。解析、解密、转码、写标签、生成 manifest。支持 `--format`（playable/mp3/flac/original）、`--dry-run`、`--require-output-match`、`--output-dir`、`--cache-dir`、`--selection-file` 等参数 |
| `analyzer.py` | 只分析缓存、不导出。生成 JSON/CSV 分析报告、选择文件、批量目标列表 |
| `target.py` | 单首目标工作流：按歌名/艺人/trackId + 目标品质（如 `lossless/flac`），可选等待其出现后导出 |
| `watcher.py` | 轮询 `entries.db`，直到目标歌曲/品质已缓存并稳定，写选择 JSON 并可选启动导出 |
| `batch_target.py` | 批量目标：从 JSON/JSONL/CSV 读取多首目标，逐一等待并导出，写批量 manifest |
| `web_server.py` | Web 服务主程序。绑定 `127.0.0.1:8765`，从 `dist/` 提供前端，对外暴露 JSON 接口，后台调用导出/目标脚本 |
| `launcher.py` | 启动器。检查/安装依赖、启动 Web 服务、等待 `/api/health` 就绪、打开浏览器；同端口已有服务会复用 |
| `dependencies.py` | 依赖检查/自动安装：Python 包（`pycryptodome`、`mutagen`）与系统工具（`node`、`ffmpeg`），macOS 下可用 Homebrew 自动安装 |
| `recorder.py` + `capture_audio.swift` | macOS 录音回退方案，与缓存导出流程互相独立 |

### Web 服务 HTTP 接口（`web_server.py`，默认端口 `8765`）

服务绑定 `127.0.0.1`，仅供本机访问。

**GET 接口**

| 路径 | 说明 |
| --- | --- |
| `/` | 前端入口 `index.html` |
| `/api/health` | 轻量健康检查，返回 `apiVersion`，不触发缓存扫描 |
| `/api/defaults` | 返回默认配置（缓存目录、输出目录、可选格式、运行时信息等） |
| `/api/preflight` | 执行环境预检（ffmpeg/node/device.node 是否就绪）。带 `force=1` 强制刷新缓存 |
| `/api/preflight-status` | 预检结果摘要（`ready` / `exportable` 数量等）。带 `force=1` 强制刷新 |
| `/api/jobs` | 最近一次任务的快照，供页面刷新后恢复进度 |
| `/api/jobs/<id>` | 查询某个导出任务的实时状态与日志 |
| `/static/...`、`/_next/...`、`/favicon*`、`/manifest.json`、`/robots.txt` | 前端静态资源（Vue 产物走 `/static/`） |

**POST 接口**

| 路径 | 请求体 | 说明 |
| --- | --- | --- |
| `/api/validate` | 导出配置 | 校验配置合法性，返回 `errors` 列表 |
| `/api/sources` | `{ cacheDir }` | 扫描缓存目录，返回可导出列表、`exportable` 数量、环境信息 |
| `/api/target-search` | 查询参数 | 在本地索引中搜索目标歌曲 |
| `/api/batch-target-preflight` | 批量目标 | 批量目标预检 |
| `/api/jobs` | 导出配置 | 校验后启动一次导出任务，返回 `job` 快照（后台线程执行） |
| `/api/target-jobs` | 目标配置 | 校验后启动一次目标等待+导出任务 |
| `/api/open` | `{ path, create }` | 在文件管理器中打开指定路径（如输出目录） |

### 前端

Vue 3 + Vite + Tailwind CSS v4。源码在 `vuecode/`，`npm run build` 直接输出到 `dist/`，由 Python 服务托管。主要能力：浏览全部缓存并批量导出、搜索指定歌曲并等待缓存出现、高级选项（Dry run / 验证音频）。

---

## 如何启动

### 一键启动（推荐）

```bash
python3 app/launcher.py
```

启动器会：检查并自动安装依赖 → 启动 Web 服务 → 等待 `/api/health` 就绪 → 打开浏览器（默认 `http://127.0.0.1:8765`）。

### 手动启动

```bash
# 1. 安装 Python 依赖
python3 -m pip install -r requirements.txt

# 2. 直接启动 Web 服务（不自动安装依赖）
python3 app/web_server.py --port 8765
```

浏览器打开 `http://127.0.0.1:8765`。

### 命令行直接导出（不启动 Web）

```bash
# 分析缓存（不导出）
python3 app/analyzer.py \
  --json-out /tmp/sodamusic-cache-analysis.json \
  --csv-out /tmp/sodamusic-cache-analysis.csv

# 导出全部可播放缓存
python3 app/exporter.py

# 导出 MP3
python3 app/exporter.py --format mp3

# 导出 FLAC（并校验输出）
python3 app/exporter.py --format flac --require-output-match

# 干跑（只解析与预检，不写文件）
python3 app/exporter.py --dry-run
```

### 开发脚本

```bash
./dev.sh install   # 安装 Python 依赖
./dev.sh build     # 构建前端到 dist/
./dev.sh run       # 启动 Web UI
./dev.sh stop      # 停止后台 Web UI（--port 指定端口）
./dev.sh check     # 编译检查 + 各入口 --help 冒烟
./dev.sh clean     # 清理 __pycache__ 与 dist
```

### 重新构建前端（仅在改动 `vuecode/` 后需要）

```bash
cd vuecode
npm install
npm run build   # vue-tsc 类型检查 + vite build，直接输出到 dist/
```

### 启动参数与环境变量

- 环境变量 `SODAMUSIC_EXPORT_PORT` / `SODAMUSIC_EXPORT_HOST`：覆盖默认端口/主机
- 启动器参数：`--port`、`--host`、`--no-open`（不自动开浏览器）、`--wait`（就绪等待秒数）、`--skip-dependency-install`（只检查不安装）、`--log-file`
- Web 服务参数：`--port`、`--host`、`--no-open`

---

## 如何关闭

### 按端口终止

```bash
lsof -nP -iTCP:8765 -sTCP:LISTEN -t | xargs kill
```

查找占用 `8765` 端口的进程并终止，必要时加 `-9` 强制结束。端口不同自行替换。

### 在启动终端按 `Ctrl+C`

### 使用开发脚本

```bash
./dev.sh stop
```

### 复用启动器

再次运行 `python3 app/launcher.py` 时，若同端口已有本工具服务，会先重启旧进程。

---

## 输出与清单说明

- **输出目录**：默认 `~/Music/SodaMusic Export`，可在 Web UI 或 `--output-dir` 修改
- **音频文件**：按格式（playable/mp3/flac）写出，文件名含歌手与歌名（缺失时回退 `Unknown Artist - track-xxx`）
- **清单文件**：
  - `manifest.json`：每行一条记录的全部字段
  - `manifest.csv`：Excel 可直接打开
  - 关键列：`copied`（是否写出）、`cover_embedded`（是否嵌入封面）、`lyrics_embedded`（是否嵌入歌词）、`skipped_reason`（跳过原因）

---

## 常见问题

**Q：封面和歌词能导出来吗？**

- 歌词：缓存里通常都有（实测约 99% 的记录含歌词），导出时写入音频标签，用 VLC / IINA 等播放器可见
- 封面：汽水音乐桌面版这套缓存**源数据里不含封面图**（只有音视频流 URL，没有封面字段），导出的文件默认不带封面，需要额外按「歌手-歌名」去音乐平台搜封面回填，本工具不做此步

**Q：`device.node` 是什么？用 iOS 的缓存能用吗？**

- `device.node` 是汽水音乐 macOS 桌面版 App 自带的一个原生 Node.js 插件（位于 `/Applications/汽水音乐.app/Contents/Resources/app-arm64.asar.unpacked/device.node`）。工具只是用 `node` 加载它做密钥派生，**解密能力完全来自本机已安装的汽水音乐**
- iOS / Windows / Android 缓存不支持：iOS 沙盒拿不到缓存文件，且各平台加密与密钥派生不同，桌面版 `device.node` 解不出其它平台的密钥

**Q：导出时报 `flac transcode failed: dyld: Library not loaded: libx265.xxx.dylib`？**

- 本机 `ffmpeg` 在 Homebrew 升级 `x265` 后动态库断链，执行 `brew reinstall ffmpeg` 修复
- 临时绕开：把输出格式改为 `playable`（直接解密、不调 ffmpeg），但其后仍会用 ffprobe 校验，ffprobe 同样损坏时依旧失败，最稳的做法还是先修好 ffmpeg

**Q：导出日志里 `Exported files: 0`、但 `Offline decrypted files: 1`？**

- 缓存已成功解密，卡在**转码**那一步，通常是 ffmpeg 损坏（见上一条）。解密成功说明缓存与 `device.node` 都正常

---

## 声明

- 本工具仅读取汽水音乐本地缓存，不修改缓存目录
- 不实现汽水音乐服务端鉴权、签名或远程媒体下载
- `device.node` 不随本工具分发，仅在本机已安装汽水音乐时动态使用
- 请仅在合法、个人可使用的范围内使用
