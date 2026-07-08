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
import platform
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


DOCKER_IMAGE = "bekencorp/armino-idk"
DOCKER_IMAGE_LOWEST_VERSION = (1, 2)


class BuildError(Exception):
    pass


def workspace_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_ws = os.environ.get("WORKSPACE_DIR", "").strip()
    if env_ws:
        return Path(env_ws).expanduser().resolve()
    probe = Path.cwd().resolve()
    while True:
        if (probe / "armino_ai_coding.env").is_file():
            return probe
        if probe.parent == probe:
            break
        probe = probe.parent
    return Path.cwd().resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build ARMINO solution project.",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--method",
        choices=("auto", "make", "docker"),
        default="auto",
        help="编译方式 (默认: auto; Linux 为 Docker 优先, Windows 为 ARMINO_BASH_PATH 优先否则 Docker)",
    )
    parser.add_argument(
        "--action",
        choices=("build", "clean", "menuconfig", "scan"),
        default="build",
        help="编译动作 (默认: build)",
    )
    parser.add_argument("--clean", action="store_true", help="强制编译前清除旧产物")
    parser.add_argument("--no-clean", action="store_true", help="强制不清除")
    parser.add_argument("--workspace", default="", help="工作空间根目录")
    return parser.parse_args()


def host_platform() -> str:
    system = platform.system().lower()
    if system == "linux":
        return "linux"
    if system == "darwin":
        return "macos"
    if system == "windows":
        return "windows"
    return system or "unknown"


def is_hidden(path: Path) -> bool:
    return path.name.startswith(".")


def scan_workspace(root: Path) -> None:
    print(f"[SCAN] 扫描工作空间: {root}")
    print()

    found_any = False

    print("[SCAN] === SDK 目录 ===")
    sdk_count = 0
    for item in sorted(root.iterdir()):
        if not item.is_dir() or is_hidden(item):
            continue
        if (item / "tools" / "build_tools").is_dir():
            print(f"SCAN_SDK:{item.resolve()}")
            sdk_count += 1
            found_any = True
    if sdk_count == 0:
        print("SCAN_SDK_NONE:未找到 SDK 目录（需包含 tools/build_tools/ 子目录）")
    print()

    print("[SCAN] === 方案目录与工程 ===")
    solution_count = 0
    for item in sorted(root.iterdir()):
        if not item.is_dir() or is_hidden(item):
            continue
        if (item / "tools" / "build_tools").is_dir():
            continue
        projects_dir = item / "projects"
        if not projects_dir.is_dir():
            continue

        projects = [
            p for p in sorted(projects_dir.iterdir())
            if p.is_dir() and (p / "Makefile").is_file()
        ]
        if not projects:
            continue

        print(f"SCAN_SOLUTION:{item.name}")
        solution_count += 1
        found_any = True
        for project in projects:
            print(f"SCAN_PROJECT:{item.name}/{project.name}")

    if solution_count == 0:
        print("SCAN_SOLUTION_NONE:未找到方案目录（需包含 projects/<工程>/Makefile）")

    print()
    if not found_any:
        print("[SCAN] 工作空间中未找到任何有效的 SDK 或方案工程")
        print("[SCAN] 请确认工作空间路径正确，或使用 create-armino-project Skill 创建工程")
        raise SystemExit(1)
    print("[SCAN] 扫描完成")


def read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise BuildError(
            f"ENV_MISSING:配置文件不存在: {path}\n"
            "HINT:请先打开可视化配置面板补齐配置；或用 --action scan 扫描后创建 armino_ai_coding.env"
        )

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def load_config(root: Path) -> dict[str, str]:
    env_file = root / "armino_ai_coding.env"
    values = read_env_file(env_file)
    required = ("CHIP", "SDK_DIR", "SOLUTION_DIR", "CURRENT_PROJECT")
    missing = [name for name in required if not values.get(name)]
    if missing:
        raise BuildError(
            f"ENV_INCOMPLETE:以下字段缺失: {' '.join(missing)}\n"
            "HINT:请先打开可视化配置面板补齐配置(芯片无默认值, 必须明确选择)"
        )
    return values


