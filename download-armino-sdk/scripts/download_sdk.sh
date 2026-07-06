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

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 配置面板跨平台入口 (纯 Python, 单一来源); 便捷入口的幂等生成也复用它
CONFIG_PANEL_PY="${SCRIPT_DIR}/../../open-armino-config/open_config.py"

# 定位 workspace 根 (与 build/flash/view-log/create 等同级脚本保持一致, 不耦合任何 IDE):
#   1) 允许外部通过 WORKSPACE_DIR 显式指定 (最高优先级)
#   2) 否则从当前目录向上探测已存在的 armino_ai_coding.env
#   3) 都没有则回退到当前目录 (约定: 从工作空间根运行)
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

GITLAB_URL_HTTPS="https://gitlab.bekencorp.com/armino/bk_avdk_smp"
GITHUB_URL_HTTPS="https://github.com/bekencorp/bk_avdk_smp"
GITEE_URL_HTTPS="https://gitee.com/bekencorp/bk_avdk_smp"

GITLAB_URL_SSH="git@gitlab.bekencorp.com:armino/bk_avdk_smp.git"
GITHUB_URL_SSH="git@github.com:bekencorp/bk_avdk_smp.git"
GITEE_URL_SSH="git@gitee.com:bekencorp/bk_avdk_smp.git"

DEFAULT_DIR_NAME="bk_avdk_smp_sdk"
PROBE_TIMEOUT="${PROBE_TIMEOUT:-8}"

# 芯片 profile: bk7258 / bk7259 共用 bk_avdk_smp 仓库, 仅 TAG 主版本前缀不同
# 芯片无默认值: 必须由 --chip 或 armino_ai_coding.env 的 CHIP 明确给出, 否则报错引导配置面板
# skill 与具体 TAG 解耦: 前缀仅用于按芯片过滤该系列全部 TAG, 不绑定/推荐任何"已验证"版本
CHIP="${CHIP:-}"
TAG_PREFIX=""

resolve_chip_profile() {
    case "$1" in
        bk7258) TAG_PREFIX="release/v3." ;;
        bk7259) TAG_PREFIX="release/v4." ;;
        *) echo "ERROR: 未知芯片: $1 (支持: bk7258 / bk7259)" >&2; exit 1 ;;
    esac
}

# SSH 选项: 静默 / 不弹密码 / 自动接受新 host key / 5 秒连接超时
SSH_OPTS="-o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new"
export GIT_SSH_COMMAND="ssh ${SSH_OPTS}"
export GIT_TERMINAL_PROMPT=0
export GIT_ASKPASS=true
export SSH_ASKPASS=true

ACTION=""
SOURCE_NAME=""
TAG_NAME=""
TARGET_DIR=""
FORCE=0

usage() {
    cat <<EOF
Usage:
  $0 --action probe
  $0 --action list-tags --source <gitlab|github|gitee> [--chip <chip>]
  $0 --action clone --source <gitlab|github|gitee> --tag <tag> [--chip <chip>] [--dir <path>] [--force]

Options:
  --action <probe|list-tags|clone>   操作类型
  --source <name>                    源名称: gitlab / github / gitee
  --chip <bk7258|bk7259>             目标芯片 (list-tags/clone 必填; 取 --chip 或 armino_ai_coding.env 的 CHIP, 无默认值; probe 与芯片无关)
  --tag <tag>                        要 clone 的 TAG (必须以芯片对应 TAG 前缀开头)
  --dir <path>                       下载目录 (默认 <workspace>/${DEFAULT_DIR_NAME})
  --force                            目标目录已存在时强制删除重建
  -h, --help                         显示帮助
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --action)        ACTION="$2"; shift 2 ;;
        --source)        SOURCE_NAME="$2"; shift 2 ;;
        --chip)          CHIP="$2"; shift 2 ;;
        --tag)           TAG_NAME="$2"; shift 2 ;;
        --dir)           TARGET_DIR="$2"; shift 2 ;;
        --force)         FORCE=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *) echo "ERROR: 未知参数: $1" >&2; usage >&2; exit 1 ;;
    esac
done

# 确定芯片: --chip > armino_ai_coding.env 的 CHIP (无默认值)
if [ -z "${CHIP}" ] && [ -f "${ENV_FILE}" ]; then
    CHIP="$(grep -E '^CHIP=' "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true)"
fi
# probe 仅探测源连通性, 与芯片无关, 无需 CHIP; 其余 action 必须有明确芯片
if [ -z "${CHIP}" ] && [ "${ACTION}" != "probe" ]; then
    echo "ERROR: 未指定目标芯片 (CHIP)。芯片无默认值, 请用 --chip <bk7258|bk7259> 指定。" >&2
    echo "       (Agent 应先用 AskQuestion 让用户在 bk7258 / bk7259 之间明确二选一)" >&2
    exit 1
