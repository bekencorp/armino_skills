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

"""ARMINO flash client for the BKFIL public task API."""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 端口发现（契约 A/B）由 armino_skills 仓库内的共享模块统一实现，三个 skill 复用同一份逻辑。
_SHARED_SCRIPTS = Path(__file__).resolve().parents[2] / "shared" / "scripts"
if str(_SHARED_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SHARED_SCRIPTS))
from bkfil_discovery import (  # noqa: E402
    BKFIL_SERVICE_ID,
    PORT_SCAN_COUNT,
    PORT_SCAN_START,
    discover_bkfil_port,
)


DEFAULT_API_URL = "http://127.0.0.1:17631"
BKFIL_PORT = 17631
BKFIL_MIN_VERSION = "4.1.3"
BKFIL_DOWNLOAD_URL = "https://dl.bekencorp.com/tools/bkfil/v4"
DEFAULT_CHIP = "bk7258"
DEFAULT_BAUDRATE = 1500000
DEFAULT_RESET_BAUDRATE = 115200
DEFAULT_START_ADDR = "0x00000000"
DEFAULT_ERASE = "auto"
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2

# 新增字段写回 env 时附带的注释，与配置面板 schema.json 的 help 文案保持一致，
# 保证无论由面板还是本脚本写入，env 排版都统一（空行 + 注释 + KEY=value）。
FIELD_COMMENTS = {
    "CHIP": "必选。决定编译/烧录的目标芯片，以及固件产物目录 build/<chip>/。",
    "BKFIL_MODE": "local：板子接在本机，BKFIL 也运行在本机。remote：板子接在另一台电脑，BKFIL 运行在那台电脑上（需填远程主机地址）。烧录与看日志共用此设置。",
    "BKFIL_REMOTE_HOST": "运行 BKFIL 且板子所接的那台电脑的 IP 或主机名。请确认 BKFIL 已启动，且防火墙放行端口段 17631-17640（BKFIL 在该段内取第一个可用端口）。",
    "BKFIL_PORT": "板子所接串口在 BKFIL 所在电脑上的名称。Windows 如 COM8，Linux 如 /dev/ttyUSB0。看日志默认复用此串口。",
    "FLASH_BAUDRATE": "烧录固件时的下载波特率，默认 1500000。一般保持默认即可；烧录失败时可尝试调低。",
    "FLASH_RESET_BAUDRATE": "烧录复位波特率，默认 115200。一般无需修改。",
    "FLASH_START_ADDR": "烧录文件起始地址，默认 0x00000000。",
    "FLASH_ERASE": "擦除策略：none / auto / bin / all，默认 auto。",
    "FLASH_REBOOT": "烧录后是否重启设备，true / false，默认 true。",
}


def find_workspace_dir(explicit: str = "") -> Path:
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


class FlashError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        exit_code: int = EXIT_ERROR,
        details: Optional[Dict[str, Any]] = None,
        hint: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}
        self.hint = hint


@dataclass
class Config:
    workspace: Path
    env_file: Path
    bkfil_mode: str
    remote_host: str
    api_url: str
    chip: str
    solution_dir: str
    current_project: str
    port: str
    baudrate: int
    reset_baudrate: int
    start_addr: str
    erase: str
    reboot: bool

    @classmethod
    def load(cls, workspace: Path, chip_override: str = "") -> "Config":
        env_file = workspace / "armino_ai_coding.env"
        if not env_file.is_file():
            raise FlashError(
                "ENV_MISSING",
                "配置文件不存在: {}".format(env_file),
                exit_code=EXIT_CONFIG,
                details={"env_file": str(env_file)},
            )
        env = read_env(env_file)
        solution_dir = env.get("SOLUTION_DIR", "")
        current_project = env.get("CURRENT_PROJECT", "")
        if not solution_dir or not current_project:
            raise FlashError(
                "ENV_INVALID",
                "armino_ai_coding.env 缺少 SOLUTION_DIR 或 CURRENT_PROJECT",
                exit_code=EXIT_CONFIG,
            )
        bkfil_mode, remote_host, api_url = resolve_bkfil_api_url(env)
        return cls(
            workspace=workspace,
            env_file=env_file,
            bkfil_mode=bkfil_mode,
            remote_host=remote_host,
            api_url=api_url,
            chip=(chip_override or env.get("CHIP") or DEFAULT_CHIP).strip().lower(),
            solution_dir=solution_dir,
            current_project=current_project,
            port=env.get("BKFIL_PORT", ""),
            baudrate=parse_int(env.get("FLASH_BAUDRATE"), DEFAULT_BAUDRATE),
            reset_baudrate=parse_int(env.get("FLASH_RESET_BAUDRATE"), DEFAULT_RESET_BAUDRATE),
            start_addr=env.get("FLASH_START_ADDR", DEFAULT_START_ADDR) or DEFAULT_START_ADDR,
            erase=env.get("FLASH_ERASE", DEFAULT_ERASE) or DEFAULT_ERASE,
            reboot=parse_bool(env.get("FLASH_REBOOT"), True),
        )

    def write_field(self, key: str, value: str) -> None:
        lines = self.env_file.read_text(encoding="utf-8-sig").splitlines()
        replaced = False
        for index, line in enumerate(lines):
            if line.startswith(key + "="):
                lines[index] = "{}={}".format(key, value)
                replaced = True
                break
        if not replaced:
            # 新增字段：追加空行分隔 + 注释 + KEY=value，与配置面板写入风格一致。
            if lines and lines[-1].strip() != "":
                lines.append("")
            comment = FIELD_COMMENTS.get(key)
            if comment:
                lines.append("# {}".format(comment))
            lines.append("{}={}".format(key, value))
        self.env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


