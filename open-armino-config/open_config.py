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

"""armino 配置面板的唯一跨平台入口（纯 Python 标准库）。

取代原先按平台重复的 open_config.sh / open_config.ps1 / open_config.cmd 与
ensure_root_launcher.sh / ensure_root_launcher.ps1：
  - 定位工作空间根与 armino_ai_coding.env；
  - 在进程内直接跑 serve_config.run_panel（无需再拉起外部 python，也不用 grep stdout 抓 URL）；
  - 用 webbrowser 打开浏览器（自动适配 xdg-open/open/Windows）；
  - 首次运行时按当前操作系统在工作空间根**只生成一份**便捷入口
    （Windows: armino_ai_coding_config.cmd / 其它: armino_ai_coding_config.sh）。

用法:
  open_config.py [--focus <group>] [--oneshot] [--port <n>] [--no-browser]
                 [--workspace <dir>] [--ensure-root-launcher-only]
  --focus <group>              打开时定位到分组: chip / sdk / bkfil / flash / log
  --oneshot                    保存或取消后自动退出（保存退出码 0，取消退出码 2）
  --port <n>                   指定端口（默认随机）
  --no-browser                 不自动打开浏览器，仅打印 URL
  --workspace <dir>            显式指定工作空间根（默认: 环境变量 WORKSPACE_DIR > 向上探测 > cwd）
  --ensure-root-launcher-only  仅在工作空间根幂等生成便捷入口后退出（供其它 skill 复用）
"""

import argparse
import os
import sys
import webbrowser

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import serve_config  # noqa: E402  同目录核心服务模块

ENV_FILENAME = "armino_ai_coding.env"

def _resolve_launcher_target(workspace_dir):
    """确定便捷入口要指向的 open_config.py 路径表达式。

    生成时本模块自身的路径是已知的，直接烘焙进入口，不做运行时目录扫描：
      - open_config.py 在 workspace 内 → 用 ROOT 相对路径（随仓库提交/clone/迁移仍有效）；
      - 在 workspace 外（如 ~/.cursor/skills 全局安装）→ 用绝对路径。
    返回 (is_relative, rel_or_abs_path)。
    """
    this_py = os.path.abspath(__file__)
    workspace_dir = os.path.abspath(workspace_dir)
    try:
        rel = os.path.relpath(this_py, workspace_dir)
    except ValueError:  # Windows 跨盘符
        return False, this_py
    if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        return False, this_py  # 在 workspace 之外
    return True, rel


def _build_root_launcher_sh(workspace_dir):
    is_rel, path = _resolve_launcher_target(workspace_dir)
    if is_rel:
        target_line = 'TARGET="${ROOT}/' + path.replace(os.sep, "/") + '"'
    else:
        target_line = 'TARGET="' + path + '"'
    return (
        "#!/usr/bin/env bash\n"
        "# ARMINO AI 编码配置面板便捷入口（由 skill 首次打开配置时自动生成，可安全删除/提交）。\n"
        "# 编辑 armino_ai_coding.env，无需进入 skills 深层目录：\n"
        "#   ./armino_ai_coding_config.sh [--focus chip|sdk|bkfil|flash|log] [--oneshot] [--port N] [--no-browser]\n"
        "set -euo pipefail\n"
        'ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        + target_line + "\n"
        'if [ ! -f "${TARGET}" ]; then\n'
        '    echo "ERROR: 未找到 open-armino-config/open_config.py: ${TARGET}" >&2\n'
        "    exit 1\n"
        "fi\n"
        'PY="python3"\n'
        'command -v "${PY}" >/dev/null 2>&1 || PY="python"\n'
        'export WORKSPACE_DIR="${ROOT}"\n'
        'exec "${PY}" "${TARGET}" "$@"\n'
    )


