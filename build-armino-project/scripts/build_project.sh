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

sed_inplace() {
    if sed --version >/dev/null 2>&1; then
        sed -i "$@"
    else
        local script="$1"
        shift
        sed -i '' "${script}" "$@"
    fi
}

is_macos() {
    [ "$(uname -s 2>/dev/null)" = "Darwin" ]
}

file_mtime() {
    local f="$1"
    if stat --version >/dev/null 2>&1; then
        stat -c %Y "${f}" 2>/dev/null || echo "0"
    else
        stat -f %m "${f}" 2>/dev/null || echo "0"
    fi
}

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORKSPACE_DIR="$(pwd)"
ENV_FILE="${WORKSPACE_DIR}/armino_ai_coding.env"
# 同级 open-armino-config Skill 的入口(基于本脚本位置推算, 不依赖固定安装路径):
# SCRIPT_DIR = <build-armino-project>/scripts, 上溯两级为 armino_skills 目录
# 跨平台 Python 入口: Linux/macOS 用 python3, Windows 用 py/python 调用
CONFIG_PANEL_SCRIPT="python3 ${SCRIPT_DIR}/../../open-armino-config/open_config.py"
# 目标芯片: 从 armino_ai_coding.env 的 CHIP 读取(见 read_env), 无默认值
SOC_TARGET=""

BUILD_METHOD="auto"
BUILD_ACTION="build"
CLEAN_MODE="auto"

usage() {
    echo "Usage: $0 [options]"
    echo ""
    echo "Options:"
    echo "  --method auto|make|docker  编译方式 (默认: auto, Docker 优先)"
    echo "  --action build|clean|menuconfig|scan  编译动作 (默认: build)"
    echo "  --clean                强制编译前清除旧产物"
    echo "  --no-clean             强制不清除"
    echo "  -h, --help             显示帮助信息"
    echo ""
    echo "Actions:"
    echo "  build       编译工程 (默认)"
    echo "  clean       清除构建产物"
    echo "  menuconfig  打开配置界面"
    echo "  scan        扫描工作空间，列出可用的 SDK、方案目录和工程"
    exit 0
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --method)
                BUILD_METHOD="$2"
                shift 2
                ;;
            --action)
                BUILD_ACTION="$2"
                shift 2
                ;;
            --clean)
                CLEAN_MODE="force"
                shift
                ;;
            --no-clean)
                CLEAN_MODE="skip"
                shift
                ;;
            -h|--help)
                usage
                ;;
            *)
                echo "ERROR: 未知选项 $1"
                usage
                ;;
        esac
    done
}

scan_workspace() {
    echo "[SCAN] 扫描工作空间: ${WORKSPACE_DIR}"
    echo ""

    local found_any=false

    # 扫描 SDK 目录：包含 tools/build_tools/ 的目录
    echo "[SCAN] === SDK 目录 ==="
    local sdk_count=0
    for dir in "${WORKSPACE_DIR}"/*/; do
        [ -d "${dir}" ] || continue
        local dirname
        dirname=$(basename "${dir}")
        [[ "${dirname}" == .* ]] && continue
        if [ -d "${dir}tools/build_tools" ]; then
            echo "SCAN_SDK:$(cd "${dir}" && pwd)"
            sdk_count=$((sdk_count + 1))
            found_any=true
        fi
    done
    if [ ${sdk_count} -eq 0 ]; then
        echo "SCAN_SDK_NONE:未找到 SDK 目录（需包含 tools/build_tools/ 子目录）"
    fi
    echo ""

    # 扫描方案目录：非 SDK、包含 projects/ 且 projects/ 下有含 Makefile 的子目录
    echo "[SCAN] === 方案目录与工程 ==="
    local solution_count=0
    for dir in "${WORKSPACE_DIR}"/*/; do
        [ -d "${dir}" ] || continue
        local dirname
        dirname=$(basename "${dir}")
        [[ "${dirname}" == .* ]] && continue
        # 排除 SDK 目录
        [ -d "${dir}tools/build_tools" ] && continue
        # 检查是否包含 projects/ 子目录
        [ -d "${dir}projects" ] || continue

        local has_project=false
        for proj_dir in "${dir}projects"/*/; do
            [ -d "${proj_dir}" ] || continue
            if [ -f "${proj_dir}Makefile" ]; then
                has_project=true
                break
            fi
        done

        if [ "${has_project}" = true ]; then
            echo "SCAN_SOLUTION:${dirname}"
            solution_count=$((solution_count + 1))
            found_any=true
            for proj_dir in "${dir}projects"/*/; do
                [ -d "${proj_dir}" ] || continue
                if [ -f "${proj_dir}Makefile" ]; then
                    local proj_name
                    proj_name=$(basename "${proj_dir}")
                    echo "SCAN_PROJECT:${dirname}/${proj_name}"
                fi
            done
        fi
    done
    if [ ${solution_count} -eq 0 ]; then
        echo "SCAN_SOLUTION_NONE:未找到方案目录（需包含 projects/<工程>/Makefile）"
    fi

    echo ""
    if [ "${found_any}" = false ]; then
        echo "[SCAN] 工作空间中未找到任何有效的 SDK 或方案工程"
        echo "[SCAN] 请确认工作空间路径正确，或使用 create-armino-project Skill 创建工程"
        exit 1
    fi
    echo "[SCAN] 扫描完成"
}