@dataclass
class FlashTask:
    port: str
    chip: str
    baudrate: int
    reset_baudrate: int
    firmware: str
    start_addr: str
    erase: str
    reboot: bool


@dataclass
class RawTask:
    port: str
    args: List[str]


class BkfilApi:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        parsed = urllib.parse.urlparse(self.base_url)
        self._scheme = parsed.scheme or "http"
        self._host = parsed.hostname or "127.0.0.1"
        self._discovered = False

    def _ensure_discovered(self) -> None:
        """首次请求前，按契约 A 在端口段内发现实际端口并改写 base_url。"""
        if self._discovered:
            return
        self._discovered = True
        port = discover_bkfil_port(self._scheme, self._host)
        if port is not None:
            self.base_url = "{}://{}:{}".format(self._scheme, self._host, port)

    def capabilities(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/capabilities")

    def require_capabilities(self, names: List[str]) -> Dict[str, Any]:
        data = self.capabilities()
        if str(data.get("service") or "") != BKFIL_SERVICE_ID:
            raise FlashError(
                "AI_CAPABILITY_UNAVAILABLE",
                "连接到的服务不是 BKFIL（service={}）；请确认端口段 {}-{} 上运行的是 BKFIL".format(
                    data.get("service"),
                    PORT_SCAN_START,
                    PORT_SCAN_START + PORT_SCAN_COUNT - 1,
                ),
                details={"capabilities": data},
            )
        if str(data.get("state") or "") != "available":
            raise FlashError(
                "AI_CAPABILITY_UNAVAILABLE",
                "BKFIL 能力暂不可用（请确认 BKFIL 已启动、版本 ≥ {}）: {}".format(
                    BKFIL_MIN_VERSION, data.get("unavailable_reason") or data.get("state")
                ),
                details={"capabilities": data, "min_version": BKFIL_MIN_VERSION},
            )
        capabilities = data.get("capabilities") or {}
        missing = []
        for name in names:
            capability = capabilities.get(name)
            if not isinstance(capability, dict) or not capability.get("available"):
                missing.append(name)
        if missing:
            raise FlashError(
                "CAPABILITY_NOT_SUPPORTED",
                "BKFIL 未开放能力: {}（该能力需 BKFIL ≥ {}，请确认版本）".format(
                    ", ".join(missing), BKFIL_MIN_VERSION
                ),
                details={"capabilities": data, "min_version": BKFIL_MIN_VERSION},
            )
        return data

    def upload_file(self, firmware: str) -> str:
        self._ensure_discovered()
        file_path = Path(firmware)
        query = urllib.parse.urlencode({"purpose": "raw_input", "name": file_path.name})
        upload_path = "/v1/files/upload?{}".format(query)
        try:
            body = file_path.read_bytes()
        except OSError as exc:
            raise FlashError(
                "FILE_NOT_FOUND",
                "读取固件文件失败: {}".format(exc),
                exit_code=EXIT_CONFIG,
                details={"firmware": str(file_path)},
            )
        request = urllib.request.Request(
            self.base_url + upload_path,
            data=body,
            headers={"Content-Type": "application/octet-stream"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise error_from_http(exc, upload_path)
        except (OSError, TimeoutError, urllib.error.URLError) as exc:
            raise FlashError(
                "AI_CAPABILITY_UNAVAILABLE",
                "固件上传失败，请确认 BKFIL API 可达: {}".format(exc),
                details={"api_url": self.base_url, "path": upload_path},
            )
        try:
            payload_data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise FlashError("INVALID_RESPONSE", "BKFIL 上传接口返回非 JSON 响应: {}".format(exc))
        if not isinstance(payload_data, dict) or not payload_data.get("ok"):
            raise error_from_payload(payload_data, upload_path)
        data = payload_data.get("data")
        if not isinstance(data, dict) or not data.get("path"):
            raise FlashError("INVALID_RESPONSE", "BKFIL 上传接口未返回 path", details={"response": payload_data})
        return str(data["path"])

    def start_raw_task(self, task: RawTask) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/v1/tasks/start",
            {
                "request_id": request_id("raw_task"),
                "params": {
                    "type": "raw_task",
                    "raw_task": {
                        "port": task.port,
                        "args": task.args,
                    },
                },
            },
        )

    def cancel(self, task_id: str, reason: str = "user_cancelled") -> None:
        self._request(
            "POST",
            "/v1/tasks/{}/cancel".format(urllib.parse.quote(task_id, safe="")),
            {"request_id": request_id("cancel"), "params": {"reason": reason}},
        )

    def task(self, task_id: str) -> Dict[str, Any]:
        data = self._request(
            "GET",
            "/v1/tasks/{}".format(urllib.parse.quote(task_id, safe="")),
        )
        task = data.get("task")
        return task if isinstance(task, dict) else {}

    def _request(
        self, method: str, path: str, payload: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        self._ensure_discovered()
        body = None
        headers: Dict[str, str] = {}
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base_url + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise error_from_http(exc, path)
        except (OSError, TimeoutError, urllib.error.URLError) as exc:
            raise FlashError(
                "AI_CAPABILITY_UNAVAILABLE",
                "无法连接 BKFIL，请确认 BKFIL 是否已启动（启动 BKFIL 后其服务会自动就绪，"
                "无需单独启动；需 BKFIL ≥ {}）: {}".format(BKFIL_MIN_VERSION, exc),
                details={
                    "api_url": self.base_url,
                    "path": path,
                    "min_version": BKFIL_MIN_VERSION,
                    "bkfil_download": BKFIL_DOWNLOAD_URL,
                },
                hint=connection_hint(self.base_url),
            )
        try:
            payload_data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise FlashError("INVALID_RESPONSE", "BKFIL API 返回非 JSON 响应: {}".format(exc))
        if not isinstance(payload_data, dict) or not payload_data.get("ok"):
            raise error_from_payload(payload_data, path)
        data = payload_data.get("data")
        return data if isinstance(data, dict) else {}


class TaskEvents:
    def __init__(self, api_url: str, task_id: str, events_url: str = "") -> None:
        self.api_url = api_url.rstrip("/")
        self.task_id = task_id
        self.events_url = events_url
        self.sock: Optional[socket.socket] = None

    def open(self) -> None:
        last_error: Optional[FlashError] = None
        for url in self._candidate_urls():
            try:
                self._open_url(url)
                return
            except FlashError as exc:
                last_error = exc
        if last_error:
            raise last_error
        raise FlashError("TASK_EVENTS_UNAVAILABLE", "任务事件 WebSocket 地址不可用")

    def _candidate_urls(self) -> List[str]:
        fallback = self._fallback_events_url()
        candidates = [fallback]
        if self.events_url and self.events_url != fallback:
            candidates.append(self.events_url)
        return candidates

    def _fallback_events_url(self) -> str:
        parsed = urllib.parse.urlparse(self.api_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        netloc = parsed.netloc or "127.0.0.1:17631"
        return "{}://{}/v1/tasks/{}/events".format(
            scheme,
            netloc,
            urllib.parse.quote(self.task_id, safe=""),
        )

    def _open_url(self, url: str) -> None:
        parsed = urllib.parse.urlparse(url)
        try:
            secure, host, port, path = self._connection_parts(parsed)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            sock = socket.create_connection((host, port), timeout=5)
            if secure:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        except (OSError, TimeoutError, ValueError) as exc:
            raise FlashError(
                "TASK_EVENTS_UNAVAILABLE",
                "任务事件 WebSocket 连接失败: {}".format(exc),
                details={"url": url},
            )
        sock.settimeout(5)
        request = (
            "GET {} HTTP/1.1\r\n"
            "Host: {}:{}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: {}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ).format(path, host, port, key)
        sock.sendall(request.encode("ascii"))
        response = recv_until(sock, b"\r\n\r\n")
        if b"101 Switching Protocols" not in response:
            sock.close()
            raise FlashError(
                "TASK_EVENTS_UNAVAILABLE",
                "任务事件 WebSocket 握手失败",
                details={"url": url, "response": response.decode("utf-8", errors="replace")},
            )
        sock.settimeout(None)
        self.sock = sock

    def _connection_parts(self, parsed: urllib.parse.ParseResult) -> Tuple[bool, str, int, str]:
        secure = parsed.scheme == "wss"
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if secure else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        return secure, host, port, path

    def read_event(self) -> Optional[Dict[str, Any]]:
        if self.sock is None:
            raise FlashError("TASK_EVENTS_NOT_OPEN", "任务事件 WebSocket 未打开")
        while True:
            try:
                opcode, payload = read_websocket_frame(self.sock)
            except FlashError as exc:
                if exc.code == "TASK_EVENTS_CLOSED":
                    return None
                raise
            if opcode == 0x8:
                return None
            if opcode == 0x9:
                send_websocket_frame(self.sock, 0xA, payload)
                continue
            if opcode != 0x1:
                continue
            try:
                event = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise FlashError("INVALID_EVENT", "任务事件不是 JSON: {}".format(exc))
            return event if isinstance(event, dict) else {}

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    workspace = find_workspace_dir(args.workspace)
    try:
        config = Config.load(workspace, args.chip)
        apply_cli_overrides(config, args)
        api = BkfilApi(config.api_url)
        if args.action == "scan":
            print_scan(config, api)
            remember_args(config, args)
            return EXIT_OK
        if args.action == "download":
            task = build_download_task(config, args, api)
            remember_args(config, args, task)
            return run_raw_task(api, RawTask(task.port, build_download_raw_args(task)))
        if args.action in {"raw", "raw-task"}:
            task = build_raw_task(config, args, api)
            remember_args(config, args)
            return run_raw_task(api, task)
        raise FlashError("CAPABILITY_NOT_SUPPORTED", "不支持的 action: {}".format(args.action))
    except FlashError as exc:
        print_error(exc, workspace)
        return exc.exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start BKFIL flash task")
    parser.add_argument("--action", choices=["scan", "download", "raw", "raw-task"], default="download")
    parser.add_argument("--workspace", default="")
    parser.add_argument("--chip", default="")
    parser.add_argument("--mode", choices=["local", "remote"], default="")
    parser.add_argument("--remote-host", dest="remote_host", default="")
    parser.add_argument("--port", default="")
    parser.add_argument("--baudrate", type=int, default=None)
    parser.add_argument("--reset-baudrate", type=int, default=None)
    parser.add_argument("--bin", dest="firmware", default="")
    parser.add_argument("--start-addr", default="")
    parser.add_argument("--erase", default="")
    parser.add_argument("--reboot", dest="reboot", action="store_true", default=None)
    parser.add_argument("--no-reboot", dest="reboot", action="store_false")
    parser.add_argument("--raw-args-json", default="", help="JSON array passed as raw_task.args")
    parser.add_argument(
        "--raw-args",
        nargs=argparse.REMAINDER,
        help="Raw bk_loader args after this flag, for example: --raw-args read -p COM3",
    )
    return parser


def print_scan(config: Config, api: BkfilApi) -> None:
    # 先做本地配置体检并一次性列全缺口：即使 BKFIL 未启动/不可达，
    # 也要让用户看到"缺串口/缺远程主机"等本地问题，避免"先报连不上、
    # 启动后再报缺配置"的多轮往返。联网能力检查放到最后。
    firmware = find_default_firmware(config)
    print("SCAN_BKFIL_MODE:{}".format(config.bkfil_mode))
    if config.bkfil_mode == "remote":
        if config.remote_host:
            print("SCAN_REMOTE_HOST:{}".format(config.remote_host))
        else:
            print("SCAN_REMOTE_HOST_NONE:remote 模式未配置 BKFIL_REMOTE_HOST")
    print("SCAN_BKFIL_API:{}".format(config.api_url))
    print("SCAN_CHIP:{}".format(config.chip))
    if config.port:
        print("SCAN_BKFIL_PORT:{}".format(config.port))
    else:
        print("SCAN_BKFIL_PORT_NONE:未配置 BKFIL_PORT，启动任务时必须用 --port 指定")
    if firmware:
        print("SCAN_BIN:{}".format(firmware))
    else:
        print("SCAN_BIN_NONE:未找到默认固件 all-app.bin（可先编译，或用 --bin 指定）")
    print("SCAN_START_ADDR:{}".format(config.start_addr))

    gaps: List[str] = []
    if not config.port:
        gaps.append("BKFIL_PORT")
    if config.bkfil_mode == "remote" and not config.remote_host:
        gaps.append("BKFIL_REMOTE_HOST")
    if gaps:
        print("SCAN_CONFIG_INCOMPLETE:{}".format(",".join(gaps)))
        print("NEXT_ACTION:缺少配置字段，请直接打开配置面板补齐后重试（不要用文字来回追问）")
        print("NEXT_ACTION_CMD:{}".format(open_config_command(config.workspace)))

    # 联网能力检查放最后：连不上时会抛异常，但上面的本地体检结果已经打印出来。
    capabilities = api.require_capabilities(["raw_task", "task_events", "file_upload", "file_download"])
    print("SCAN_STATE:{}".format(capabilities.get("state", "")))
    print("SCAN_RAW_TASK_AVAILABLE:true")
    print("SCAN_TASK_EVENTS_AVAILABLE:true")
    print("SCAN_FILE_UPLOAD_AVAILABLE:true")
    print("SCAN_FILE_DOWNLOAD_AVAILABLE:true")


def build_download_task(config: Config, args: argparse.Namespace, api: BkfilApi) -> FlashTask:
    api.require_capabilities(["raw_task", "task_events", "file_upload"])
    port = args.port or config.port
    if not port:
        raise FlashError("INVALID_PORT", "未指定串口，请使用 --port 或配置 BKFIL_PORT", exit_code=EXIT_CONFIG)
    firmware = args.firmware or find_default_firmware(config)
    if not firmware:
        raise FlashError("FILE_NOT_FOUND", "未找到默认固件，请使用 --bin 指定", exit_code=EXIT_CONFIG)
    if not Path(firmware).is_file():
        raise FlashError("FILE_NOT_FOUND", "固件文件不存在: {}".format(firmware), exit_code=EXIT_CONFIG)
    local_firmware = str(Path(firmware).resolve())
    task_firmware = api.upload_file(local_firmware)
    return FlashTask(
        port=port,
        chip=config.chip,
        baudrate=args.baudrate if args.baudrate is not None else config.baudrate,
        reset_baudrate=args.reset_baudrate if args.reset_baudrate is not None else config.reset_baudrate,
        firmware=task_firmware,
        start_addr=args.start_addr or config.start_addr,
        erase=args.erase or config.erase,
        reboot=config.reboot if args.reboot is None else bool(args.reboot),
    )


def build_raw_task(config: Config, args: argparse.Namespace, api: BkfilApi) -> RawTask:
    api.require_capabilities(["raw_task", "task_events"])
    port = args.port or config.port
    raw_args = parse_raw_args(args)
    validate_raw_args(raw_args)
    raw_port = extract_raw_task_port(raw_args)
    if raw_port:
        if port and raw_port != port:
            raise FlashError(
                "INVALID_PORT",
                "raw_task.port 与 args 中的端口不一致: {} != {}".format(port, raw_port),
                exit_code=EXIT_CONFIG,
                details={"port": port, "raw_args_port": raw_port},
            )
        port = raw_port
    if not port:
        raise FlashError(
            "INVALID_PORT",
            "未指定 raw_task.port，请使用 --port 或在 raw args 中提供 -p/--portnum",
            exit_code=EXIT_CONFIG,
        )
    return RawTask(port=port, args=raw_args)


def parse_raw_args(args: argparse.Namespace) -> List[str]:
    if args.raw_args_json and args.raw_args:
        raise FlashError(
            "INVALID_REQUEST",
            "--raw-args-json 与 --raw-args 只能选择一种",
            exit_code=EXIT_CONFIG,
        )
    if args.raw_args_json:
        try:
            raw_args = json.loads(args.raw_args_json)
        except ValueError as exc:
            raise FlashError(
                "INVALID_REQUEST",
                "--raw-args-json 不是合法 JSON: {}".format(exc),
                exit_code=EXIT_CONFIG,
            )
        if not isinstance(raw_args, list) or not all(isinstance(item, str) for item in raw_args):
            raise FlashError(
                "INVALID_REQUEST",
                "--raw-args-json 必须是字符串数组",
                exit_code=EXIT_CONFIG,
                details={"raw_args_json": args.raw_args_json},
            )
        return raw_args
    if args.raw_args:
        return list(args.raw_args)
    raise FlashError(
        "INVALID_REQUEST",
        "raw-task 模式必须提供 --raw-args-json 或 --raw-args",
        exit_code=EXIT_CONFIG,
    )


def validate_raw_args(raw_args: List[str]) -> None:
    if not raw_args:
        raise FlashError("INVALID_REQUEST", "raw_task.args 不能为空", exit_code=EXIT_CONFIG)
    forbidden = Path(raw_args[0]).name.lower()
    if forbidden in {"python", "python3", "py", "bk_loader.py", "bk_loader.exe"}:
        raise FlashError(
            "INVALID_REQUEST",
            "raw_task.args 只能包含 bk_loader 参数，不能包含解释器或 bk_loader 入口",
            exit_code=EXIT_CONFIG,
            details={"first_arg": raw_args[0]},
        )


def extract_raw_task_port(raw_args: List[str]) -> str:
    for index, item in enumerate(raw_args):
        if item in {"-p", "--portnum"} and index + 1 < len(raw_args):
            return raw_args[index + 1]
        if item.startswith("--portnum="):
            return item.split("=", 1)[1]
    return ""


def run_raw_task(api: BkfilApi, task: RawTask) -> int:
    response = api.start_raw_task(task)
    task_id = str(response.get("task_id") or "")
    events_url = str(response.get("events_url") or "")
    if not task_id:
        raise FlashError("INVALID_RESPONSE", "BKFIL 未返回 task_id", details={"response": response})
    print("TASK_ID:{}".format(task_id))
    events = TaskEvents(api.base_url, task_id, events_url)
    try:
        events.open()
        while True:
            event = events.read_event()
            if event is None:
                code = handle_stream_closed(api, task_id, events)
                if code is None:
                    continue
                return code
            code = handle_event(event)
            if code is not None:
                return code
    except KeyboardInterrupt:
        api.cancel(task_id)
        return 130
    except FlashError:
        try:
            api.cancel(task_id, "client_error")
        except FlashError:
            pass
        raise
    finally:
        events.close()


def build_download_raw_args(task: FlashTask) -> List[str]:
    raw_args = [
        "download",
        "--portnum",
        task.port,
        "--baudrate",
        str(task.baudrate),
        "--reset_baudrate",
        str(task.reset_baudrate),
        "--infile",
        task.firmware,
        "--startaddr",
        task.start_addr,
    ]
    erase_mode = (task.erase or DEFAULT_ERASE).strip().lower()
    if erase_mode in {"none", "no", "false", "0"}:
        raw_args.extend(["--pre_erase", "0"])
    else:
        raw_args.extend(["--pre_erase", "1"])
        if erase_mode in {"all", "chip_all", "chip-all"}:
            raw_args.append("-c")
    if task.reboot:
        raw_args.append("-r")
    return raw_args


def handle_stream_closed(api: BkfilApi, task_id: str, events: TaskEvents) -> Optional[int]:
    task = query_task_or_none(api, task_id)
    if task is None:
        print("TASK_NOT_FOUND")
        return EXIT_ERROR
    state = str(task.get("state") or "")
    if state in {"running", "pending"}:
        print("TASK_STREAM_RECONNECT:{}".format(state))
        events.close()
        time.sleep(1)
        events.open()
        return None
    return finish_from_task(task)


def finish_from_task(task: Dict[str, Any]) -> int:
    state = str(task.get("state") or "")
    if state == "completed":
        print("TASK_COMPLETED:{}".format(json.dumps(task.get("result") or {}, ensure_ascii=False)))
        return EXIT_OK
    if state == "failed":
        print("TASK_FAILED:{}".format(json.dumps(task.get("error") or {}, ensure_ascii=False)))
        return EXIT_ERROR
    if state == "cancelled":
        print("TASK_CANCELLED:{}".format(cancellation_reason(task)))
        return EXIT_ERROR
    print("TASK_STREAM_CLOSED:{}".format(state or "unknown"))
    return EXIT_ERROR


def cancellation_reason(payload: Dict[str, Any]) -> str:
    reason = payload.get("reason")
    if reason:
        return str(reason)
    result = payload.get("result")
    if isinstance(result, dict) and result.get("reason"):
        return str(result.get("reason"))
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("reason") or error.get("code") or error.get("message") or "")
    return ""


def query_task_or_none(api: BkfilApi, task_id: str) -> Optional[Dict[str, Any]]:
    try:
        return api.task(task_id)
    except FlashError as exc:
        if exc.code == "TASK_NOT_FOUND":
            return None
        raise


def handle_event(event: Dict[str, Any]) -> Optional[int]:
    event_type = str(event.get("type") or "")
    if event_type == "task_log":
        level = str(event.get("level") or "info").upper()
        message = str(event.get("message") or event.get("text") or "")
        print("[{}] {}".format(level, message), end="" if message.endswith("\n") else "\n")
    elif event_type == "task_progress":
        name = str(event.get("name") or "progress")
        progress = event.get("progress", "")
        print("PROGRESS:{}:{}".format(name, progress))
    elif event_type == "task_started":
        print("TASK_STARTED:{}".format(event.get("task_id", "")))
    elif event_type in {"task_suspended", "task_resuming", "task_resumed"}:
        print("TASK_TRANSITION:{}".format(json.dumps(event, ensure_ascii=False)))
    elif event_type == "task_completed":
        print("TASK_COMPLETED:{}".format(json.dumps(event.get("result") or {}, ensure_ascii=False)))
        return EXIT_OK
    elif event_type == "task_failed":
        print("TASK_FAILED:{}".format(json.dumps(event.get("error") or {}, ensure_ascii=False)))
        return EXIT_ERROR
    elif event_type == "task_cancelled":
        print("TASK_CANCELLED:{}".format(cancellation_reason(event)))
        return EXIT_ERROR
    elif event_type == "task_heartbeat":
        pass
    else:
        print("TASK_EVENT:{}".format(json.dumps(event, ensure_ascii=False)))
    return None


def remember_args(config: Config, args: argparse.Namespace, task: Optional[FlashTask] = None) -> None:
    if args.chip:
        config.write_field("CHIP", config.chip)
    if args.mode:
        config.write_field("BKFIL_MODE", config.bkfil_mode)
    if args.remote_host:
        config.write_field("BKFIL_MODE", "remote")
        config.write_field("BKFIL_REMOTE_HOST", config.remote_host)
    if task and args.port:
        config.write_field("BKFIL_PORT", task.port)
    if task and args.baudrate is not None:
        config.write_field("FLASH_BAUDRATE", str(task.baudrate))
    if task and args.reset_baudrate is not None:
        config.write_field("FLASH_RESET_BAUDRATE", str(task.reset_baudrate))
    if task and args.start_addr:
        config.write_field("FLASH_START_ADDR", task.start_addr)
    if task and args.erase:
        config.write_field("FLASH_ERASE", task.erase)
    if task and args.reboot is not None:
        config.write_field("FLASH_REBOOT", "true" if task.reboot else "false")


def find_default_firmware(config: Config) -> str:
    default_path = (
        config.workspace
        / config.solution_dir
        / "projects"
        / config.current_project
        / "build"
        / config.chip
        / config.current_project
        / "package"
        / "all-app.bin"
    )
    if default_path.is_file():
        return str(default_path)
    build_dir = config.workspace / config.solution_dir / "projects" / config.current_project / "build"
    if build_dir.is_dir():
        matches = list(build_dir.rglob("all-app.bin"))
        if matches:
            return str(matches[0])
    return ""


def error_from_http(exc: urllib.error.HTTPError, path: str) -> FlashError:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except Exception:
        payload = {}
    error = error_from_payload(payload, path)
    error.details.setdefault("http_status", exc.code)
    return error


def error_from_payload(payload: Any, path: str) -> FlashError:
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        error = payload["error"]
        code = str(error.get("code") or "INVALID_RESPONSE")
        message = str(error.get("message") or "BKFIL API 请求失败")
        reason = error.get("reason")
    elif isinstance(payload, dict):
        code = str(payload.get("error") or "INVALID_RESPONSE")
        message = str(payload.get("message") or "BKFIL API 请求失败")
        reason = payload.get("reason")
    else:
        code = "INVALID_RESPONSE"
        message = "BKFIL API 请求失败"
        reason = None
    details = {"path": path}
    if reason:
        details["reason"] = reason
    hint = ""
    if code == "INVALID_REQUEST" and "unsupported raw_task option" in message:
        hint = (
            "当前 BKFIL 运行态仍在执行旧 raw_task 参数 allowlist。"
            "请重启或热重启 BKFIL 到最新公共能力 API 实现；新协议不应由 BKFIL 校验 bk_loader 参数。"
        )
    return FlashError(code, message, details=details, hint=hint)


def recv_until(sock: socket.socket, marker: bytes) -> bytes:
    data = b""
    while marker not in data:
        chunk = sock.recv(1)
        if not chunk:
            break
        data += chunk
    return data


def recv_exact(sock: socket.socket, length: int) -> bytes:
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise FlashError("TASK_EVENTS_CLOSED", "任务事件 WebSocket 已关闭")
        data += chunk
    return data


def read_websocket_frame(sock: socket.socket) -> Tuple[int, bytes]:
    header = recv_exact(sock, 2)
    opcode = header[0] & 0x0F
    masked = bool(header[1] & 0x80)
    length = header[1] & 0x7F
    if length == 126:
        length = int.from_bytes(recv_exact(sock, 2), "big")
    elif length == 127:
        length = int.from_bytes(recv_exact(sock, 8), "big")
    mask = recv_exact(sock, 4) if masked else b""
    payload = recv_exact(sock, length)
    if masked:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def send_websocket_frame(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    mask = os.urandom(4)
    length = len(payload)
    if length < 126:
        header = bytes([0x80 | opcode, 0x80 | length])
    elif length <= 0xFFFF:
        header = bytes([0x80 | opcode, 0x80 | 126]) + length.to_bytes(2, "big")
    else:
        header = bytes([0x80 | opcode, 0x80 | 127]) + length.to_bytes(8, "big")
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(header + mask + masked)


def apply_cli_overrides(config: Config, args: argparse.Namespace) -> None:
    mode = args.mode or config.bkfil_mode
    remote_host = args.remote_host or config.remote_host
    if args.remote_host:
        mode = "remote"
    bkfil_mode, remote_host, api_url = resolve_bkfil_api_url(
        read_env(config.env_file),
        mode_override=mode,
        remote_host_override=remote_host,
    )
    config.bkfil_mode = bkfil_mode
    config.remote_host = remote_host
    config.api_url = api_url


def read_env(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def resolve_bkfil_api_url(
    env: Dict[str, str],
    *,
    mode_override: str = "",
    remote_host_override: str = "",
) -> Tuple[str, str, str]:
    mode = (mode_override or env.get("BKFIL_MODE", "")).strip().lower()
    remote_host = (remote_host_override or env.get("BKFIL_REMOTE_HOST", "")).strip()
    if not mode:
        mode = "local"
    if mode == "remote":
        if not remote_host:
            raise FlashError(
                "MISSING_REMOTE_CONFIG",
                "remote 模式缺少 BKFIL_REMOTE_HOST",
                exit_code=EXIT_CONFIG,
                hint=(
                    "请在配置面板选择 remote 并填写远程主机地址（--focus bkfil），或使用 "
                    "--remote-host <IP> 指定。"
                ),
            )
        return (
            "remote",
            remote_host,
            "http://{}:{}".format(remote_host, BKFIL_PORT),
        )
    if mode != "local":
        raise FlashError(
            "INVALID_BKFIL_MODE",
            "BKFIL_MODE 无效: {}（仅支持 local / remote）".format(mode),
            exit_code=EXIT_CONFIG,
        )
    return "local", remote_host, DEFAULT_API_URL


def request_id(prefix: str) -> str:
    return "{}_{}".format(prefix, int(time.time() * 1000))


def parse_int(value: Any, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def parse_bool(value: Any, default: bool) -> bool:
    if value in (None, ""):
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def connection_hint(api_url: str) -> str:
    download_tip = "若尚未安装 BKFIL，可从 {} 下载。".format(BKFIL_DOWNLOAD_URL)
    parsed = urllib.parse.urlparse(api_url)
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        return (
            "请确认目标机器上的 BKFIL 桌面程序已启动（≥{}），主机地址正确，且端口段 {}-{} 可达。{}"
        ).format(
            BKFIL_MIN_VERSION,
            PORT_SCAN_START,
            PORT_SCAN_START + PORT_SCAN_COUNT - 1,
            download_tip,
        )
    return (
        "请确认本机 BKFIL 桌面程序已启动（≥{}，不是在浏览器中打开）。{}"
        "若板子接在另一台机器上，请在配置面板选择 remote 并填写 BKFIL_REMOTE_HOST（--focus bkfil）。"
    ).format(BKFIL_MIN_VERSION, download_tip)


# 这些错误都可以通过配置面板补齐/修正后重试，统一给出打开面板的现成命令，
# 让任意 AI/tool 照抄即可，不必自己推断下一步。
CONFIG_PANEL_CODES = {
    "ENV_MISSING",
    "ENV_INVALID",
    "MISSING_REMOTE_CONFIG",
    "INVALID_PORT",
    "INVALID_BKFIL_MODE",
    "AI_CAPABILITY_UNAVAILABLE",
}


def open_config_command(workspace: Path) -> str:
    """拼出打开 bkfil 分组配置面板的现成命令（供 NEXT_ACTION_CMD 输出）。"""
    open_config = (
        Path(__file__).resolve().parent.parent.parent
        / "open-armino-config"
        / "open_config.py"
    ).resolve()
    return 'python3 "{}" --workspace "{}" --focus bkfil --oneshot'.format(open_config, workspace)


def print_error(error: FlashError, workspace: Optional[Path] = None) -> None:
    print("ERROR:{}".format(error.message))
    print("{}:{}".format(error.code, error.message))
    if error.hint:
        print("HINT:{}".format(error.hint))
    if error.details:
        print("DETAILS:{}".format(json.dumps(error.details, ensure_ascii=False)))
    if workspace is not None and error.code in CONFIG_PANEL_CODES:
        print("NEXT_ACTION:请直接打开配置面板补齐/修正配置后重试（不要用文字来回追问）")
        print("NEXT_ACTION_CMD:{}".format(open_config_command(workspace)))


if __name__ == "__main__":
    raise SystemExit(main())
