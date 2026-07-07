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

"""Cross-platform ARMINO SDK downloader."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


ENV_FILE_NAME = "armino_ai_coding.env"
DEFAULT_DIR_NAME = "bk_avdk_smp_sdk"
PROBE_TIMEOUT = int(os.environ.get("PROBE_TIMEOUT", "8"))

SOURCES = {
    "gitee": {
        "label": "Gitee",
        "https": "https://gitee.com/bekencorp/bk_avdk_smp",
        "ssh": "git@gitee.com:bekencorp/bk_avdk_smp.git",
    },
    "github": {
        "label": "GitHub",
        "https": "https://github.com/bekencorp/bk_avdk_smp",
        "ssh": "git@github.com:bekencorp/bk_avdk_smp.git",
    },
    "gitlab": {
        "label": "GitLab",
        "https": "https://gitlab.bekencorp.com/armino/bk_avdk_smp",
        "ssh": "git@gitlab.bekencorp.com:armino/bk_avdk_smp.git",
    },
}
SOURCE_ORDER = ("gitee", "github", "gitlab")
TAG_PREFIXES = {
    "bk7258": "release/v3.1.1.",
    "bk7259": "release/v4.0.1.",
}


class DownloadError(Exception):
    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download bk_avdk_smp SDK.")
    parser.add_argument("--action", choices=("probe", "list-tags", "clone"), required=True)
    parser.add_argument("--source", choices=tuple(SOURCES), default="")
    parser.add_argument("--chip", choices=tuple(TAG_PREFIXES), default="")
    parser.add_argument("--tag", default="")
    parser.add_argument("--dir", dest="target_dir", default="")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workspace", default="", help="工作空间根目录")
    return parser.parse_args()


def find_workspace_dir(explicit: str = "") -> Path:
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


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def write_env_field(env_file: Path, key: str, value: str) -> None:
    if not env_file.is_file():
        env_file.write_text(
            "# ARMINO 工程配置文件\n"
            "# 由 download-armino-sdk skill 创建\n"
            f"{key}={value}\n",
            encoding="utf-8",
        )
        return

    lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    replaced = False
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for index, line in enumerate(lines):
        if pattern.match(line):
            lines[index] = f"{key}={value}"
            replaced = True
            break
    if not replaced:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(f"{key}={value}")
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def workspace_relative_path(workspace: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "true"
    env["SSH_ASKPASS"] = "true"
    return env


def run_git(args: list[str], *, timeout: int | None = None, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        timeout=timeout,
        env=git_env(),
    )


def url_protocol(url: str) -> str:
    if url.startswith(("git@", "ssh://")):
        return "ssh"
    if url.startswith(("http://", "https://")):
        return "https"
    return "unknown"


def probe_url(url: str) -> bool:
    try:
        result = run_git(["ls-remote", "--exit-code", url, "HEAD"], timeout=PROBE_TIMEOUT, capture=True)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0


def try_remote(source_name: str) -> str:
    source = SOURCES[source_name]
    for protocol in ("https", "ssh"):
        url = source[protocol]
        if probe_url(url):
            return url
    return ""


def resolve_chip(args: argparse.Namespace, env_file: Path) -> str:
    chip = args.chip
    if not chip:
        chip = read_env(env_file).get("CHIP", "").strip().lower()
    if not chip and args.action != "probe":
        raise DownloadError(
            "ERROR: 未指定目标芯片 (CHIP)。芯片无默认值, 请用 --chip <bk7258|bk7259> 指定。\n"
            "       (Agent 应先用 AskQuestion 让用户在 bk7258 / bk7259 之间明确二选一)"
        )
    if chip and chip not in TAG_PREFIXES:
        raise DownloadError(f"ERROR: 未知芯片: {chip} (支持: bk7258 / bk7259)")
    return chip


def version_key(tag: str) -> list[object]:
    parts: list[object] = []
    for part in re.split(r"(\d+)", tag):
        if not part:
            continue
        parts.append(int(part) if part.isdigit() else part)
    return parts


def action_probe() -> None:
    any_available = False
    for source_name in SOURCE_ORDER:
        url = try_remote(source_name)
        if url:
            print(f"SOURCE_AVAILABLE:{source_name}:{url_protocol(url)}")
            any_available = True
        else:
            print(f"SOURCE_UNAVAILABLE:{source_name}")
    if not any_available:
        raise DownloadError("ERROR: 三个源全部不可达，请检查网络/VPN/git 凭证 (HTTPS 与 SSH 均已尝试)", 2)


def action_list_tags(source_name: str, tag_prefix: str) -> None:
    if not source_name:
        raise DownloadError("ERROR: --action list-tags 必须指定 --source")
    url = try_remote(source_name)
    if not url:
        raise DownloadError(f"ERROR: 源 {source_name} 不可达 (HTTPS 与 SSH 均已尝试)", 3)

    print(f"[INFO] 通过 {url_protocol(url)} 访问 {source_name}: {url}", file=sys.stderr)
    result = run_git(
        ["ls-remote", "--tags", "--refs", url, f"refs/tags/{tag_prefix}*"],
        capture=True,
    )
    if result.returncode != 0:
        raise DownloadError(f"ERROR: 从 {source_name} ({url}) 拉取 TAG 列表失败", 3)

    tags = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].startswith("refs/tags/"):
            tags.append(parts[1][len("refs/tags/"):])
    tags = sorted(set(tags), key=version_key, reverse=True)
    if not tags:
        raise DownloadError(f"ERROR: 从 {source_name} ({url}) 拉取 TAG 列表失败或没有 {tag_prefix}* TAG", 3)
    for tag in tags:
        print(f"TAG:{tag}")


def resolve_target_dir(workspace: Path, target_dir: str) -> Path:
    if not target_dir:
        return workspace / DEFAULT_DIR_NAME
    path = Path(target_dir).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (workspace / path).resolve()


def ensure_config_launcher(workspace: Path) -> None:
    config_panel = Path(__file__).resolve().parents[1] / ".." / "open-armino-config" / "open_config.py"
    config_panel = config_panel.resolve()
    if not config_panel.is_file():
        return
    try:
        subprocess.run(
            [
                sys.executable,
                str(config_panel),
                "--ensure-root-launcher-only",
                "--workspace",
                str(workspace),
            ],
            check=False,
        )
    except OSError:
        pass


def config_launcher_name() -> str:
    return "armino_ai_coding_config.cmd" if os.name == "nt" else "./armino_ai_coding_config.sh"


def action_clone(args: argparse.Namespace, workspace: Path, env_file: Path, chip: str, tag_prefix: str) -> None:
    if not args.source or not args.tag:
        raise DownloadError("ERROR: --action clone 必须指定 --source 和 --tag")
    if not args.tag.startswith(tag_prefix):
        raise DownloadError(f"ERROR: TAG '{args.tag}' 不属于 {chip} (必须以 {tag_prefix} 开头)")

    url = try_remote(args.source)
    if not url:
        raise DownloadError(f"ERROR: 源 {args.source} 不可达 (HTTPS 与 SSH 均已尝试)", 3)
    protocol = url_protocol(url)
    target = resolve_target_dir(workspace, args.target_dir)

    if target.exists():
        if args.force:
            print(f"[INFO] --force 指定，删除已存在的 {target}")
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        elif target.is_dir() and not any(target.iterdir()):
            print(f"[INFO] 目标目录 {target} 为空，将复用")
        else:
            raise DownloadError(f"ERROR: 目标 {target} 已存在且非空。使用 --force 强制覆盖。", 4)

    label = SOURCES[args.source]["label"]
    print(f"[INFO] 准备从 {label} ({protocol}) 下载 TAG={args.tag} 到 {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    result = run_git(["clone", "--branch", args.tag, "--depth", "1", "--single-branch", url, str(target)])
    if result.returncode != 0:
        raise DownloadError("ERROR: git clone 失败", 5)

    sdk_dir_value = workspace_relative_path(workspace, target)
    write_env_field(env_file, "CHIP", chip)
    write_env_field(env_file, "SDK_DIR", sdk_dir_value)
    write_env_field(env_file, "SDK_TAG", args.tag)
    ensure_config_launcher(workspace)

    print(
        f"""
======================================================
  {chip} SDK 下载完成
  芯片: {chip}
  来源: {label} ({protocol})
  URL : {url}
  TAG : {args.tag}
  路径: {target}
======================================================

[INFO] 已写入配置文件: {env_file}
       CHIP={chip}
       SDK_DIR={sdk_dir_value}
       SDK_TAG={args.tag}
[INFO] 如需查看/修改配置, 可在工作空间根目录运行 {config_launcher_name()} 打开可视化面板。
"""
    )


def main() -> int:
    args = parse_args()
    workspace = find_workspace_dir(args.workspace)
    env_file = workspace / ENV_FILE_NAME
    try:
        chip = resolve_chip(args, env_file)
        tag_prefix = TAG_PREFIXES.get(chip, "")
        if args.action == "probe":
            action_probe()
        elif args.action == "list-tags":
            action_list_tags(args.source, tag_prefix)
        elif args.action == "clone":
            action_clone(args, workspace, env_file, chip, tag_prefix)
        return 0
    except DownloadError as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
