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

# 在工作空间根目录幂等生成配置面板便捷入口 armino_ai_coding_config.sh。
# 该逻辑被 config-panel/open_config.sh 与 download-armino-sdk 等 skill 共享调用,
# 集中维护一处, 避免多处复制同一段生成代码。
#
# 用法:
#   ensure_root_launcher.sh [<workspace_dir>]
# workspace 根解析优先级: 参数 $1 > 环境变量 WORKSPACE_DIR > 当前目录。
# 幂等: 根入口已存在则直接跳过, 不覆盖(可安全删除/提交)。

set -euo pipefail

WORKSPACE_DIR="${1:-${WORKSPACE_DIR:-$(pwd)}}"
ROOT_LAUNCHER="${WORKSPACE_DIR}/armino_ai_coding_config.sh"

if [ -f "${ROOT_LAUNCHER}" ]; then
    exit 0
fi

if cat > "${ROOT_LAUNCHER}" <<'LAUNCHER_EOF'
#!/usr/bin/env bash
# ARMINO AI 编码配置面板便捷入口（由 skill 首次打开配置时自动生成，可安全删除/提交）。
# 编辑 armino_ai_coding.env，无需进入 skills 深层目录：
#   ./armino_ai_coding_config.sh [--focus chip|sdk|bkfil|flash|log] [--oneshot] [--port N] [--no-browser]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CANDIDATES=(
    "${ROOT}/.agent/skills/armino_skills/config-panel/open_config.sh"
    "${ROOT}/.cursor/skills/armino_skills/config-panel/open_config.sh"
    "${ROOT}/.claude/skills/armino_skills/config-panel/open_config.sh"
    "${ROOT}/.openclaw/skills/armino_skills/config-panel/open_config.sh"
)
TARGET=""
for c in "${CANDIDATES[@]}"; do
    if [ -f "$c" ]; then TARGET="$c"; break; fi
done
if [ -z "${TARGET}" ]; then
    TARGET="$(find "${ROOT}" -maxdepth 6 -type f -path '*/armino_skills/config-panel/open_config.sh' 2>/dev/null | head -n1 || true)"
fi
if [ -z "${TARGET}" ]; then
    echo "ERROR: 未找到 config-panel/open_config.sh，请确认 armino_skills 已安装在本工作空间的 skills 目录下。" >&2
    exit 1
fi
export WORKSPACE_DIR="${ROOT}"
exec bash "${TARGET}" "$@"
LAUNCHER_EOF
then
    chmod +x "${ROOT_LAUNCHER}" 2>/dev/null || true
    echo "[INFO] 已在工作空间根目录生成便捷入口: ${ROOT_LAUNCHER}"
    echo "[INFO] 以后可直接运行 ./armino_ai_coding_config.sh 打开配置面板（无需进入 skills 目录）。"
fi
