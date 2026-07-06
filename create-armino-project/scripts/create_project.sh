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

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE_DIR="$(pwd)"
ENV_FILE="${WORKSPACE_DIR}/armino_ai_coding.env"

# SDK 中作为基础工程的模板工程 (相对 SDK 根目录)
BASE_PROJECT_REL="projects/app"

sed_inplace() {
    if sed --version >/dev/null 2>&1; then
        sed -i "$@"
    else
        local script="$1"
        shift
        sed -i '' "${script}" "$@"
    fi
}

usage() {
    echo "Usage: $0 <solution_dir> <project_name>"
    echo "  solution_dir:  方案根目录名 (在当前工作目录下创建)"
    echo "  project_name:  工程名称 (英文+下划线, 如 scooter_1280_720)"
    echo ""
    echo "新工程直接以 SDK 的 ${BASE_PROJECT_REL} 工程为基础拷贝生成 (与芯片无关)。"
    echo "SDK 路径按以下优先级自动查找:"
    echo "  1. 配置文件 armino_ai_coding.env 中的 SDK_DIR"
    echo "  2. 工作空间下自动扫描含 projects/app 的子目录"
    exit 1
}

read_env_field() {
    local key="$1"
    [ -f "${ENV_FILE}" ] || { echo ""; return; }
    grep -E "^${key}=" "${ENV_FILE}" | head -1 | cut -d'=' -f2- | tr -d ' "'"'" || true
}

update_env_file() {
    local sdk_path="$1"
    if [ -f "${ENV_FILE}" ]; then
        sed_inplace "s|^SDK_DIR=.*|SDK_DIR=${sdk_path}|" "${ENV_FILE}"
    else
        create_env_file "${sdk_path}" "" ""
    fi
}

create_env_file() {
    local sdk_path="$1"
    local solution_dir="$2"
    local current_project="$3"
    cat > "${ENV_FILE}" << EOF
# ARMINO 工程配置文件
# 由 create-armino-project skill 使用，请根据实际环境修改

# ARMINO SDK 根目录的绝对路径 (留空时脚本会自动扫描并回填)
SDK_DIR=${sdk_path}

# 当前方案目录名 (相对于工作空间的目录名, 如 solution)
SOLUTION_DIR=${solution_dir}

# 当前工程名称 (projects/ 下的子目录名, 如 scooter_1280_720)
CURRENT_PROJECT=${current_project}
EOF
}

set_env_field() {
    local key="$1"
    local value="$2"
    local comment="$3"
    if [ ! -f "${ENV_FILE}" ]; then
        create_env_file "" "" ""
    fi
    if grep -q "^${key}=" "${ENV_FILE}"; then
        sed_inplace "s|^${key}=.*|${key}=${value}|" "${ENV_FILE}"
    else
        echo "" >> "${ENV_FILE}"
        [ -n "${comment}" ] && echo "# ${comment}" >> "${ENV_FILE}"
        echo "${key}=${value}" >> "${ENV_FILE}"
    fi
}

update_env_project_info() {
    local solution_name="$1"
    local project_name="$2"
    set_env_field "SOLUTION_DIR" "${solution_name}" "当前方案目录名 (相对于工作空间的目录名, 如 solution)"
    set_env_field "CURRENT_PROJECT" "${project_name}" "当前工程名称 (projects/ 下的子目录名, 如 scooter_1280_720)"
}

