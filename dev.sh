#!/usr/bin/env bash
# 开发脚本：常用的依赖安装、前端构建、启动、检查与清理命令。
#
# 用法：
#   ./dev.sh install     安装 Python 依赖
#   ./dev.sh build       构建前端（vuecode -> dist）
#   ./dev.sh run         一键启动 Web UI（等同 launcher.py）
#   ./dev.sh stop        停止后台运行的 Web UI
#   ./dev.sh web         构建前端后启动 Web UI
#   ./dev.sh analyze     查看本地缓存/索引分析摘要
#   ./dev.sh export      按默认参数导出可播放缓存文件
#   ./dev.sh check       语法编译 + 各命令行 --help 冒烟检查
#   ./dev.sh clean       清理构建缓存与编译产物
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$ROOT_DIR/app"
FRONTEND_DIR="$ROOT_DIR/vuecode"
PYTHON_BIN="${PYTHON_BIN:-python3}"

info() { printf '\033[36m[dev]\033[0m %s\n' "$*"; }
die() { printf '\033[31m[dev]\033[0m %s\n' "$*" >&2; exit 1; }

# 依赖缓存（见上层 AGENTS.md）：node_modules、.venv 等依赖产物统一放在
# ~/.cli/cache/<项目名>/，再用软链回链到项目内，避免进入 iCloud 同步。
# 注意：dist 已被 git 跟踪，仍留在项目内。
CACHE_ROOT="${MY_PROJECT_CACHE_ROOT:-$HOME/.cli/cache}"
CACHE_DIR="$CACHE_ROOT/$(basename "$ROOT_DIR")"

# 把项目内的依赖目录改成指向缓存目录的软链；已有实体目录则先迁移过去。
ensure_cache_link() {
  local rel="$1"
  local link="$ROOT_DIR/$rel"
  local target="$CACHE_DIR/$rel"
  if [ -L "$link" ]; then
    return 0
  fi
  mkdir -p "$(dirname "$target")"
  if [ -e "$link" ]; then
    [ -e "$target" ] && die "依赖目录冲突：$link 与 $target 同时存在，请先手动合并"
    info "迁移 $rel 到缓存目录"
    mv "$link" "$target"
  fi
  mkdir -p "$target"
  ln -s "$target" "$link"
  info "已链接 $rel -> $target"
}

require_python() {
  command -v "$PYTHON_BIN" >/dev/null 2>&1 || die "未找到 $PYTHON_BIN，请先安装 Python 3"
}

cmd_install() {
  require_python
  info "安装 Python 依赖: $ROOT_DIR/requirements.txt"
  "$PYTHON_BIN" -m pip install -r "$ROOT_DIR/requirements.txt"
}

cmd_build() {
  command -v npm >/dev/null 2>&1 || die "未找到 npm，无法构建前端"
  ensure_cache_link "vuecode/node_modules"
  if [ -z "$(ls -A "$FRONTEND_DIR/node_modules" 2>/dev/null)" ]; then
    info "安装前端依赖"
    (cd "$FRONTEND_DIR" && npm install)
  fi
  info "构建前端并输出到 $ROOT_DIR/dist"
  (cd "$FRONTEND_DIR" && npm run build)
}

cmd_run() {
  require_python
  info "启动 Web UI"
  exec "$PYTHON_BIN" "$APP_DIR/launcher.py" "$@"
}

cmd_stop() {
  local port="${SODAMUSIC_EXPORT_PORT:-8765}"
  while [ $# -gt 0 ]; do
    case "$1" in
      --port)
        port="${2:-}"
        shift 2
        ;;
      --port=*)
        port="${1#*=}"
        shift
        ;;
      *)
        die "未知参数: $1"
        ;;
    esac
  done
  [ -n "$port" ] || die "缺少端口号"
  command -v lsof >/dev/null 2>&1 || die "未找到 lsof，无法定位服务进程"

  local pid
  pid="$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null | head -n 1 || true)"
  if [ -z "$pid" ]; then
    info "未发现运行中的 Web UI（端口 ${port}）"
    return 0
  fi

  local process_command
  process_command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  if [[ "$process_command" != *"web_server.py"* ]]; then
    die "端口 ${port} 被其他进程占用（PID ${pid}），未执行停止: ${process_command}"
  fi

  info "停止 Web UI（PID ${pid}，端口 ${port}）"
  kill "$pid" 2>/dev/null || true
  local attempt
  for attempt in $(seq 1 25); do
    if ! kill -0 "$pid" 2>/dev/null; then
      info "已停止。"
      return 0
    fi
    sleep 0.2
  done

  info "进程未响应，强制结束。"
  kill -9 "$pid" 2>/dev/null || true
  sleep 0.2
  if kill -0 "$pid" 2>/dev/null; then
    die "无法停止进程 $pid"
  fi
  info "已停止。"
}

cmd_analyze() {
  require_python
  "$PYTHON_BIN" "$APP_DIR/analyzer.py" "$@"
}

cmd_export() {
  require_python
  "$PYTHON_BIN" "$APP_DIR/exporter.py" --progress "$@"
}

cmd_check() {
  require_python
  info "语法编译检查"
  "$PYTHON_BIN" -m compileall -q "$APP_DIR"
  info "命令行 --help 冒烟检查"
  for entry in exporter analyzer watcher target batch_target web_server launcher recorder; do
    "$PYTHON_BIN" "$APP_DIR/$entry.py" --help >/dev/null
    printf '  ok  %s.py\n' "$entry"
  done
  info "检查完成"
}

cmd_clean() {
  info "清理 __pycache__ 与构建产物"
  find "$APP_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} +
  rm -rf "$ROOT_DIR/dist"
}

usage() {
  cat <<'EOF'
开发脚本：常用的依赖安装、前端构建、启动、检查与清理命令。

用法：
  ./dev.sh install     安装 Python 依赖
  ./dev.sh build       构建前端（vuecode -> dist）
  ./dev.sh run         一键启动 Web UI（等同 launcher.py）
  ./dev.sh stop        停止后台运行的 Web UI（可用 --port 指定端口）
  ./dev.sh web         构建前端后启动 Web UI
  ./dev.sh analyze     查看本地缓存/索引分析摘要
  ./dev.sh export      按默认参数导出可播放缓存文件
  ./dev.sh check       语法编译 + 各命令行 --help 冒烟检查
  ./dev.sh clean       清理构建缓存与编译产物

参数会透传给底层脚本，例如：./dev.sh export --format mp3
EOF
}

main() {
  local command="${1:-}"
  if [ -z "$command" ]; then
    usage
    exit 1
  fi
  shift
  case "$command" in
    install) cmd_install ;;
    build) cmd_build ;;
    run) cmd_run "$@" ;;
    stop) cmd_stop "$@" ;;
    web) cmd_build; cmd_run "$@" ;;
    analyze) cmd_analyze "$@" ;;
    export) cmd_export "$@" ;;
    check) cmd_check ;;
    clean) cmd_clean ;;
    -h|--help|help) usage ;;
    *) die "未知命令: $command" ;;
  esac
}

main "$@"
