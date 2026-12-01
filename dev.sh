#!/usr/bin/env bash
# 开发脚本：常用的依赖安装、前端构建、启动、检查与清理命令。
#
# 用法：
#   ./dev.sh install     安装 Python 依赖
#   ./dev.sh build       构建前端（vuecode -> dist）
#   ./dev.sh run         一键启动 Web UI（等同 launcher.py）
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

require_python() {
  command -v "$PYTHON_BIN" >/dev/null 2>&1 || die "未找到 $PYTHON_BIN，请先安装 Python 3"
}

cmd_install() {
  require_python
  info "安装 Python 依赖: $APP_DIR/requirements.txt"
  "$PYTHON_BIN" -m pip install -r "$APP_DIR/requirements.txt"
}

cmd_build() {
  command -v npm >/dev/null 2>&1 || die "未找到 npm，无法构建前端"
  [ -d "$FRONTEND_DIR/node_modules" ] || {
    info "安装前端依赖"
    (cd "$FRONTEND_DIR" && npm install)
  }
  info "构建前端并输出到 $ROOT_DIR/dist"
  (cd "$FRONTEND_DIR" && npm run build)
}

cmd_run() {
  require_python
  info "启动 Web UI"
  exec "$PYTHON_BIN" "$APP_DIR/launcher.py" "$@"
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