def _build_root_launcher_cmd(workspace_dir):
    is_rel, path = _resolve_launcher_target(workspace_dir)
    # cmd 里 %ROOT%(%~dp0) 以反斜杠结尾，相对路径直接拼接即可
    target_value = ("%ROOT%" + path.replace("/", "\\")) if is_rel else path
    return (
        "@echo off\r\n"
        "rem ARMINO AI coding config panel shortcut (auto-generated on first open; safe to delete/commit).\r\n"
        "rem Double-click, or run: armino_ai_coding_config.cmd [--focus bkfil] [--oneshot] [--port N] [--no-browser]\r\n"
        "setlocal\r\n"
        'set "ROOT=%~dp0"\r\n'
        'set "WORKSPACE_DIR=%ROOT%"\r\n'
        'set "TARGET=' + target_value + '"\r\n'
        'if not exist "%TARGET%" (\r\n'
        "  echo ERROR: open-armino-config open_config.py not found: %TARGET%\r\n"
        "  echo.\r\n"
        "  pause\r\n"
        "  exit /b 1\r\n"
        ")\r\n"
        'set "PY=python"\r\n'
        'where py >nul 2>nul && set "PY=py -3"\r\n'
        '%PY% "%TARGET%" %*\r\n'
        'set "RC=%ERRORLEVEL%"\r\n'
        'if "%~1"=="" ( echo. & pause )\r\n'
        "exit /b %RC%\r\n"
    )


def find_workspace_dir(explicit=None):
    """解析工作空间根：显式参数 > WORKSPACE_DIR 环境变量 > 向上探测 env > cwd。

    与 build/flash/view-log/create 等同级脚本保持一致，不耦合任何 IDE，
    也不依赖本脚本安装位置（skills 可能装在工程内或用户目录）。
    """
    if explicit:
        return os.path.abspath(explicit)
    env_ws = os.environ.get("WORKSPACE_DIR", "").strip()
    if env_ws:
        return os.path.abspath(env_ws)
    probe = os.getcwd()
    while True:
        if os.path.isfile(os.path.join(probe, ENV_FILENAME)):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return os.getcwd()


def ensure_root_launcher(workspace_dir):
    """按当前 OS 在工作空间根生成便捷入口，内容不一致时重写。

    入口直接烘焙 open_config.py 的路径（workspace 内用相对路径，否则绝对路径）。
    内容是确定性的：路径没变则每次生成结果相同，读到相同内容就不写（不产生
    无谓写盘/git 变更）；缺失或路径变化则重写，从而在 open-armino-config 位置变动时自愈。
    """
    if os.name == "nt":
        path = os.path.join(workspace_dir, "armino_ai_coding_config.cmd")
        body = _build_root_launcher_cmd(workspace_dir)
        newline = ""  # 模板已含 CRLF
    else:
        path = os.path.join(workspace_dir, "armino_ai_coding_config.sh")
        body = _build_root_launcher_sh(workspace_dir)
        newline = "\n"

    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            if f.read() == body:
                return  # 内容一致，无需改动
    except OSError:
        pass  # 文件缺失或不可读，继续写入

    try:
        with open(path, "w", encoding="utf-8", newline=newline) as f:
            f.write(body)
        if os.name != "nt":
            os.chmod(path, 0o755)
        print("[INFO] 已在工作空间根目录生成便捷入口: {}".format(path))
        print("[INFO] 以后可直接运行该入口打开配置面板（无需进入 skills 目录）。")
    except OSError as exc:  # 生成失败不阻断主流程
        print("[WARN] 生成便捷入口失败: {}".format(exc), file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        description="armino 配置面板跨平台入口（定位工作空间、起服务、开浏览器、生成根入口）"
    )
    parser.add_argument("--focus", default="", help="打开时定位到分组: chip/sdk/bkfil/flash/log")
    parser.add_argument("--oneshot", action="store_true", help="保存/取消后自动退出")
    parser.add_argument("--port", type=int, default=0, help="指定端口（默认随机）")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器，仅打印 URL")
    parser.add_argument("--workspace", default="", help="显式指定工作空间根")
    parser.add_argument(
        "--ensure-root-launcher-only",
        action="store_true",
        help="仅生成工作空间根便捷入口后退出（供其它 skill 复用）",
    )
    args = parser.parse_args()

    workspace_dir = find_workspace_dir(args.workspace or None)
    ensure_root_launcher(workspace_dir)

    if args.ensure_root_launcher_only:
        return 0

    env_file = os.path.join(workspace_dir, ENV_FILENAME)

    def on_ready(url):
        if not args.no_browser:
            webbrowser.open(url)

    return serve_config.run_panel(
        env_file,
        port=args.port,
        focus=args.focus,
        oneshot=args.oneshot,
        on_ready=on_ready,
    )


if __name__ == "__main__":
    sys.exit(main())
