#!/bin/bash
# Copyright 2026 BEKEN Corporation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# 打开 armino_ai_coding.env 可视化配置面板（本地网页）。
# 用法:
#   open_config.sh [--focus <group>] [--oneshot] [--port <n>] [--no-browser]
#   --focus <group>   打开时定位到分组: chip / sdk / bkfil / flash / log
#   --oneshot         保存或取消后自动退出（供 skill 阻塞等待后继续）
#   --port <n>        指定端口（默认随机）
#   --no-browser      不自动打开浏览器，仅打印 URL

set -euo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null || python3 -c 'import os,sys;print(os.path.realpath(sys.argv[1]))' "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(dirname "${SCRIPT_PATH}")"

# 定位 workspace 根 (不耦合任何 IDE, 也不依赖脚本安装位置):
# skills 可能装在工程内(<ws>/.cursor/skills/...)或用户目录(~/.cursor/skills/...),
# 后者脚本位置与当前工程无关, 因此工作空间根只能来自以下来源, 按优先级:
#   1) 外部显式指定的 WORKSPACE_DIR (root 便捷入口 armino_ai_coding_config.sh 会自动导出)
#   2) 从当前工作目录 cwd 向上探测已存在的 armino_ai_coding.env
#   3) 回退到 cwd (约定: 从工作空间根运行)
if [ -n "${WORKSPACE_DIR:-}" ]; then
    :
else
    _probe="$(pwd)"
    while [ "${_probe}" != "/" ] && [ -n "${_probe}" ]; do
        if [ -f "${_probe}/armino_ai_coding.env" ]; then
            WORKSPACE_DIR="${_probe}"
            break
        fi
        _probe="$(dirname "${_probe}")"
    done
    WORKSPACE_DIR="${WORKSPACE_DIR:-$(pwd)}"
fi
ENV_FILE="${WORKSPACE_DIR}/armino_ai_coding.env"

# 首次使用时，在工作空间根目录幂等生成便捷入口（生成逻辑集中在 ensure_root_launcher.sh，
# 与 download-armino-sdk 等 skill 共用同一份，避免多处复制）。
bash "${SCRIPT_DIR}/ensure_root_launcher.sh" "${WORKSPACE_DIR}" || true

FOCUS=""
ONESHOT=0
PORT=0
OPEN_BROWSER=1

while [ $# -gt 0 ]; do
    case "$1" in
        --focus)      FOCUS="${2:-}"; shift 2 ;;
        --oneshot)    ONESHOT=1; shift ;;
        --port)       PORT="${2:-0}"; shift 2 ;;
        --no-browser) OPEN_BROWSER=0; shift ;;
        -h|--help)    grep -E '^#( |$)' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "ERROR: 未知参数: $1" >&2; exit 1 ;;
    esac
done

PY="python3"
command -v "${PY}" >/dev/null 2>&1 || PY="python"
command -v "${PY}" >/dev/null 2>&1 || { echo "ERROR: 未找到 python3/python，无法启动配置面板" >&2; exit 1; }

ARGS=(--env-file "${ENV_FILE}" --port "${PORT}")
[ -n "${FOCUS}" ] && ARGS+=(--focus "${FOCUS}")
[ "${ONESHOT}" -eq 1 ] && ARGS+=(--oneshot)

LOG_TMP="$(mktemp)"
cleanup() { rm -f "${LOG_TMP}"; }
trap cleanup EXIT

# 后台启动服务，捕获 URL 后尝试开浏览器，再等待其退出
"${PY}" "${SCRIPT_DIR}/serve_config.py" "${ARGS[@]}" > >(tee "${LOG_TMP}") 2>&1 &
SERVER_PID=$!

URL=""
for _ in $(seq 1 50); do
    URL="$(grep -m1 '^CONFIG_PANEL_URL:' "${LOG_TMP}" 2>/dev/null | cut -d: -f2- || true)"
    [ -n "${URL}" ] && break
    kill -0 "${SERVER_PID}" 2>/dev/null || break
    sleep 0.1
done

if [ -n "${URL}" ] && [ "${OPEN_BROWSER}" -eq 1 ]; then
    if command -v xdg-open >/dev/null 2>&1; then xdg-open "${URL}" >/dev/null 2>&1 || true
    elif command -v open >/dev/null 2>&1; then open "${URL}" >/dev/null 2>&1 || true
    else "${PY}" -m webbrowser -t "${URL}" >/dev/null 2>&1 || true
    fi
fi

wait "${SERVER_PID}"
