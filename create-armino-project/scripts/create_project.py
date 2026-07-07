#!/usr/bin/env python3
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

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path


BASE_PROJECT_REL = Path("projects") / "app"
ENV_FILE_NAME = "armino_ai_coding.env"


class CreateProjectError(Exception):
    pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create an ARMINO solution project from SDK projects/app.",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("solution_dir", help="方案根目录名 (在工作空间根目录下创建)")
    parser.add_argument("project_name", help="工程名称 (英文+下划线, 如 scooter_1280_720)")
    parser.add_argument("--workspace", default="", help="工作空间根目录")
    return parser.parse_args()


def workspace_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_ws = os.environ.get("WORKSPACE_DIR", "").strip()
    if env_ws:
        return Path(env_ws).expanduser().resolve()
    probe = Path.cwd().resolve()
    while True:
        if (probe / ENV_FILE_NAME).is_file():
            return probe
        if probe.parent == probe:
            break
        probe = probe.parent
    return Path.cwd().resolve()


def validate_relative_name(value: str, label: str) -> None:
    path = Path(value)
    if not value.strip():
        raise CreateProjectError(f"ERROR: {label} 不能为空")
    if path.is_absolute() or any(part == ".." for part in path.parts):
        raise CreateProjectError(f"ERROR: {label} 必须是工作空间下的相对目录名: {value}")


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def create_env_file(env_file: Path, sdk_path: str, solution_dir: str, current_project: str) -> None:
    env_file.write_text(
        "\n".join(
            [
                "# ARMINO 工程配置文件",
                "# 由 create-armino-project skill 使用，请根据实际环境修改",
                "",
                "# ARMINO SDK 根目录路径 (相对路径按工作空间解析，留空时脚本会自动扫描并回填)",
                f"SDK_DIR={sdk_path}",
                "",
                "# 当前方案目录名 (相对于工作空间的目录名, 如 solution)",
                f"SOLUTION_DIR={solution_dir}",
                "",
                "# 当前工程名称 (projects/ 下的子目录名, 如 scooter_1280_720)",
                f"CURRENT_PROJECT={current_project}",
                "",
            ]
        ),
        encoding="utf-8",
    )


