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

"""armino_ai_coding.env 可视化配置面板的本地服务（Python 标准库，无第三方依赖）。

- 仅监听 127.0.0.1，随机端口（或 --port）。
- GET  /              返回配置页面
- GET  /schema.json   返回字段 schema
- GET  /api/config    返回当前 env 值 + schema
- POST /api/config    增量写回 env（复刻各脚本的 write_env_field 约定）
- POST /api/test-bkfil  用当前表单值探测 BKFIL /v1/capabilities（无需先保存）
- POST /api/cancel    取消并退出（--oneshot 下退出码为 2）

--oneshot：保存成功后服务自动退出（退出码 0），供调用方 skill 阻塞等待后继续。
"""

import argparse
import json
import os
import platform
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(SCRIPT_DIR, "schema.json")
WEB_DIR = os.path.join(SCRIPT_DIR, "web")

# 端口发现（契约 A/B）由 armino_skills 仓库内的共享模块统一实现，三个 skill 复用同一份逻辑。
_SHARED_SCRIPTS = os.path.join(os.path.dirname(SCRIPT_DIR), "shared", "scripts")
if _SHARED_SCRIPTS not in sys.path:
    sys.path.insert(0, _SHARED_SCRIPTS)
from bkfil_discovery import (  # noqa: E402
    PORT_SCAN_COUNT,
    PORT_SCAN_START,
    discover_bkfil_port,
)

# SDK 默认下载目录名，需与 download-armino-sdk/scripts/download_sdk.py 的
# DEFAULT_DIR_NAME 保持一致，使配置面板与下载 skill 使用同一套默认目录。
DEFAULT_SDK_DIR_NAME = "bk_avdk_smp_sdk"
DEFAULT_BKFIL_HOST = "127.0.0.1"
BKFIL_MIN_VERSION = "4.1.3"
BKFIL_DOWNLOAD_URL = "https://dl.bekencorp.com/tools/bkfil/v4"
# 连接可达后读取 /v1/capabilities 的超时（比端口发现的探测超时更宽松）。
BKFIL_TEST_TIMEOUT = 5


def host_platform():
    system = platform.system().lower()
    if system == "linux":
        return "linux"
    if system == "darwin":
        return "macos"
    if system == "windows":
        return "windows"
    return system or "unknown"


def load_schema():
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def inject_dynamic_defaults(schema, env_file):
    """为依赖 workspace 的字段注入动态默认值。

    SDK_DIR 支持相对工作空间路径。这里默认使用 SDK 目录名，
    与下载 skill 的默认下载目录一致，方便工作空间整体复制。
    """
    for group in schema.get("groups", []):
        for field in group.get("fields", []):
            if field.get("key") == "SDK_DIR" and not field.get("default"):
                field["default"] = DEFAULT_SDK_DIR_NAME
    return schema


def schema_fields(schema):
    """按分组顺序返回 [(key, field_dict), ...]。"""
    out = []
    for group in schema.get("groups", []):
        for field in group.get("fields", []):
            out.append((field["key"], field))
    return out


def read_env(env_file):
    """读取 env 文件为 {KEY: value}，去掉首尾引号，与脚本 read_env_field 一致。"""
    values = {}
    if not os.path.isfile(env_file):
        return values
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            if not key or not key.replace("_", "").isalnum():
                continue
            val = val.strip().strip('"').strip("'")
            values[key] = val
    return values