def resolve_workspace_path(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (root / path).resolve()


def validate_paths(root: Path, config: dict[str, str]) -> tuple[Path, Path, Path]:
    sdk_dir = resolve_workspace_path(root, config["SDK_DIR"])
    solution_root = (root / config["SOLUTION_DIR"]).resolve()
    project_dir = (solution_root / "projects" / config["CURRENT_PROJECT"]).resolve()

    if not sdk_dir.is_dir():
        raise BuildError(f"ERROR: SDK 目录不存在: {sdk_dir}\n请检查 armino_ai_coding.env 中的 SDK_DIR 配置")
    if not solution_root.is_dir():
        raise BuildError(f"ERROR: 方案目录不存在: {solution_root}\n请检查 armino_ai_coding.env 中的 SOLUTION_DIR 配置")
    if not project_dir.is_dir():
        raise BuildError(
            f"ERROR: 工程目录不存在: {project_dir}\n"
            "请检查 armino_ai_coding.env 中的 SOLUTION_DIR 和 CURRENT_PROJECT 配置"
        )
    if not (project_dir / "Makefile").is_file():
        raise BuildError(f"ERROR: 工程目录中缺少 Makefile: {project_dir / 'Makefile'}")
    return sdk_dir, solution_root, project_dir


def command_exists(command: str) -> bool:
    return shutil.which(command) is not None


def run_command(command: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> int:
    proc = subprocess.run(command, cwd=str(cwd) if cwd else None, env=env)
    return proc.returncode


def capture_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def parse_version(tag: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?.*", tag)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2) or "0")


def find_docker_image_tag(docker_cmd: str) -> str:
    result = capture_command([docker_cmd, "images", "--format", "{{.Repository}} {{.Tag}}"])
    if result.returncode != 0:
        raise BuildError(result.stderr.strip() or "ERROR: 无法查询 Docker 镜像列表")

    candidates: list[tuple[tuple[int, int], str]] = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[0] != DOCKER_IMAGE:
            continue
        version = parse_version(parts[1])
        if version is not None:
            candidates.append((version, parts[1]))

    if not candidates:
        raise BuildError(f"ERROR: Docker 镜像 {DOCKER_IMAGE} 不存在或 tag 非版本号，请先导入 tag >= 1.0 的镜像")

    version, tag = max(candidates, key=lambda item: item[0])
    if version < DOCKER_IMAGE_LOWEST_VERSION:
        raise BuildError("ERROR: Docker 镜像版本过旧，最低要求为 1.0")
    return tag


def check_docker_available() -> tuple[str, str]:
    docker_cmd = "docker"
    if not command_exists(docker_cmd):
        raise BuildError("ERROR: Docker 未安装或不在 PATH 中")

    result = capture_command([docker_cmd, "info"])
    if result.returncode != 0:
        raise BuildError("ERROR: Docker 未启动或当前用户无法访问 Docker daemon")

    tag = find_docker_image_tag(docker_cmd)
    return docker_cmd, tag


ARMINO_BASH_DOCS = {
    "bk7258": "https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7258/zh_CN/v3.1.1/get-started/index.html",
    "bk7259": "https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html",
}


def armino_bash_root(config: dict[str, str], *, required: bool = False) -> Path | None:
    value = (
        config.get("ARMINO_BASH_PATH", "").strip()
        or os.environ.get("ARMINO_BASH_PATH", "").strip()
    )
    if not value:
        if required:
            raise BuildError(
                "ERROR: Windows 本地编译需要配置 ARMINO_BASH_PATH\n"
                "HINT: 请在配置面板或 armino_ai_coding.env 中填写 Armino Bash 安装目录"
            )
        return None
    root = Path(value).expanduser().resolve()
    if not (root / "export.sh").is_file():
        raise BuildError(
            f"ERROR: ARMINO_BASH_PATH 无效: {value}\n"
            "HINT: 请指向有效的 Armino Bash 安装根目录"
        )
    return root


def resolve_build_method(requested: str, current_platform: str, config: dict[str, str]) -> str:
    if requested == "make":
        if current_platform == "linux":
            return "make"
        if current_platform == "windows":
            armino_bash_root(config, required=True)
            return "armino-bash"
        raise BuildError("ERROR: macOS 不支持 --method make；请使用 --method docker")

    if requested == "docker":
        check_docker_available()
        return "docker"

    if current_platform == "linux":
        try:
            check_docker_available()
            print("[INFO] Docker 环境就绪，使用 Docker 编译")
            return "docker"
        except BuildError as exc:
            print(f"[INFO] Docker 不可用，将使用本地 make 编译: {exc}")
            return "make"

    if current_platform == "windows":
        root = armino_bash_root(config)
        if root is not None:
            print(f"[INFO] 已配置 ARMINO_BASH_PATH，使用 Armino Bash 本地编译: {root}")
            return "armino-bash"
        try:
            check_docker_available()
            chip = config.get("CHIP", "bk7259").lower()
            doc = ARMINO_BASH_DOCS.get(chip, ARMINO_BASH_DOCS["bk7259"])
            print("[INFO] 当前使用 Docker 编译。Windows 也支持 Armino Bash 本地编译（推荐，无需 Docker）。")
            print(f"[INFO] 安装与配置说明: {doc}")
            print("[INFO] 安装后在配置面板或 armino_ai_coding.env 中设置 ARMINO_BASH_PATH 即可优先使用本地编译。")
            print("[INFO] 未配置 ARMINO_BASH_PATH，使用 Docker 编译")
            return "docker"
        except BuildError as exc:
            chip = config.get("CHIP", "bk7259").lower()
            doc = ARMINO_BASH_DOCS.get(chip, ARMINO_BASH_DOCS["bk7259"])
            raise BuildError(
                "ERROR: Windows 编译需要配置 ARMINO_BASH_PATH 或准备 Docker 环境\n"
                f"{exc}\n"
                f"HINT: 推荐安装 Armino Bash 并在配置面板填写 ARMINO_BASH_PATH，说明见 {doc}"
            ) from exc

    if current_platform == "macos":
        try:
            check_docker_available()
            print("[INFO] Docker 环境就绪，使用 Docker 编译")
            return "docker"
        except BuildError as exc:
            raise BuildError(f"ERROR: macOS 仅支持 Docker 编译，但 Docker 环境未就绪\n{exc}") from exc

    raise BuildError(f"ERROR: 不支持的主机平台: {current_platform}")


def defconfigs(project_dir: Path) -> list[Path]:
    return list((project_dir / "ap" / "config").glob("*/defconfig")) + list(
        (project_dir / "cp" / "config").glob("*/defconfig")
    )


def detect_need_clean(project_dir: Path, chip: str) -> bool:
    build_dir = project_dir / "build"
    if not build_dir.is_dir():
        print("[AUTO-CLEAN] 无历史构建，无需清除")
        return False

    build_marker = build_dir / chip
    if not build_marker.is_dir():
        print(f"[AUTO-CLEAN] 无 {chip} 构建记录，无需清除")
        return False

    build_time = build_marker.stat().st_mtime
    for defconfig in defconfigs(project_dir):
        if defconfig.stat().st_mtime > build_time:
            print(f"[AUTO-CLEAN] defconfig 已更新: {defconfig.parent.name}/defconfig")
            print("[AUTO-CLEAN] defconfig 比上次构建更新，执行清除")
            return True

    print("[AUTO-CLEAN] defconfig 未变更，跳过清除")
    return False


def should_clean(args: argparse.Namespace, project_dir: Path, chip: str) -> bool:
    if args.clean:
        return True
    if args.no_clean:
        return False
    return detect_need_clean(project_dir, chip)


def do_clean(project_dir: Path) -> None:
    build_dir = project_dir / "build"
    print(f"[CLEAN] 清除构建产物: {build_dir}")
    shutil.rmtree(build_dir, ignore_errors=True)
    print("[CLEAN] 完成")


def docker_platform_options() -> list[str]:
    arch = platform.machine().lower()
    if arch not in {"x86_64", "amd64"}:
        return ["--platform", "linux/amd64"]
    return []


def docker_user_options(current_platform: str) -> list[str]:
    if current_platform == "windows" or not hasattr(os, "getuid"):
        return []
    return ["-u", str(os.getuid())]


def prepare_docker_build_dir(project_dir: Path, chip: str, project_name: str) -> None:
    """Ensure build output parent exists on host before Docker bind mount.

    On Windows Docker Desktop, container-side mkdir can fail if the bind-mounted
    parent path does not exist on the host yet.
    """
    build_out = project_dir / "build" / chip / project_name
    build_out.mkdir(parents=True, exist_ok=True)


def run_docker_build(
    sdk_dir: Path,
    solution_root: Path,
    project_name: str,
    chip: str,
    current_platform: str,
    extra_args: list[str] | None = None,
) -> int:
    docker_cmd, tag = check_docker_available()
    project_rel = f"projects/{project_name}"
    command = [
        docker_cmd,
        "run",
        *docker_platform_options(),
        "--rm",
        "-v",
        f"{sdk_dir}:/armino",
        "-v",
        f"{solution_root}:/solution",
        "-w",
        f"/solution/{project_rel}",
        *docker_user_options(current_platform),
        f"{DOCKER_IMAGE}:{tag}",
        "make",
        chip,
        *(extra_args or []),
        "SDK_DIR=/armino",
    ]
    print("[BUILD] Docker 编译")
    print(f"  Docker 镜像: {DOCKER_IMAGE}:{tag}")
    print(f"  SDK 路径: {sdk_dir}")
    print(f"  方案目录: {solution_root}")
    print(f"  容器工程目录: /solution/{project_rel}")
    print(f"  目标芯片: {chip}")
    print()
    return run_command(command)


def run_make_build(project_dir: Path, sdk_dir: Path, chip: str, extra_args: list[str] | None = None) -> int:
    if not command_exists("make"):
        raise BuildError("ERROR: 未找到 make 命令，请安装本地编译依赖或使用 --method docker")

    env = os.environ.copy()
    env["SDK_DIR"] = str(sdk_dir)
    command = ["make", chip, f"SDK_DIR={sdk_dir}", *(extra_args or [])]
    print("[BUILD] 本地 make 编译")
    print(f"  工程目录: {project_dir}")
    print(f"  SDK 路径: {sdk_dir}")
    print(f"  目标芯片: {chip}")
    print()
    return run_command(command, cwd=project_dir, env=env)


def run_armino_bash_build(
    project_dir: Path,
    sdk_dir: Path,
    chip: str,
    armino_bash_root: Path,
    extra_args: list[str] | None = None,
) -> int:
    bash_candidates = sorted((armino_bash_root / "Tools" / "Git").glob("*/bin/bash.exe"))
    if not bash_candidates:
        raise BuildError(f"ERROR: Armino Bash 安装不完整，未找到 bash.exe: {armino_bash_root}")
    bash_exe = bash_candidates[-1]
    ab_path = armino_bash_root.as_posix()
    project_path = project_dir.as_posix()
    sdk_path = sdk_dir.as_posix()
    make_args = " ".join(
        shlex.quote(arg) for arg in [chip, f"SDK_DIR={sdk_path}", *(extra_args or [])]
    )
    script = (
        f"export ARMINO_BASH_PATH={shlex.quote(ab_path)} && "
        f"source {shlex.quote(f'{ab_path}/export.sh')} && "
        f"cd {shlex.quote(project_path)} && "
        f"exec make {make_args}"
    )
    print("[BUILD] Armino Bash 本地编译")
    print(f"  Armino Bash: {armino_bash_root}")
    print(f"  工程目录: {project_dir}")
    print(f"  SDK 路径: {sdk_dir}")
    print(f"  目标芯片: {chip}")
    print()
    return run_command([str(bash_exe), "-lc", script])


def report_success(project_dir: Path, chip: str, project_name: str) -> None:
    bin_path = project_dir / "build" / chip / project_name / "package" / "all-app.bin"
    print()
    print("=========================================")
    print("  编译成功!")
    print("=========================================")
    if bin_path.is_file():
        size = bin_path.stat().st_size
        print(f"  固件路径: {bin_path}")
        print(f"  固件大小: {format_size(size)}")
        return

    print("  [WARN] 未在预期路径找到 all-app.bin")
    print(f"  预期路径: {bin_path}")
    build_dir = project_dir / "build"
    if build_dir.is_dir():
        print()
        print("  build/ 目录下找到的 bin 文件:")
        for item in build_dir.rglob("*.bin"):
            print(f"    {item} ({format_size(item.stat().st_size)})")


def format_size(size: int) -> str:
    units = ["B", "K", "M", "G"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)}{unit}"
            return f"{value:.1f}{unit}"
        value /= 1024
    return f"{size}B"


def print_menuconfig_hint(build_method: str, project_dir: Path, sdk_dir: Path, chip: str) -> None:
    print("[MENUCONFIG] 当前 Python 入口不直接执行交互式 menuconfig。")
    if build_method == "docker":
        print("Docker menuconfig 需要可靠的交互式 TTY，目前暂未接入。")
        print("请先使用 Linux 本地 make 或 Windows Armino Bash 方式执行 menuconfig，或后续单独扩展 Docker 交互入口。")
        return

    terminal_hint = "Armino Bash 终端" if build_method == "armino-bash" else "交互式终端"
    print(f"请在{terminal_hint}中手动执行以下命令:")
    print(f"  cd {project_dir}")
    print(f"  make {chip} SDK_DIR=\"{sdk_dir}\" {chip}_ap_menuconfig")
    print(f"  make {chip} SDK_DIR=\"{sdk_dir}\" {chip}_cp_menuconfig")


def main() -> int:
    args = parse_args()
    root = workspace_dir(args.workspace)

    if args.clean and args.no_clean:
        raise BuildError("ERROR: --clean 和 --no-clean 不能同时使用")

    if args.action == "scan":
        scan_workspace(root)
        return 0

    config = load_config(root)
    chip = config["CHIP"]
    project_name = config["CURRENT_PROJECT"]
    sdk_dir, solution_root, project_dir = validate_paths(root, config)

    current_platform = host_platform()
    build_method = resolve_build_method(args.method, current_platform, config)

    print("=========================================")
    print(f"  ARMINO 工程编译 ({chip})")
    print("=========================================")
    print(f"  主机平台: {current_platform}")
    print(f"  方案目录: {config['SOLUTION_DIR']}")
    print(f"  工程名称: {project_name}")
    print(f"  编译方式: {build_method}")
    print(f"  编译动作: {args.action}")
    print("=========================================")
    print()

    if args.action == "clean":
        do_clean(project_dir)
        return 0

    if args.action == "build" and should_clean(args, project_dir, chip):
        do_clean(project_dir)
        print()

    if args.action == "menuconfig":
        print_menuconfig_hint(build_method, project_dir, sdk_dir, chip)
        return 0

    extra_args: list[str] = []
    if build_method == "docker":
        prepare_docker_build_dir(project_dir, chip, project_name)
        exit_code = run_docker_build(sdk_dir, solution_root, project_name, chip, current_platform, extra_args)
    elif build_method == "armino-bash":
        exit_code = run_armino_bash_build(
            project_dir, sdk_dir, chip, armino_bash_root(config, required=True), extra_args
        )
    else:
        exit_code = run_make_build(project_dir, sdk_dir, chip, extra_args)

    if exit_code == 0:
        if args.action == "build":
            report_success(project_dir, chip, project_name)
        return 0

    print()
    print("=========================================")
    print(f"  编译失败 (exit code: {exit_code})")
    print("=========================================")
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BuildError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