read_env() {
    if [ ! -f "${ENV_FILE}" ]; then
        echo "ENV_MISSING:配置文件不存在: ${ENV_FILE}"
        echo "HINT:优先运行 ${CONFIG_PANEL_SCRIPT} --focus sdk --oneshot 打开可视化配置面板；或用 --action scan 扫描后创建 armino_ai_coding.env"
        exit 2
    fi

    SDK_DIR=$(grep -E '^SDK_DIR=' "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true)
    SOLUTION_DIR=$(grep -E '^SOLUTION_DIR=' "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true)
    CURRENT_PROJECT=$(grep -E '^CURRENT_PROJECT=' "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true)
    local chip_val
    chip_val=$(grep -E '^CHIP=' "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true)
    SOC_TARGET="${chip_val}"

    local missing_fields=""
    if [ -z "${SOC_TARGET}" ]; then
        missing_fields="${missing_fields} CHIP"
    fi
    if [ -z "${SDK_DIR}" ]; then
        missing_fields="${missing_fields} SDK_DIR"
    fi
    if [ -z "${SOLUTION_DIR}" ]; then
        missing_fields="${missing_fields} SOLUTION_DIR"
    fi
    if [ -z "${CURRENT_PROJECT}" ]; then
        missing_fields="${missing_fields} CURRENT_PROJECT"
    fi

    if [ -n "${missing_fields}" ]; then
        echo "ENV_INCOMPLETE:以下字段缺失:${missing_fields}"
        echo "HINT:优先运行 ${CONFIG_PANEL_SCRIPT} --oneshot 打开可视化配置面板补齐配置(芯片无默认值, 必须明确选择)；或用 --action scan 扫描后补全 armino_ai_coding.env"
        exit 2
    fi
}

validate_paths() {
    if [ ! -d "${SDK_DIR}" ]; then
        echo "ERROR: SDK 目录不存在: ${SDK_DIR}"
        echo "请检查 armino_ai_coding.env 中的 SDK_DIR 配置"
        exit 1
    fi

    PROJECT_DIR="${WORKSPACE_DIR}/${SOLUTION_DIR}/projects/${CURRENT_PROJECT}"
    if [ ! -d "${PROJECT_DIR}" ]; then
        echo "ERROR: 工程目录不存在: ${PROJECT_DIR}"
        echo "请检查 armino_ai_coding.env 中的 SOLUTION_DIR 和 CURRENT_PROJECT 配置"
        exit 1
    fi

    if [ ! -f "${PROJECT_DIR}/Makefile" ]; then
        echo "ERROR: 工程目录中缺少 Makefile: ${PROJECT_DIR}/Makefile"
        exit 1
    fi
}

update_makefile_sdk_dir() {
    local makefile="${PROJECT_DIR}/Makefile"
    local current_sdk
    current_sdk=$(grep -E '^SDK_DIR' "${makefile}" | head -1 | sed 's/.*=\s*//' | tr -d ' ' || true)

    if echo "${current_sdk}" | grep -q '$(abspath'; then
        echo "[INFO] Makefile 中 SDK_DIR 使用相对路径，更新为绝对路径: ${SDK_DIR}"
        sed_inplace "s|^SDK_DIR.*=.*|SDK_DIR = ${SDK_DIR}|" "${makefile}"
    fi
}

detect_docker_available() {
    if ! which docker > /dev/null 2>&1; then
        echo "[INFO] Docker 未安装，将使用本地 make 编译"
        return 1
    fi

    if ! docker info > /dev/null 2>&1; then
        echo "[INFO] Docker 未启动，将使用本地 make 编译"
        return 1
    fi

    local docker_image="bekencorp/armino-idk"
    local images_info
    images_info=$(docker images --format "{{.Repository}} {{.Tag}}" | grep "${docker_image}" | awk '{print $2}' || true)
    if [ -z "${images_info}" ]; then
        echo "[INFO] Docker 镜像 ${docker_image} 不存在，将使用本地 make 编译"
        return 1
    fi

    if [ ! -f "${PROJECT_DIR}/dbuild.sh" ]; then
        echo "[INFO] 工程目录中缺少 dbuild.sh，将使用本地 make 编译"
        return 1
    fi

    return 0
}

resolve_build_method() {
    if [ "${BUILD_METHOD}" = "auto" ]; then
        if detect_docker_available; then
            BUILD_METHOD="docker"
            echo "[INFO] Docker 环境就绪，使用 Docker 编译"
        elif is_macos; then
            # macOS 单机不支持本地 make, 不自动降级, 直接报错提示准备 Docker
            echo "ERROR: macOS 需使用 Docker 编译, 但 Docker 环境未就绪（未安装/未启动/缺少 bekencorp/armino-idk 镜像/缺少 dbuild.sh）"
            echo "请先准备好 Docker 环境后重试, 或显式使用 --method docker 查看具体缺失项"
            exit 1
        else
            BUILD_METHOD="make"
        fi
    fi
}

detect_need_clean() {
    local build_dir="${PROJECT_DIR}/build"

    if [ ! -d "${build_dir}" ]; then
        echo "[AUTO-CLEAN] 无历史构建，无需清除"
        DO_CLEAN=false
        return
    fi

    local build_marker
    build_marker=$(find "${build_dir}" -maxdepth 1 -type d -name "${SOC_TARGET}" 2>/dev/null | head -1)
    if [ -z "${build_marker}" ]; then
        echo "[AUTO-CLEAN] 无 ${SOC_TARGET} 构建记录，无需清除"
        DO_CLEAN=false
        return
    fi

    local build_time
    build_time=$(file_mtime "${build_marker}")

    local defconfig_newer=false
    for defconfig in "${PROJECT_DIR}"/ap/config/*/defconfig "${PROJECT_DIR}"/cp/config/*/defconfig; do
        if [ -f "${defconfig}" ]; then
            local defconfig_time
            defconfig_time=$(file_mtime "${defconfig}")
            if [ "${defconfig_time}" -gt "${build_time}" ]; then
                defconfig_newer=true
                echo "[AUTO-CLEAN] defconfig 已更新: $(basename $(dirname ${defconfig}))/defconfig"
                break
            fi
        fi
    done

    if [ "${defconfig_newer}" = true ]; then
        echo "[AUTO-CLEAN] defconfig 比上次构建更新，执行清除"
        DO_CLEAN=true
    else
        echo "[AUTO-CLEAN] defconfig 未变更，跳过清除"
        DO_CLEAN=false
    fi
}

resolve_clean() {
    case "${CLEAN_MODE}" in
        force)
            DO_CLEAN=true
            ;;
        skip)
            DO_CLEAN=false
            ;;
        auto)
            detect_need_clean
            ;;
    esac
}

do_clean() {
    echo "[CLEAN] 清除构建产物: ${PROJECT_DIR}/build/"
    rm -rf "${PROJECT_DIR}/build"
    echo "[CLEAN] 完成"
}

do_build_make() {
    echo "[BUILD] 本地 make 编译"
    echo "  工程目录: ${PROJECT_DIR}"
    echo "  SDK 路径: ${SDK_DIR}"
    echo "  目标芯片: ${SOC_TARGET}"
    echo ""

    cd "${PROJECT_DIR}"
    export SDK_DIR
    # 临时关闭 errexit, 以便捕获 make 退出码并输出格式化的失败提示
    set +e
    make ${SOC_TARGET} SDK_DIR="${SDK_DIR}" 2>&1
    local exit_code=$?
    set -e

    if [ ${exit_code} -eq 0 ]; then
        report_success
    else
        echo ""
        echo "========================================="
        echo "  编译失败 (exit code: ${exit_code})"
        echo "========================================="
        exit ${exit_code}
    fi
}

do_build_docker() {
    echo "[BUILD] Docker 编译"
    echo "  工程目录: ${PROJECT_DIR}"
    echo "  SDK 路径: ${SDK_DIR}"
    echo "  目标芯片: ${SOC_TARGET}"
    echo ""

    cd "${PROJECT_DIR}"
    chmod +x ./dbuild.sh
    export SDK_DIR
    # 临时关闭 errexit, 以便捕获 dbuild.sh 退出码并输出格式化的失败提示
    set +e
    ./dbuild.sh ${SOC_TARGET} 2>&1
    local exit_code=$?
    set -e

    if [ ${exit_code} -eq 0 ]; then
        report_success
    else
        echo ""
        echo "========================================="
        echo "  编译失败 (exit code: ${exit_code})"
        echo "========================================="
        exit ${exit_code}
    fi
}

do_menuconfig() {
    echo "[MENUCONFIG] 打开配置界面"
    echo "  工程目录: ${PROJECT_DIR}"
    echo ""

    # menuconfig 需要交互式终端, 非交互环境下直接给出手动执行命令并退出
    if [ ! -t 0 ]; then
        echo "[WARN] 当前非交互式终端, 无法直接打开 menuconfig。"
        echo "请在终端中手动执行以下命令:"
        echo "  cd ${PROJECT_DIR}"
        if [ "${BUILD_METHOD}" = "docker" ]; then
            echo "  ./dbuild.sh ${SOC_TARGET} ${SOC_TARGET}_ap_menuconfig"
            echo "  ./dbuild.sh ${SOC_TARGET} ${SOC_TARGET}_cp_menuconfig"
        else
            echo "  make ${SOC_TARGET} SDK_DIR=\"${SDK_DIR}\" ${SOC_TARGET}_ap_menuconfig"
            echo "  make ${SOC_TARGET} SDK_DIR=\"${SDK_DIR}\" ${SOC_TARGET}_cp_menuconfig"
        fi
        exit 0
    fi

    cd "${PROJECT_DIR}"
    export SDK_DIR

    if [ "${BUILD_METHOD}" = "docker" ]; then
        chmod +x ./dbuild.sh
        ./dbuild.sh ${SOC_TARGET} menuconfig
    else
        make ${SOC_TARGET} SDK_DIR="${SDK_DIR}" menuconfig
    fi
}

report_success() {
    local bin_path="${PROJECT_DIR}/build/${SOC_TARGET}/${CURRENT_PROJECT}/package/all-app.bin"

    echo ""
    echo "========================================="
    echo "  编译成功!"
    echo "========================================="

    if [ -f "${bin_path}" ]; then
        local file_size
        file_size=$(du -h "${bin_path}" | cut -f1)
        echo "  固件路径: ${bin_path}"
        echo "  固件大小: ${file_size}"
    else
        echo "  [WARN] 未在预期路径找到 all-app.bin"
        echo "  预期路径: ${bin_path}"
        echo "  请检查 build/ 目录下的实际产物"

        local build_dir="${PROJECT_DIR}/build"
        if [ -d "${build_dir}" ]; then
            echo ""
            echo "  build/ 目录下找到的 bin 文件:"
            find "${build_dir}" -name "*.bin" -type f 2>/dev/null | while read -r f; do
                local sz
                sz=$(du -h "$f" | cut -f1)
                echo "    ${f} (${sz})"
            done
        fi
    fi
}

# ===== Main =====
parse_args "$@"

# scan 动作不需要 env 文件，直接扫描工作空间
if [ "${BUILD_ACTION}" = "scan" ]; then
    scan_workspace
    exit 0
fi

read_env
validate_paths
update_makefile_sdk_dir
resolve_build_method
resolve_clean

echo "========================================="
echo "  ARMINO 工程编译 (${SOC_TARGET})"
echo "========================================="
echo "  方案目录: ${SOLUTION_DIR}"
echo "  工程名称: ${CURRENT_PROJECT}"
echo "  编译方式: ${BUILD_METHOD}"
echo "  编译动作: ${BUILD_ACTION}"
echo "  编译前清除: ${DO_CLEAN}"
echo "========================================="
echo ""

if [ "${DO_CLEAN}" = true ]; then
    do_clean
    echo ""
fi

case "${BUILD_ACTION}" in
    build)
        if [ "${BUILD_METHOD}" = "docker" ]; then
            do_build_docker
        else
            do_build_make
        fi
        ;;
    clean)
        do_clean
        ;;
    menuconfig)
        do_menuconfig
        ;;
    *)
        echo "ERROR: 未知编译动作: ${BUILD_ACTION}"
        echo "支持的动作: build, clean, menuconfig, scan"
        exit 1
        ;;
esac