def _atomic_write(env_file, text):
    """原子写入：先写同目录临时文件再 os.replace，避免截断竞态。"""
    dir_name = os.path.dirname(os.path.abspath(env_file)) or "."
    fd, tmp = tempfile.mkstemp(dir=dir_name, prefix=".armino_env_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, env_file)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_env_field(env_file, key, value, comment):
    """复刻脚本 write_env_field：增量替换/追加，保留注释，绝不整文件覆盖。"""
    comment_line = ("# " + comment) if comment else ""

    if not os.path.isfile(env_file):
        lines = []
        if comment_line:
            lines.append(comment_line)
        lines.append("{}={}".format(key, value))
        _atomic_write(env_file, "\n".join(lines) + "\n")
        return

    with open(env_file, "r", encoding="utf-8") as f:
        content = f.read()
    lines = content.split("\n")
    if content.endswith("\n") and lines and lines[-1] == "":
        lines = lines[:-1]

    prefix = key + "="
    found = False
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            lines[i] = "{}={}".format(key, value)
            found = True
            break

    if not found:
        lines.append("")
        if comment_line:
            lines.append(comment_line)
        lines.append("{}={}".format(key, value))

    _atomic_write(env_file, "\n".join(lines) + "\n")


def resolve_bkfil_host(mode, remote_host):
    """根据 BKFIL 连接字段解析主机地址；端口按契约 A 在端口段内发现。

    与 flash/log adapter 约定一致：只确定主机，端口浮动。
    """
    mode = (mode or "").strip().lower()
    remote_host = (remote_host or "").strip()
    if not mode:
        return None, None, "MISSING_MODE"
    if mode == "remote":
        if not remote_host:
            return None, None, "MISSING_REMOTE_HOST"
        return mode, remote_host, None
    if mode == "local":
        return mode, DEFAULT_BKFIL_HOST, None
    return None, None, "INVALID_MODE"


def _capability_available(capabilities, name):
    capability = (capabilities or {}).get(name)
    return isinstance(capability, dict) and bool(capability.get("available"))


def test_bkfil_connection(values):
    """探测 BKFIL /v1/capabilities，使用表单值而非已保存 env。"""
    if not isinstance(values, dict):
        values = {}
    mode, host, err_code = resolve_bkfil_host(
        values.get("BKFIL_MODE", ""),
        values.get("BKFIL_REMOTE_HOST", ""),
    )
    if err_code:
        return {"ok": False, "code": err_code, "mode": mode or ""}

    port = str(values.get("BKFIL_PORT", "") or "").strip()
    # 契约 A：在端口段内发现 BKFIL 实际端口（同时完成契约 B 身份校验）。
    discovered = discover_bkfil_port("http", host)
    if discovered is None:
        last = PORT_SCAN_START + PORT_SCAN_COUNT - 1
        return {
            "ok": False,
            "code": "UNREACHABLE",
            "mode": mode,
            "api_url": "http://{}:{}".format(host, PORT_SCAN_START),
            "detail": "端口段 {}-{} 内未发现 BKFIL".format(PORT_SCAN_START, last),
        }
    api_url = "http://{}:{}".format(host, discovered)
    request = urllib.request.Request(
        api_url.rstrip("/") + "/v1/capabilities",
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=BKFIL_TEST_TIMEOUT) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "code": "HTTP_ERROR",
            "mode": mode,
            "api_url": api_url,
            "detail": "HTTP {} {}".format(exc.code, exc.reason),
        }
    except (OSError, TimeoutError, urllib.error.URLError) as exc:
        return {
            "ok": False,
            "code": "UNREACHABLE",
            "mode": mode,
            "api_url": api_url,
            "detail": str(exc),
        }

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {
            "ok": False,
            "code": "INVALID_RESPONSE",
            "mode": mode,
            "api_url": api_url,
        }

    if not isinstance(payload, dict) or not payload.get("ok"):
        message = ""
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                message = str(err.get("message") or "")
            message = message or str(payload.get("message") or "")
        return {
            "ok": False,
            "code": "INVALID_RESPONSE",
            "mode": mode,
            "api_url": api_url,
            "detail": message,
        }

    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}
    state = str(data.get("state") or "")
    capabilities = data.get("capabilities") or {}
    # Flashing is implemented through BKFIL's public raw_task API, not a
    # standalone "flash" capability.
    checks = {
        "flash": all(
            _capability_available(capabilities, name)
            for name in ("raw_task", "task_events", "file_upload", "file_download")
        ),
        "serial_log": all(
            _capability_available(capabilities, name)
            for name in ("serial_log", "task_events")
        ),
    }

    if state != "available":
        return {
            "ok": False,
            "code": "UNAVAILABLE",
            "mode": mode,
            "api_url": api_url,
            "state": state,
            "detail": str(data.get("unavailable_reason") or state),
            "checks": checks,
            "port_configured": bool(port),
        }

    missing = [name for name, ok in checks.items() if not ok]
    if missing:
        return {
            "ok": False,
            "code": "CAPABILITY_MISSING",
            "mode": mode,
            "api_url": api_url,
            "state": state,
            "checks": checks,
            "missing": missing,
            "port_configured": bool(port),
            "min_version": BKFIL_MIN_VERSION,
        }

    return {
        "ok": True,
        "mode": mode,
        "api_url": api_url,
        "state": state,
        "checks": checks,
        "port": port,
        "port_configured": bool(port),
        "min_version": BKFIL_MIN_VERSION,
        "download_url": BKFIL_DOWNLOAD_URL,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "arminoConfigPanel/1.0"

    def log_message(self, *args):  # 静默访问日志
        pass

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        cfg = self.server.panel_config
        if self.path in ("/", "/index.html"):
            self._send_file(os.path.join(WEB_DIR, "index.html"), "text/html; charset=utf-8")
        elif self.path.startswith("/schema.json"):
            self._send_json(cfg["schema"])
        elif self.path.startswith("/api/config"):
            self._send_json({
                "env_file": cfg["env_file"],
                "schema": cfg["schema"],
                "values": read_env(cfg["env_file"]),
                "focus": cfg.get("focus", ""),
                "platform": cfg.get("platform", "unknown"),
            })
        else:
            self.send_error(404)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def do_POST(self):
        cfg = self.server.panel_config
        if self.path.startswith("/api/cancel"):
            self._send_json({"ok": True, "cancelled": True})
            cfg["result"] = "cancel"
            if cfg["oneshot"]:
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if self.path.startswith("/api/test-bkfil"):
            payload = self._read_body()
            submitted = payload.get("values", {}) if isinstance(payload, dict) else {}
            self._send_json(test_bkfil_connection(submitted))
            return

        if not self.path.startswith("/api/config"):
            self.send_error(404)
            return

        payload = self._read_body()
        submitted = payload.get("values", {}) if isinstance(payload, dict) else {}
        existing = read_env(cfg["env_file"])

        saved = []
        for key, field in schema_fields(cfg["schema"]):
            if field.get("readonly"):
                continue
            if key not in submitted:
                continue
            value = submitted[key]
            if value is None:
                value = ""
            value = str(value).strip()
            # 留空表示不修改：仅当已存在同名字段且新值也为空时跳过
            if value == "" and existing.get(key, "") == "":
                continue
            if value == existing.get(key):
                continue
            write_env_field(cfg["env_file"], key, value, field.get("help", ""))
            saved.append(key)

        self._send_json({"ok": True, "saved": saved, "env_file": cfg["env_file"]})
        cfg["result"] = "save"
        if cfg["oneshot"]:
            threading.Thread(target=self.server.shutdown, daemon=True).start()


def run_panel(env_file, host="127.0.0.1", port=0, focus="", oneshot=False, on_ready=None):
    """启动配置面板服务并阻塞到退出。

    绑定 socket 后先打印 URL 并回调 on_ready(url)（供上层入口开浏览器），
    再进入 serve_forever。返回进程退出码：保存 0 / 取消 2 / 其它 0。
    这是核心服务的唯一入口，供本模块 main() 与 open_config.py 共用，
    避免"启动器"逻辑再按平台重复实现。
    """
    schema = load_schema()
    inject_dynamic_defaults(schema, env_file)
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.panel_config = {
        "env_file": os.path.abspath(env_file),
        "schema": schema,
        "focus": focus,
        "oneshot": oneshot,
        "result": None,
        "platform": host_platform(),
    }

    _, bound_port = httpd.server_address
    url = "http://{}:{}".format(host, bound_port)
    print("CONFIG_PANEL_URL:{}".format(url), flush=True)
    print("[INFO] 配置面板已启动，请在浏览器打开: {}".format(url), flush=True)
    print("[INFO] 目标配置文件: {}".format(httpd.panel_config["env_file"]), flush=True)

    if on_ready is not None:
        # socket 已 listen，请求会排队等待 serve_forever，先开浏览器不会丢连接
        try:
            on_ready(url)
        except Exception:  # 开浏览器失败不影响服务本身
            pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()

    result = httpd.panel_config.get("result")
    if result == "save":
        print("CONFIG_PANEL_RESULT:saved", flush=True)
        return 0
    if result == "cancel":
        print("CONFIG_PANEL_RESULT:cancelled", flush=True)
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description="armino_ai_coding.env 可视化配置面板服务")
    parser.add_argument("--env-file", required=True, help="目标 armino_ai_coding.env 绝对路径")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0 表示随机端口")
    parser.add_argument("--focus", default="", help="打开时定位到的分组 id")
    parser.add_argument("--oneshot", action="store_true", help="保存/取消后自动退出")
    args = parser.parse_args()
    return run_panel(
        args.env_file,
        host=args.host,
        port=args.port,
        focus=args.focus,
        oneshot=args.oneshot,
    )


if __name__ == "__main__":
    sys.exit(main())