fi
if [ -n "${CHIP}" ]; then
    resolve_chip_profile "${CHIP}"
fi

resolve_url_https() {
    case "$1" in
        gitlab) echo "${GITLAB_URL_HTTPS}" ;;
        github) echo "${GITHUB_URL_HTTPS}" ;;
        gitee)  echo "${GITEE_URL_HTTPS}" ;;
        *) echo "" ;;
    esac
}

resolve_url_ssh() {
    case "$1" in
        gitlab) echo "${GITLAB_URL_SSH}" ;;
        github) echo "${GITHUB_URL_SSH}" ;;
        gitee)  echo "${GITEE_URL_SSH}" ;;
        *) echo "" ;;
    esac
}

resolve_label() {
    case "$1" in
        gitlab) echo "GitLab" ;;
        github) echo "GitHub" ;;
        gitee)  echo "Gitee" ;;
        *) echo "$1" ;;
    esac
}

# 给定 URL 推断协议
url_protocol() {
    case "$1" in
        git@*|ssh://*) echo "ssh" ;;
        http://*|https://*) echo "https" ;;
        *) echo "unknown" ;;
    esac
}

# 探测单个 URL 是否可达 (ls-remote HEAD, 带超时)
probe_url() {
    local url="$1"
    local timeout_cmd=""
    if command -v timeout >/dev/null 2>&1; then
        timeout_cmd="timeout"
    elif command -v gtimeout >/dev/null 2>&1; then
        timeout_cmd="gtimeout"
    fi
    if [ -n "${timeout_cmd}" ]; then
        "${timeout_cmd}" "${PROBE_TIMEOUT}" git ls-remote --exit-code "${url}" HEAD >/dev/null 2>&1
        return $?
    fi
    # macOS 无 timeout/gtimeout：后台 git + 轮询超时
    git ls-remote --exit-code "${url}" HEAD >/dev/null 2>&1 &
    local pid=$!
    local waited=0
    while kill -0 "${pid}" 2>/dev/null && [ "${waited}" -lt "${PROBE_TIMEOUT}" ]; do
        sleep 1
        waited=$((waited + 1))
    done
    if kill -0 "${pid}" 2>/dev/null; then
        kill "${pid}" 2>/dev/null || true
        wait "${pid}" 2>/dev/null || true
        return 1
    fi
    wait "${pid}"
}

# 对一个 source 依次尝试 HTTPS -> SSH，echo 第一个可达的 URL；都失败 echo 空
try_remote() {
    local name="$1"
    local url
    url="$(resolve_url_https "${name}")"
    if [ -n "${url}" ] && probe_url "${url}"; then
        echo "${url}"
        return 0
    fi
    url="$(resolve_url_ssh "${name}")"
    if [ -n "${url}" ] && probe_url "${url}"; then
        echo "${url}"
        return 0
    fi
    echo ""
    return 1
}

probe_one() {
    local name="$1"
    local url
    if url="$(try_remote "${name}")" && [ -n "${url}" ]; then
        echo "SOURCE_AVAILABLE:${name}:$(url_protocol "${url}")"
        return 0
    else
        echo "SOURCE_UNAVAILABLE:${name}"
        return 1
    fi
}

action_probe() {
    local any=0
    for src in gitee github gitlab; do
        if probe_one "${src}"; then
            any=1
        fi
    done
    if [ "${any}" -eq 0 ]; then
        echo "ERROR: 三个源全部不可达，请检查网络/VPN/git 凭证 (HTTPS 与 SSH 均已尝试)" >&2
        exit 2
    fi
}

list_tags_for() {
    local url="$1"
    git ls-remote --tags --refs "${url}" "refs/tags/${TAG_PREFIX}*" 2>/dev/null \
        | awk '{print $2}' \
        | sed 's|^refs/tags/||' \
        | sort -V -r
}

action_list_tags() {
    if [ -z "${SOURCE_NAME}" ]; then
        echo "ERROR: --action list-tags 必须指定 --source" >&2; exit 1
    fi
    local url
    url="$(try_remote "${SOURCE_NAME}")"
    if [ -z "${url}" ]; then
        echo "ERROR: 源 ${SOURCE_NAME} 不可达 (HTTPS 与 SSH 均已尝试)" >&2
        exit 3
    fi

    local proto
    proto="$(url_protocol "${url}")"
    echo "[INFO] 通过 ${proto} 访问 ${SOURCE_NAME}: ${url}" >&2

    local tags
    tags="$(list_tags_for "${url}")"
    if [ -z "${tags}" ]; then
        echo "ERROR: 从 ${SOURCE_NAME} (${url}) 拉取 TAG 列表失败或没有 ${TAG_PREFIX}* TAG" >&2
        exit 3
    fi

    # 按版本号倒序输出该芯片全部 TAG (最新在最前), 不做任何"已验证/推荐"标记
    while IFS= read -r tag; do
        [ -z "${tag}" ] && continue
        echo "TAG:${tag}"
    done <<< "${tags}"
}