resolve_sdk_dir() {
    # 优先级 1: 从配置文件读取
    if [ -f "${ENV_FILE}" ]; then
        local cfg_val
        cfg_val=$(read_env_field SDK_DIR)
        if [ -n "${cfg_val}" ] && [ -d "${cfg_val}/${BASE_PROJECT_REL}" ]; then
            echo "${cfg_val}"
            return 0
        fi
        if [ -n "${cfg_val}" ]; then
            echo "[WARN] 配置文件中 SDK_DIR=${cfg_val}，但 ${cfg_val}/${BASE_PROJECT_REL} 不存在，跳过" >&2
        fi
    fi

    # 优先级 2: 在工作空间一级子目录中自动扫描
    local found=""
    for dir in "${WORKSPACE_DIR}"/*/; do
        if [ -f "${dir}${BASE_PROJECT_REL}/CMakeLists.txt" ]; then
            found="${dir%/}"
            break
        fi
    done

    if [ -n "${found}" ]; then
        echo "[INFO] 自动检测到 SDK: ${found}" >&2
        echo "[INFO] 已将 SDK_DIR 写入配置文件: ${ENV_FILE}" >&2
        echo "[INFO] 如需修改，请编辑 ${ENV_FILE} 中的 SDK_DIR" >&2
        update_env_file "${found}"
        echo "${found}"
        return 0
    fi

    return 1
}

# 在拷贝来的根级 CMakeLists.txt 中注入 EXTRA_COMPONENTS_DIRS,
# 让方案的 components/ 目录 (../../components) 参与编译。
inject_components_dir() {
    local cmake_file="$1"
    if grep -q "EXTRA_COMPONENTS_DIRS" "${cmake_file}"; then
        return 0
    fi
    awk '
        /^[[:space:]]*project[[:space:]]*\(/ && !done {
            print "set(EXTRA_COMPONENTS_DIRS"
            print "    ${CMAKE_CURRENT_SOURCE_DIR}/../../components"
            print ")"
            print ""
            done = 1
        }
        { print }
    ' "${cmake_file}" > "${cmake_file}.tmp" && mv "${cmake_file}.tmp" "${cmake_file}"
}

# 生成 docker 编译入口 dbuild.sh (方案模式)
write_dbuild_sh() {
    local dst="$1"
    cat > "${dst}" << 'EOF'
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

export BK_SOLUTION_MODE=1
_SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
export SOLUTION_DIR="$(cd "${_SCRIPT_DIR}/../.." && pwd)"
export PROJECT_DIR="projects/$(basename "${_SCRIPT_DIR}")"

function check_sdk_dir() {
    if [ ! -f $1/tools/build_tools/docker_build/dbuild.sh ]; then
        echo "sdk directory not found: $1, please set SDK_DIR environment variable"
        exit 1
    fi
}


function main() {
    SDK_DIR=${SDK_DIR:-$(cd "${SOLUTION_DIR}/../bk_avdk_smp_sdk" && pwd)}
    DOCKER_BUILD_SRCIPT=${SDK_DIR}/dbuild.sh

    check_sdk_dir $SDK_DIR

    $DOCKER_BUILD_SRCIPT $@
}

main $@
EOF
}

# 生成 docker 编译入口 dbuild.ps1 (方案模式)
write_dbuild_ps1() {
    local dst="$1"
    cat > "${dst}" << 'EOF'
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

$env:BK_SOLUTION_MODE = 1
$env:SOLUTION_DIR = [System.IO.Path]::GetFullPath("..\..")

function Check-SdkDir {
    param (
        [string]$SdkDir
    )

    $dbuildPath = Join-Path -Path $SdkDir -ChildPath "tools\build_tools\docker_build\dbuild.sh"

    if (-not (Test-Path $dbuildPath)) {
        Write-Host "sdk directory not found: $SdkDir, please set SDK_DIR environment variable" -ForegroundColor Red
        exit 1
    }
}

function Main {
    if ([string]::IsNullOrEmpty($env:SDK_DIR)) {
        $env:SDK_DIR = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
    }

    $currentDir = (Get-Location).Path
    $currentDir = [System.IO.Path]::GetFullPath($currentDir)

    $projectDir = $currentDir.Replace($solutionDir + "\", "").Replace("\", "/")
    $env:PROJECT_DIR = $projectDir
    $dockerBuildScript = Join-Path -Path $env:SDK_DIR -ChildPath "dbuild.ps1"

    Check-SdkDir -SdkDir $env:SDK_DIR

    & $dockerBuildScript "$args"
}

Main "$args"
EOF
}

# 生成工程 .gitignore
write_gitignore() {
    local dst="$1"
    cat > "${dst}" << 'EOF'
build/
*.o
*.a
*.elf
*.bin
*.map
EOF
}

if [ $# -lt 2 ]; then
    usage
fi

SOLUTION_NAME="$1"
PROJECT_NAME="$2"

SOLUTION_DIR="${WORKSPACE_DIR}/${SOLUTION_NAME}"
PROJECT_DIR="${SOLUTION_DIR}/projects/${PROJECT_NAME}"
COMPONENTS_DIR="${SOLUTION_DIR}/components"

SDK_DIR=""
if ! SDK_DIR=$(resolve_sdk_dir); then
    echo "ERROR: 无法找到 SDK 目录"
    echo ""
    echo "请通过以下方式之一配置 SDK 路径:"
    echo "  方式 1: 创建配置文件 ${ENV_FILE}，内容为:"
    echo "    SDK_DIR=/path/to/your/armino/sdk"
    echo ""
    echo "  方式 2: 将 SDK 目录放到工作空间 ${WORKSPACE_DIR}/ 下"
    exit 1
fi

BASE_PROJECT_DIR="${SDK_DIR}/${BASE_PROJECT_REL}"
if [ ! -f "${BASE_PROJECT_DIR}/CMakeLists.txt" ]; then
    echo "ERROR: SDK 中未找到基础工程 ${BASE_PROJECT_DIR}" >&2
    echo "       请确认 SDK 完整 (应包含 ${BASE_PROJECT_REL}/CMakeLists.txt)。" >&2
    exit 1
fi

if [ -d "${PROJECT_DIR}" ]; then
    echo "ERROR: ${PROJECT_DIR} 已存在，请先删除或使用其他名称"
    exit 1
fi

echo "=== 创建 ARMINO 工程: ${PROJECT_NAME} ==="
echo "  SDK:        ${SDK_DIR}"
echo "  基础工程:   ${BASE_PROJECT_DIR}"
echo "  方案目录:   ${SOLUTION_DIR}"
echo ""

echo "[1/5] 创建方案根目录 ${SOLUTION_NAME}/ 与 components/..."
mkdir -p "${SOLUTION_DIR}/projects"
mkdir -p "${COMPONENTS_DIR}"

echo "[2/5] 以 SDK 的 ${BASE_PROJECT_REL} 为基础拷贝到 projects/${PROJECT_NAME}/..."
mkdir -p "${PROJECT_DIR}"
cp -r "${BASE_PROJECT_DIR}/." "${PROJECT_DIR}/"
# 清理可能存在的编译产物
rm -rf "${PROJECT_DIR}/build"

echo "[3/5] 注入方案 components 目录到 CMakeLists.txt..."
if [ -f "${PROJECT_DIR}/CMakeLists.txt" ]; then
    inject_components_dir "${PROJECT_DIR}/CMakeLists.txt"
fi

echo "[4/5] 生成 dbuild.sh / dbuild.ps1 / .gitignore..."
write_dbuild_sh "${PROJECT_DIR}/dbuild.sh"
write_dbuild_ps1 "${PROJECT_DIR}/dbuild.ps1"
chmod +x "${PROJECT_DIR}/dbuild.sh"
[ -f "${PROJECT_DIR}/.gitignore" ] || write_gitignore "${PROJECT_DIR}/.gitignore"

echo "[5/5] 更新配置文件 armino_ai_coding.env (SOLUTION_DIR / CURRENT_PROJECT)..."
update_env_project_info "${SOLUTION_NAME}" "${PROJECT_NAME}"

echo ""
echo "=== 工程骨架创建完成 ==="
echo "  方案根目录: ${SOLUTION_DIR}"
echo "  SOLUTION_DIR=${SOLUTION_NAME}"
echo "  CURRENT_PROJECT=${PROJECT_NAME}"
echo ""
echo "工程以 SDK 的 ${BASE_PROJECT_REL} 工程为基础拷贝生成:"
echo "  - CMakeLists.txt 已注入 EXTRA_COMPONENTS_DIRS 指向 ../../components"
echo "  - 已生成 dbuild.sh / dbuild.ps1 (docker 方案模式编译入口)"
echo "  - ap/cp 代码、config、partitions 均直接来自 SDK app 工程"
echo "  - 编译目标芯片由 armino_ai_coding.env 的 CHIP 决定 (由编译 skill 处理)"