def workspace_relative_path(root: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def set_env_field(env_file: Path, key: str, value: str, comment: str = "") -> None:
    if not env_file.is_file():
        create_env_file(env_file, "", "", "")

    lines = env_file.read_text(encoding="utf-8").splitlines()
    replaced = False
    updated_lines: list[str] = []

    for line in lines:
        if re.match(rf"^\s*{re.escape(key)}\s*=", line):
            updated_lines.append(f"{key}={value}")
            replaced = True
        else:
            updated_lines.append(line)

    if not replaced:
        if updated_lines and updated_lines[-1] != "":
            updated_lines.append("")
        if comment:
            updated_lines.append(f"# {comment}")
        updated_lines.append(f"{key}={value}")

    env_file.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")


def update_env_file(root: Path, env_file: Path, sdk_path: Path) -> None:
    set_env_field(env_file, "SDK_DIR", workspace_relative_path(root, sdk_path))


def update_env_project_info(env_file: Path, solution_name: str, project_name: str) -> None:
    set_env_field(env_file, "SOLUTION_DIR", solution_name, "当前方案目录名 (相对于工作空间的目录名, 如 solution)")
    set_env_field(env_file, "CURRENT_PROJECT", project_name, "当前工程名称 (projects/ 下的子目录名, 如 scooter_1280_720)")


def is_valid_sdk_dir(path: Path) -> bool:
    return (path / BASE_PROJECT_REL / "CMakeLists.txt").is_file()


def resolve_workspace_path(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (root / path).resolve()


def resolve_sdk_dir(root: Path, env_file: Path) -> Path:
    values = read_env_file(env_file)
    cfg_val = values.get("SDK_DIR", "")
    if cfg_val:
        cfg_path = resolve_workspace_path(root, cfg_val)
        if is_valid_sdk_dir(cfg_path):
            return cfg_path.resolve()
        print(
            f"[WARN] 配置文件中 SDK_DIR={cfg_val}，但 {cfg_path / BASE_PROJECT_REL} 不存在，跳过",
            file=sys.stderr,
        )

    for item in sorted(root.iterdir()):
        if item.is_dir() and is_valid_sdk_dir(item):
            found = item.resolve()
            print(f"[INFO] 自动检测到 SDK: {found}", file=sys.stderr)
            print(f"[INFO] 已将 SDK_DIR 写入配置文件: {env_file}", file=sys.stderr)
            print(f"[INFO] 如需修改，请编辑 {env_file} 中的 SDK_DIR", file=sys.stderr)
            update_env_file(root, env_file, found)
            return found

    raise CreateProjectError(
        "ERROR: 无法找到 SDK 目录\n\n"
        "请通过以下方式之一配置 SDK 路径:\n"
        f"  方式 1: 创建配置文件 {env_file}，内容为:\n"
        "    SDK_DIR=bk_avdk_smp_sdk\n\n"
        f"  方式 2: 将 SDK 目录放到工作空间 {root}/ 下"
    )


def inject_components_dir(cmake_file: Path) -> None:
    text = cmake_file.read_text(encoding="utf-8")
    if "EXTRA_COMPONENTS_DIRS" in text:
        return

    insertion = (
        "set(EXTRA_COMPONENTS_DIRS\n"
        "    ${CMAKE_CURRENT_SOURCE_DIR}/../../components\n"
        ")\n\n"
    )
    pattern = re.compile(r"^(\s*project\s*\()", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        cmake_file.write_text(insertion + text, encoding="utf-8")
        return

    text = text[: match.start()] + insertion + text[match.start() :]
    cmake_file.write_text(text, encoding="utf-8")


def write_dbuild_sh(path: Path) -> None:
    path.write_text(
        """#!/bin/bash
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

set -e

export BK_SOLUTION_MODE=1
_SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
export SOLUTION_DIR="$(cd "${_SCRIPT_DIR}/../.." && pwd)"
export PROJECT_DIR="projects/$(basename "${_SCRIPT_DIR}")"

check_sdk_dir() {
    if [ ! -f "$1/tools/build_tools/docker_build/dbuild.sh" ]; then
        echo "sdk directory not found: $1, please set SDK_DIR environment variable"
        exit 1
    fi
}

main() {
    SDK_DIR=${SDK_DIR:-$(cd "${SOLUTION_DIR}/../bk_avdk_smp_sdk" && pwd)}
    DOCKER_BUILD_SCRIPT="${SDK_DIR}/dbuild.sh"

    check_sdk_dir "$SDK_DIR"

    "$DOCKER_BUILD_SCRIPT" "$@"
}

main "$@"
""",
        encoding="utf-8",
    )
    try:
        path.chmod(path.stat().st_mode | 0o111)
    except OSError:
        pass


def write_dbuild_ps1(path: Path) -> None:
    path.write_text(
        """# Copyright 2026 BEKEN Corporation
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

$ErrorActionPreference = "Stop"
$env:BK_SOLUTION_MODE = "1"
$env:SOLUTION_DIR = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\\.."))
$env:PROJECT_DIR = "projects/$([System.IO.Path]::GetFileName($PSScriptRoot))"

function Check-SdkDir {
    param (
        [string]$SdkDir
    )

    $dbuildPath = Join-Path -Path $SdkDir -ChildPath "tools\\build_tools\\docker_build\\dbuild.sh"
    if (-not (Test-Path $dbuildPath)) {
        Write-Host "sdk directory not found: $SdkDir, please set SDK_DIR environment variable" -ForegroundColor Red
        exit 1
    }
}

function Main {
    if ([string]::IsNullOrEmpty($env:SDK_DIR)) {
        $env:SDK_DIR = [System.IO.Path]::GetFullPath((Join-Path $env:SOLUTION_DIR "..\\bk_avdk_smp_sdk"))
    }

    $dockerBuildScript = Join-Path -Path $env:SDK_DIR -ChildPath "dbuild.ps1"
    Check-SdkDir -SdkDir $env:SDK_DIR

    & $dockerBuildScript @args
}

Main @args
""",
        encoding="utf-8",
    )


def write_gitignore(path: Path) -> None:
    path.write_text("build/\n*.o\n*.a\n*.elf\n*.bin\n*.map\n", encoding="utf-8")


def create_project(root: Path, solution_name: str, project_name: str) -> None:
    validate_relative_name(solution_name, "solution_dir")
    validate_relative_name(project_name, "project_name")

    env_file = root / ENV_FILE_NAME
    sdk_dir = resolve_sdk_dir(root, env_file)
    base_project_dir = sdk_dir / BASE_PROJECT_REL

    if not (base_project_dir / "CMakeLists.txt").is_file():
        raise CreateProjectError(
            f"ERROR: SDK 中未找到基础工程 {base_project_dir}\n"
            f"       请确认 SDK 完整 (应包含 {BASE_PROJECT_REL.as_posix()}/CMakeLists.txt)。"
        )

    solution_dir = root / solution_name
    project_dir = solution_dir / "projects" / project_name
    components_dir = solution_dir / "components"

    if project_dir.exists():
        raise CreateProjectError(f"ERROR: {project_dir} 已存在，请先删除或使用其他名称")

    print(f"=== 创建 ARMINO 工程: {project_name} ===")
    print(f"  SDK:        {sdk_dir}")
    print(f"  基础工程:   {base_project_dir}")
    print(f"  方案目录:   {solution_dir}")
    print()

    print(f"[1/5] 创建方案根目录 {solution_name}/ 与 components/...")
    (solution_dir / "projects").mkdir(parents=True, exist_ok=True)
    components_dir.mkdir(parents=True, exist_ok=True)

    print(f"[2/5] 以 SDK 的 {BASE_PROJECT_REL.as_posix()} 为基础拷贝到 projects/{project_name}/...")
    shutil.copytree(base_project_dir, project_dir)
    shutil.rmtree(project_dir / "build", ignore_errors=True)

    print("[3/5] 注入方案 components 目录到 CMakeLists.txt...")
    cmake_file = project_dir / "CMakeLists.txt"
    if cmake_file.is_file():
        inject_components_dir(cmake_file)

    print("[4/5] 生成 dbuild.sh / dbuild.ps1 / .gitignore...")
    write_dbuild_sh(project_dir / "dbuild.sh")
    write_dbuild_ps1(project_dir / "dbuild.ps1")
    gitignore = project_dir / ".gitignore"
    if not gitignore.is_file():
        write_gitignore(gitignore)

    print(f"[5/5] 更新配置文件 {ENV_FILE_NAME} (SOLUTION_DIR / CURRENT_PROJECT)...")
    update_env_project_info(env_file, solution_name, project_name)

    print()
    print("=== 工程骨架创建完成 ===")
    print(f"  方案根目录: {solution_dir}")
    print(f"  SOLUTION_DIR={solution_name}")
    print(f"  CURRENT_PROJECT={project_name}")
    print()
    print(f"工程以 SDK 的 {BASE_PROJECT_REL.as_posix()} 工程为基础拷贝生成:")
    print("  - CMakeLists.txt 已注入 EXTRA_COMPONENTS_DIRS 指向 ../../components")
    print("  - 已生成 dbuild.sh / dbuild.ps1 (docker 方案模式编译入口)")
    print("  - ap/cp 代码、config、partitions 均直接来自 SDK app 工程")
    print(f"  - 编译目标芯片由 {ENV_FILE_NAME} 的 CHIP 决定 (由编译 skill 处理)")


def main() -> int:
    args = parse_args()
    try:
        create_project(workspace_dir(args.workspace), args.solution_dir, args.project_name)
    except CreateProjectError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"ERROR: 文件操作失败: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