resolve_target_dir() {
    local d="$1"
    if [ -z "${d}" ]; then
        echo "${WORKSPACE_DIR}/${DEFAULT_DIR_NAME}"
        return
    fi
    case "${d}" in
        /*) echo "${d}" ;;
        *)  echo "${WORKSPACE_DIR}/${d}" ;;
    esac
}

write_env_field() {
    local key="$1"
    local value="$2"
    if [ ! -f "${ENV_FILE}" ]; then
        cat > "${ENV_FILE}" <<EOF
# ARMINO 工程配置文件
# 由 download-armino-sdk skill 创建
${key}=${value}
EOF
        return
    fi
    if grep -qE "^${key}=" "${ENV_FILE}"; then
        if sed --version >/dev/null 2>&1; then
            sed -i "s|^${key}=.*|${key}=${value}|" "${ENV_FILE}"
        else
            sed -i '' "s|^${key}=.*|${key}=${value}|" "${ENV_FILE}"
        fi
    else
        printf '\n%s=%s\n' "${key}" "${value}" >> "${ENV_FILE}"
    fi
}

action_clone() {
    if [ -z "${SOURCE_NAME}" ] || [ -z "${TAG_NAME}" ]; then
        echo "ERROR: --action clone 必须指定 --source 和 --tag" >&2; exit 1
    fi
    case "${TAG_NAME}" in
        ${TAG_PREFIX}*) : ;;
        *)
            echo "ERROR: TAG '${TAG_NAME}' 不属于 ${CHIP} (必须以 ${TAG_PREFIX} 开头)" >&2
            exit 1
            ;;
    esac

    local url
    url="$(try_remote "${SOURCE_NAME}")"
    if [ -z "${url}" ]; then
        echo "ERROR: 源 ${SOURCE_NAME} 不可达 (HTTPS 与 SSH 均已尝试)" >&2
        exit 3
    fi
    local proto
    proto="$(url_protocol "${url}")"

    local target
    target="$(resolve_target_dir "${TARGET_DIR}")"

    if [ -e "${target}" ]; then
        if [ "${FORCE}" -eq 1 ]; then
            echo "[INFO] --force 指定，删除已存在的 ${target}"
            rm -rf "${target}"
        else
            if [ -d "${target}" ] && [ -z "$(ls -A "${target}" 2>/dev/null)" ]; then
                echo "[INFO] 目标目录 ${target} 为空，将复用"
            else
                echo "ERROR: 目标 ${target} 已存在且非空。使用 --force 强制覆盖。" >&2
                exit 4
            fi
        fi
    fi

    local label
    label="$(resolve_label "${SOURCE_NAME}")"
    echo "[INFO] 准备从 ${label} (${proto}) 下载 TAG=${TAG_NAME} 到 ${target}"
    mkdir -p "$(dirname "${target}")"

    if ! git clone --branch "${TAG_NAME}" --depth 1 --single-branch \
            "${url}" "${target}"; then
        echo "ERROR: git clone 失败" >&2
        exit 5
    fi

    write_env_field "CHIP" "${CHIP}"
    write_env_field "SDK_DIR" "${target}"
    write_env_field "SDK_TAG" "${TAG_NAME}"

    # 保存配置的同时, 按当前系统在工作空间根目录幂等生成配置面板便捷入口,
    # 方便用户之后手动查看/修改配置 (逻辑与 open-armino-config 共用同一份跨平台入口)。
    if [ -f "${CONFIG_PANEL_PY}" ]; then
        _PY="python3"
        command -v "${_PY}" >/dev/null 2>&1 || _PY="python"
        command -v "${_PY}" >/dev/null 2>&1 && \
            "${_PY}" "${CONFIG_PANEL_PY}" --ensure-root-launcher-only --workspace "${WORKSPACE_DIR}" || true
    fi

    cat <<EOF

======================================================
  ${CHIP} SDK 下载完成
  芯片: ${CHIP}
  来源: ${label} (${proto})
  URL : ${url}
  TAG : ${TAG_NAME}
  路径: ${target}
======================================================

[INFO] 已写入配置文件: ${ENV_FILE}
       CHIP=${CHIP}
       SDK_DIR=${target}
       SDK_TAG=${TAG_NAME}
[INFO] 如需查看/修改配置, 可在工作空间根目录运行 ./armino_ai_coding_config.sh 打开可视化面板。
EOF
}

case "${ACTION}" in
    probe)     action_probe ;;
    list-tags) action_list_tags ;;
    clone)     action_clone ;;
    "")        echo "ERROR: 必须指定 --action" >&2; usage >&2; exit 1 ;;
    *)         echo "ERROR: 未知 action: ${ACTION}" >&2; usage >&2; exit 1 ;;
esac
