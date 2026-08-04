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

"""ARMINO serial log client for the BKFIL public task API."""

from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import re
import select
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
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
DEFAULT_BAUDRATE = 115200
DEFAULT_LINE_ENDING = "crlf"
DEFAULT_MESSAGE_LANG = "zh"
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2
EXIT_EXPECT_TIMEOUT = 3
EXIT_WRITE_FAIL = 4
EXIT_INTERRUPT = 130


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

LEVEL_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40, "FATAL": 50}
LEVEL_PATTERNS = [
    (re.compile(r"\bLOGE\b|\[E\]|\bERROR\b"), "ERROR"),
    (re.compile(r"\bLOGW\b|\[W\]|\bWARN(?:ING)?\b"), "WARN"),
    (re.compile(r"\bLOGI\b|\[I\]|\bINFO\b"), "INFO"),
    (re.compile(r"\bLOGD\b|\[D\]|\bDEBUG\b"), "DEBUG"),
]
TAG_RE = re.compile(r"\[([A-Za-z][A-Za-z0-9_\-]{1,31})\]")
CRASH_RE = re.compile(
    r"\b(MEPC|MTVAL|MCAUSE|MSTATUS|HardFault|BusFault|MemManage|UsageFault|"
    r"Backtrace|call\s*stack|Show\s+more\s+call\s*stack|Stack\s+overflow|"
    r"assert\s+failed|panic|abort\(\)|FAULT|exception|Reboot\s+caused\s+by)\b",
    re.IGNORECASE,
)
CANCEL_REASON_MESSAGES: Dict[str, Dict[str, str]] = {
    "interrupted_by_exclusive_task": {
        "zh": (
            "旧版 BKFIL 可能会用该 reason 表示同端口独占任务中断日志任务。"
            "新版协议应使用 task_suspended/task_resuming/task_resumed 表达临时挂起与恢复。"
        ),
        "en": (
            "Older BKFIL versions may use this reason when an exclusive task interrupts a log task. "
            "Newer protocol versions should report temporary suspension and recovery with "
            "task_suspended/task_resuming/task_resumed."
        ),
    },
    "duration_reached": {
        "zh": "已达到用户设置的日志观察时长，skill 已请求 BKFIL 停止日志任务。",
        "en": "The configured log duration was reached, and the skill asked BKFIL to stop the log task.",
    },
    "expect_hit": {
        "zh": "已匹配到 expect 目标，skill 已请求 BKFIL 停止日志任务。",
        "en": "The expected pattern was matched, and the skill asked BKFIL to stop the log task.",
    },
    "expect_timeout": {
        "zh": "等待 expect 目标超时，skill 已请求 BKFIL 停止日志任务。",
        "en": "Waiting for the expected pattern timed out, and the skill asked BKFIL to stop the log task.",
    },
    "send_then_exit": {
        "zh": "命令发送完成后按参数要求退出，skill 已请求 BKFIL 停止日志任务。",
        "en": "The command was sent and send-then-exit was requested, so the skill asked BKFIL to stop the log task.",
    },
    "user_cancelled": {
        "zh": "用户或调用方请求取消，BKFIL 已停止当前日志任务。",
        "en": "The user or caller requested cancellation, and BKFIL stopped the current log task.",
    },
    "client_error": {
        "zh": "客户端发生错误后请求 BKFIL 取消当前日志任务。",
        "en": "The client hit an error and asked BKFIL to cancel the current log task.",
    },
}


class LogError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        exit_code: int = EXIT_ERROR,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}


@dataclass
class Config:
    workspace: Path
    env_file: Path
    api_url: str
    port: str
    baudrate: int
    message_lang: str

    @classmethod
    def load(cls, workspace: Path) -> "Config":
        env_file = workspace / "armino_ai_coding.env"
        if not env_file.is_file():
            raise LogError(
                "ENV_MISSING",
                "配置文件不存在: {}".format(env_file),
                exit_code=EXIT_CONFIG,
                details={"env_file": str(env_file)},
            )
        env = read_env(env_file)
        _, _, api_url = resolve_bkfil_api_url(env)
        return cls(
            workspace=workspace,
            env_file=env_file,
            api_url=api_url,
            port=resolve_log_port(env),
            baudrate=parse_int(env.get("LOG_BAUDRATE"), DEFAULT_BAUDRATE),
            message_lang=normalize_message_lang(env.get("LOG_MESSAGE_LANG", DEFAULT_MESSAGE_LANG)),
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
            lines.append("{}={}".format(key, value))
        self.env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


@dataclass
class LogTask:
    port: str
    baudrate: int
    duration: float
    send: List[str]
    expect: str
    expect_timeout: float
    inter_cmd_delay_ms: int
    line_ending: str
    interactive: bool
    send_then_exit: bool
    filter_tags: str
    filter_level: str
    grep: str
    no_save: bool
    no_timestamp: bool
    no_direction: bool
    no_source: bool
    log_file: str
    save_dir: str
    message_lang: str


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
            raise LogError(
                "AI_CAPABILITY_UNAVAILABLE",
                "连接到的服务不是 BKFIL（service={}）；请确认端口段 {}-{} 上运行的是 BKFIL".format(
                    data.get("service"),
                    PORT_SCAN_START,
                    PORT_SCAN_START + PORT_SCAN_COUNT - 1,
                ),
                details={"capabilities": data},
            )
        if str(data.get("state") or "") != "available":
            raise LogError(
                "AI_CAPABILITY_UNAVAILABLE",
                "BKFIL AI 能力不可用: {}".format(data.get("unavailable_reason") or data.get("state")),
                details={"capabilities": data},
            )
        capabilities = data.get("capabilities") or {}
        missing = []
        for name in names:
            capability = capabilities.get(name)
            if not isinstance(capability, dict) or not capability.get("available"):
                missing.append(name)
        if missing:
            raise LogError(
                "CAPABILITY_NOT_SUPPORTED",
                "BKFIL 未开放能力: {}".format(", ".join(missing)),
                details={"capabilities": data},
            )
        return data

    def start_log(self, task: LogTask) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/v1/tasks/start",
            {
                "request_id": request_id("serial_log"),
                "params": {
                    "type": "serial_log",
                    "serial_log": {
                        "port": task.port,
                        "baudrate": task.baudrate,
                    },
                },
            },
        )

    def write_log(self, task_id: str, text: str) -> None:
        self._request(
            "POST",
            "/v1/log/{}/write".format(urllib.parse.quote(task_id, safe="")),
            {"request_id": request_id("log_write"), "params": {"text": text}},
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
            raise LogError(
                "AI_CAPABILITY_UNAVAILABLE",
                "BKFIL API 不可用，请先启动或恢复 BKFIL: {}".format(exc),
                details={"api_url": self.base_url, "path": path},
            )
        try:
            payload_data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise LogError("INVALID_RESPONSE", "BKFIL API 返回非 JSON 响应: {}".format(exc))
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
        last_error: Optional[LogError] = None
        for url in self._candidate_urls():
            try:
                self._open_url(url)
                return
            except LogError as exc:
                last_error = exc
        if last_error:
            raise last_error
        raise LogError("TASK_EVENTS_UNAVAILABLE", "任务事件 WebSocket 地址不可用")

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
            raise LogError(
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
            raise LogError(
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

    def read_event(self, timeout: float = 0.5) -> Optional[Dict[str, Any]]:
        if self.sock is None:
            raise LogError("TASK_EVENTS_NOT_OPEN", "任务事件 WebSocket 未打开")
        readable, _, _ = select.select([self.sock], [], [], timeout)
        if not readable:
            return {}
        while True:
            try:
                opcode, payload = read_websocket_frame(self.sock)
            except LogError as exc:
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
                raise LogError("INVALID_EVENT", "任务事件不是 JSON: {}".format(exc))
            return event if isinstance(event, dict) else {}

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None


class Recorder:
    def __init__(self, task: LogTask) -> None:
        self.show_ts = not task.no_timestamp
        self.show_dir = not task.no_direction
        self.log_fh = None
        if not task.no_save:
            path = Path(task.log_file) if task.log_file else default_log_path(task.save_dir, task.port)
            path.parent.mkdir(parents=True, exist_ok=True)
            append = path.exists() and path.stat().st_size > 0
            self.log_fh = path.open("a" if append else "w", encoding="utf-8", buffering=1)
            if append:
                self.log_fh.write(
                    "\n----- new session @ {} port={} baud={} -----\n".format(
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        task.port,
                        task.baudrate,
                    )
                )
            self.emit("SYS", "LOG file: {}{}".format(path, " (append)" if append else ""), to_file=False)

    def emit(self, direction: str, text: str, *, to_file: Optional[bool] = None) -> None:
        parts: List[str] = []
        if self.show_ts:
            parts.append("[{}]".format(datetime.now().strftime("%H:%M:%S.%f")[:-3]))
        if self.show_dir:
            parts.append("{:<3} |".format(direction))
        line = " ".join(parts + [text])
        safe_console_write(line)
        write_file = (direction != "SYS") if to_file is None else to_file
        if self.log_fh and write_file:
            self.log_fh.write(line + "\n")

    def close(self) -> None:
        if self.log_fh:
            self.log_fh.close()


class LineFilter:
    def __init__(self, tags: str, level: str, grep: str) -> None:
        self.tags = {item.strip() for item in tags.split(",") if item.strip()}
        self.level = level.upper().strip()
        self.grep = re.compile(grep) if grep else None

    def match(self, line: str) -> bool:
        if self.tags:
            tags = set(TAG_RE.findall(line))
            if not tags.intersection(self.tags):
                return False
        if self.level:
            level = detect_level(line) or "DEBUG"
            if LEVEL_RANK.get(level, 0) < LEVEL_RANK.get(self.level, 0):
                return False
        if self.grep and not self.grep.search(line):
            return False
        return True


class TaskLogLineBuffer:
    def __init__(self) -> None:
        self.buffers: Dict[str, str] = {}
        self.connection_by_task: Dict[str, str] = {}

    def push(self, event: Dict[str, Any]) -> List[str]:
        task_id = str(event.get("task_id") or "")
        connection_id = str(event.get("connection_id") or "")
        if task_id:
            previous_connection = self.connection_by_task.get(task_id)
            if previous_connection is not None and previous_connection != connection_id:
                self.buffers.pop(self._key(task_id, previous_connection), None)
            self.connection_by_task[task_id] = connection_id
        key = self._key(task_id, connection_id)
        text = self._event_text(event)
        if not text:
            return []
        merged = self.buffers.get(key, "") + text
        parts = merged.split("\n")
        self.buffers[key] = parts.pop() if parts else ""
        return [line for line in parts if line]

    def flush_task(self, task_id: str) -> List[str]:
        lines: List[str] = []
        prefix = "{}:".format(task_id)
        for key in list(self.buffers):
            if key.startswith(prefix):
                rest = self.buffers.pop(key)
                if rest:
                    lines.append(rest)
        if task_id:
            self.connection_by_task.pop(task_id, None)
        return lines

    @staticmethod
    def _key(task_id: str, connection_id: str) -> str:
        return "{}:{}".format(task_id, connection_id)

    @staticmethod
    def _event_text(event: Dict[str, Any]) -> str:
        data_base64 = str(event.get("data_base64") or "")
        if data_base64:
            try:
                raw = base64.b64decode(data_base64, validate=False)
            except (ValueError, TypeError):
                raw = b""
            if raw:
                return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        return str(event.get("text") or event.get("message") or "").replace("\r\n", "\n").replace("\r", "\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        workspace = find_workspace_dir(args.workspace)
        config = Config.load(workspace)
        api = BkfilApi(config.api_url)
        if args.action == "scan":
            print_scan(config, api)
            remember_args(config, args)
            return EXIT_OK
        task = build_task(config, args, api)
        remember_args(config, args, task)
        return run_view(api, task)
    except LogError as exc:
        print_error(exc)
        return exc.exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start BKFIL serial log task")
    parser.add_argument("--action", choices=["view", "scan"], default="view")
    parser.add_argument("--workspace", default="")
    parser.add_argument("--port", default="")
    parser.add_argument("--baudrate", type=int, default=None)
    parser.add_argument("--filter-tag", default="")
    parser.add_argument("--filter-level", default="")
    parser.add_argument("--grep", default="")
    parser.add_argument("--no-save", action="store_true")
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument("--log-file", default="")
    parser.add_argument("--send", action="append", default=[])
    parser.add_argument("--send-file", default="")
    parser.add_argument("--expect", default="")
    parser.add_argument("--timeout", dest="expect_timeout", type=float, default=10.0)
    parser.add_argument("--inter-cmd-delay", type=int, default=200)
    parser.add_argument("--line-ending", choices=["crlf", "lf", "cr"], default="")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--send-then-exit", action="store_true")
    parser.add_argument("--no-timestamp", action="store_true")
    parser.add_argument("--no-direction", action="store_true")
    parser.add_argument("--no-source", action="store_true")
    parser.add_argument("--message-lang", choices=["zh", "en"], default="")
    return parser


def print_scan(config: Config, api: BkfilApi) -> None:
    capabilities = api.require_capabilities(["serial_log", "task_events"])
    print("SCAN_BKFIL_API:{}".format(config.api_url))
    print("SCAN_STATE:{}".format(capabilities.get("state", "")))
    print("SCAN_SERIAL_LOG_AVAILABLE:true")
    print("SCAN_TASK_EVENTS_AVAILABLE:true")
    if config.port:
        print("SCAN_LOG_PORT:{}".format(config.port))
    else:
        print("SCAN_LOG_PORT_NONE:未配置 LOG_PORT 或 BKFIL_PORT，启动任务时必须用 --port 指定")


def build_task(config: Config, args: argparse.Namespace, api: BkfilApi) -> LogTask:
    api.require_capabilities(["serial_log", "task_events"])
    port = args.port or config.port
    if not port:
        raise LogError("INVALID_PORT", "未指定串口，请使用 --port 或配置 LOG_PORT / BKFIL_PORT", exit_code=EXIT_CONFIG)
    send = list(args.send)
    if args.send_file:
        send.extend(read_send_file(args.send_file))
    save_dir = str(config.workspace / "logs")
    return LogTask(
        port=port,
        baudrate=args.baudrate if args.baudrate is not None else config.baudrate,
        duration=args.duration,
        send=send,
        expect=args.expect,
        expect_timeout=args.expect_timeout,
        inter_cmd_delay_ms=args.inter_cmd_delay,
        line_ending=args.line_ending or DEFAULT_LINE_ENDING,
        interactive=args.interactive,
        send_then_exit=args.send_then_exit,
        filter_tags=args.filter_tag,
        filter_level=args.filter_level,
        grep=args.grep,
        no_save=args.no_save,
        no_timestamp=args.no_timestamp,
        no_direction=args.no_direction,
        no_source=args.no_source,
        log_file=args.log_file,
        save_dir=save_dir,
        message_lang=normalize_message_lang(args.message_lang or config.message_lang),
    )


def run_view(api: BkfilApi, task: LogTask) -> int:
    response = api.start_log(task)
    task_id = str(response.get("task_id") or "")
    events_url = str(response.get("events_url") or "")
    if not task_id:
        raise LogError("INVALID_RESPONSE", "BKFIL 未返回 task_id", details={"response": response})
    print("TASK_ID:{}".format(task_id))
    recorder = Recorder(task)
    line_filter = LineFilter(task.filter_tags, task.filter_level, task.grep)
    events = TaskEvents(api.base_url, task_id, events_url)
    stop = threading.Event()
    write_error: "queue.Queue[LogError]" = queue.Queue()
    try:
        events.open()
        send_commands(api, task_id, recorder, task)
        if task.interactive:
            start_stdin_forwarder(api, task_id, recorder, stop, task.line_ending, write_error)
        if task.send_then_exit and not task.expect:
            api.cancel(task_id, "send_then_exit")
            return EXIT_OK
        return consume_events(api, task_id, events, recorder, line_filter, task, stop, write_error)
    except KeyboardInterrupt:
        api.cancel(task_id)
        return EXIT_INTERRUPT
    except LogError:
        try:
            api.cancel(task_id, "client_error")
        except LogError:
            pass
        raise
    finally:
        stop.set()
        events.close()
        recorder.close()


def consume_events(
    api: BkfilApi,
    task_id: str,
    events: TaskEvents,
    recorder: Recorder,
    line_filter: LineFilter,
    task: LogTask,
    stop: threading.Event,
    write_error: "queue.Queue[LogError]",
) -> int:
    expect_re = re.compile(task.expect) if task.expect else None
    expect_deadline = time.time() + task.expect_timeout if expect_re else 0
    duration_deadline = time.time() + task.duration if task.duration > 0 else 0
    line_buffer = TaskLogLineBuffer()
    while not stop.is_set():
        if not write_error.empty():
            raise write_error.get()
        if duration_deadline and time.time() >= duration_deadline:
            recorder.emit("SYS", "DURATION_REACHED: {}s".format(task.duration))
            api.cancel(task_id, "duration_reached")
            return EXIT_OK
        if expect_re and time.time() >= expect_deadline:
            recorder.emit("SYS", "EXPECT_TIMEOUT: {}".format(task.expect))
            api.cancel(task_id, "expect_timeout")
            return EXIT_EXPECT_TIMEOUT
        event = events.read_event()
        if event == {}:
            continue
        if event is None:
            code = handle_stream_closed(api, task_id, events, recorder, task.message_lang)
            if code is None:
                continue
            flush_task_log_buffer(task_id, line_buffer, recorder, line_filter, task, expect_re, api)
            return code
        event_type = str(event.get("type") or "")
        if event_type == "task_log":
            direction = str(event.get("direction") or "").lower()
            source = str(event.get("source") or "")
            label = "RX" if direction == "rx" else "TX" if direction == "tx" else "SYS"
            display_label = display_direction(label, source, task.no_source)
            for line in line_buffer.push(event):
                if emit_task_log_line(label, display_label, line, recorder, line_filter, task, expect_re, api, task_id):
                    return EXIT_OK
        elif event_type == "task_completed":
            flush_task_log_buffer(task_id, line_buffer, recorder, line_filter, task, expect_re, api)
            recorder.emit("SYS", "TASK_COMPLETED:{}".format(json.dumps(event.get("result") or {}, ensure_ascii=False)), to_file=False)
            return EXIT_OK
        elif event_type == "task_failed":
            flush_task_log_buffer(task_id, line_buffer, recorder, line_filter, task, expect_re, api)
            recorder.emit("SYS", "TASK_FAILED:{}".format(json.dumps(event.get("error") or {}, ensure_ascii=False)), to_file=False)
            return EXIT_ERROR
        elif event_type == "task_cancelled":
            flush_task_log_buffer(task_id, line_buffer, recorder, line_filter, task, expect_re, api)
            emit_task_cancelled(recorder, cancellation_reason(event), task.message_lang)
            return EXIT_OK
        elif event_type in {"task_suspended", "task_resuming", "task_resumed"}:
            recorder.emit("SYS", format_task_transition(event), to_file=False)
        elif event_type == "baudrate_changed":
            recorder.emit("SYS", format_baudrate_changed(event), to_file=False)
        elif event_type == "disconnected":
            flush_task_log_buffer(task_id, line_buffer, recorder, line_filter, task, expect_re, api)
            recorder.emit("SYS", format_disconnected(event), to_file=False)
            return EXIT_ERROR
        elif event_type in {"task_started", "task_heartbeat", "task_progress"}:
            continue
        else:
            recorder.emit("SYS", "TASK_EVENT:{}".format(json.dumps(event, ensure_ascii=False)), to_file=False)
    return EXIT_OK


def emit_task_log_line(
    label: str,
    display_label: str,
    line: str,
    recorder: Recorder,
    line_filter: LineFilter,
    task: LogTask,
    expect_re: Optional[re.Pattern[str]],
    api: BkfilApi,
    task_id: str,
) -> bool:
    if label == "RX":
        if line_filter.match(line):
            recorder.emit(display_label, line)
        if CRASH_RE.search(line):
            recorder.emit("SYS", "CRASH_HINT: {}".format(line), to_file=False)
        if expect_re and expect_re.search(line):
            recorder.emit("SYS", "EXPECT_HIT: {}".format(task.expect))
            api.cancel(task_id, "expect_hit")
            return True
    elif label == "TX":
        recorder.emit(display_label, line)
    elif line:
        recorder.emit("SYS", line, to_file=False)
    return False


def flush_task_log_buffer(
    task_id: str,
    line_buffer: TaskLogLineBuffer,
    recorder: Recorder,
    line_filter: LineFilter,
    task: LogTask,
    expect_re: Optional[re.Pattern[str]],
    api: BkfilApi,
) -> None:
    for line in line_buffer.flush_task(task_id):
        emit_task_log_line("RX", display_direction("RX", "device", task.no_source), line, recorder, line_filter, task, expect_re, api, task_id)


def format_task_transition(event: Dict[str, Any]) -> str:
    event_type = str(event.get("type") or event.get("event_type") or "")
    port = str(event.get("port") or "")
    from_state = str(event.get("from_state") or "")
    to_state = str(event.get("to_state") or "")
    reason = str(event.get("reason") or "")
    caused_by = str(event.get("caused_by_task_id") or "")
    message = str(event.get("message") or "")
    label = event_type.upper()
    parts = [label]
    if port:
        parts.append(port)
    if from_state or to_state:
        parts.append("{}->{}".format(from_state or "-", to_state or "-"))
    if reason:
        parts.append("reason={}".format(reason))
    if caused_by:
        parts.append("caused_by={}".format(caused_by))
    if message:
        parts.append(message)
    return ":".join(parts)


def format_baudrate_changed(event: Dict[str, Any]) -> str:
    port = str(event.get("port") or "")
    old_baudrate = event.get("old_baudrate", "")
    new_baudrate = event.get("new_baudrate", "")
    changed_by = str(event.get("changed_by") or event.get("source") or "")
    message = str(event.get("message") or "")
    parts = ["BAUDRATE_CHANGED"]
    if port:
        parts.append(port)
    parts.append("{}->{}".format(old_baudrate, new_baudrate))
    if changed_by:
        parts.append("by={}".format(changed_by))
    if message:
        parts.append(message)
    return ":".join(parts)


def format_disconnected(event: Dict[str, Any]) -> str:
    port = str(event.get("port") or "")
    reason_code = str(event.get("reason_code") or "")
    message = str(event.get("message") or "串口已断开，请重新发起日志任务")
    parts = ["DISCONNECTED"]
    if port:
        parts.append(port)
    if reason_code:
        parts.append(reason_code)
    parts.append(message)
    return ":".join(parts)


def display_direction(label: str, source: str, no_source: bool) -> str:
    if no_source or label not in {"RX", "TX"}:
        return label
    normalized_source = source.strip()
    if label == "RX":
        if not normalized_source or normalized_source == "device":
            return "RX"
        return "RX({}?)".format(normalized_source)
    if not normalized_source:
        return "TX(?)"
    if normalized_source == "device":
        return "TX(device?)"
    if normalized_source in {"bkfil_ui", "bkfil_internal"}:
        return "TX(BKFIL)"
    return "TX({})".format(normalized_source)


def handle_stream_closed(
    api: BkfilApi,
    task_id: str,
    events: TaskEvents,
    recorder: Recorder,
    message_lang: str,
) -> Optional[int]:
    task = query_task_or_none(api, task_id)
    if task is None:
        recorder.emit("SYS", "TASK_NOT_FOUND", to_file=False)
        return EXIT_ERROR
    state = str(task.get("state") or "")
    if state in {"running", "pending"}:
        recorder.emit("SYS", "TASK_STREAM_RECONNECT:{}".format(state), to_file=False)
        events.close()
        time.sleep(1)
        events.open()
        return None
    return finish_from_task(task, recorder, message_lang)


def finish_from_task(
    task: Dict[str, Any],
    recorder: Recorder,
    message_lang: str = DEFAULT_MESSAGE_LANG,
) -> int:
    state = str(task.get("state") or "")
    if state == "completed":
        recorder.emit(
            "SYS",
            "TASK_COMPLETED:{}".format(json.dumps(task.get("result") or {}, ensure_ascii=False)),
            to_file=False,
        )
        return EXIT_OK
    if state == "failed":
        recorder.emit(
            "SYS",
            "TASK_FAILED:{}".format(json.dumps(task.get("error") or {}, ensure_ascii=False)),
            to_file=False,
        )
        return EXIT_ERROR
    if state == "cancelled":
        emit_task_cancelled(recorder, cancellation_reason(task), message_lang)
        return EXIT_OK
    recorder.emit("SYS", "TASK_STREAM_CLOSED:{}".format(state or "unknown"), to_file=False)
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


def emit_task_cancelled(recorder: Recorder, reason: str, lang: str) -> None:
    recorder.emit("SYS", "TASK_CANCELLED:{}".format(reason), to_file=False)
    explanation = cancellation_explanation(reason, lang)
    if explanation:
        recorder.emit("SYS", "TASK_CANCELLED_EXPLAIN:{}".format(explanation), to_file=False)


def cancellation_explanation(reason: str, lang: str) -> str:
    normalized_reason = (reason or "").strip()
    normalized_lang = normalize_message_lang(lang)
    messages = CANCEL_REASON_MESSAGES.get(normalized_reason)
    if messages:
        return messages.get(normalized_lang) or messages[DEFAULT_MESSAGE_LANG]
    if normalized_reason:
        if normalized_lang == "en":
            return "BKFIL cancelled the log task with reason: {}.".format(normalized_reason)
        return "BKFIL 已取消当前日志任务，原因码：{}。".format(normalized_reason)
    if normalized_lang == "en":
        return "BKFIL cancelled the log task, but no cancellation reason was provided."
    return "BKFIL 已取消当前日志任务，但未提供取消原因。"


def query_task_or_none(api: BkfilApi, task_id: str) -> Optional[Dict[str, Any]]:
    try:
        return api.task(task_id)
    except LogError as exc:
        if exc.code == "TASK_NOT_FOUND":
            return None
        raise


def send_commands(api: BkfilApi, task_id: str, recorder: Recorder, task: LogTask) -> None:
    suffix = {"crlf": "\r\n", "lf": "\n", "cr": "\r"}[task.line_ending]
    for command in task.send:
        api.write_log(task_id, command + suffix)
        time.sleep(max(0, task.inter_cmd_delay_ms) / 1000)


def start_stdin_forwarder(
    api: BkfilApi,
    task_id: str,
    recorder: Recorder,
    stop: threading.Event,
    line_ending: str,
    write_error: "queue.Queue[LogError]",
) -> None:
    suffix = {"crlf": "\r\n", "lf": "\n", "cr": "\r"}[line_ending]

    def worker() -> None:
        for line in sys.stdin:
            if stop.is_set():
                break
            command = line.rstrip("\r\n")
            try:
                api.write_log(task_id, command + suffix)
            except LogError as exc:
                write_error.put(LogError(exc.code, exc.message, exit_code=EXIT_WRITE_FAIL, details=exc.details))
                stop.set()
                break

    threading.Thread(target=worker, daemon=True).start()


def remember_args(config: Config, args: argparse.Namespace, task: Optional[LogTask] = None) -> None:
    if task and args.port:
        config.write_field("LOG_PORT", task.port)
    if task and args.baudrate is not None:
        config.write_field("LOG_BAUDRATE", str(task.baudrate))


def error_from_http(exc: urllib.error.HTTPError, path: str) -> LogError:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except Exception:
        payload = {}
    error = error_from_payload(payload, path)
    error.details.setdefault("http_status", exc.code)
    return error


def error_from_payload(payload: Any, path: str) -> LogError:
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
    return LogError(code, message, details=details)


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
            raise LogError("TASK_EVENTS_CLOSED", "任务事件 WebSocket 已关闭")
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


def read_env(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def resolve_log_port(env: Dict[str, str]) -> str:
    log_port = env.get("LOG_PORT", "").strip()
    if log_port:
        return log_port
    return env.get("BKFIL_PORT", "").strip()


def resolve_bkfil_api_url(env: Dict[str, str]) -> Tuple[str, str, str]:
    mode = env.get("BKFIL_MODE", "").strip().lower()
    remote_host = env.get("BKFIL_REMOTE_HOST", "").strip()
    if not mode:
        mode = "local"
    if mode == "remote":
        if not remote_host:
            raise LogError(
                "MISSING_REMOTE_CONFIG",
                "remote 模式缺少 BKFIL_REMOTE_HOST",
                exit_code=EXIT_CONFIG,
            )
        return (
            "remote",
            remote_host,
            "http://{}:{}".format(remote_host, BKFIL_PORT),
        )
    if mode != "local":
        raise LogError(
            "INVALID_BKFIL_MODE",
            "BKFIL_MODE 无效: {}（仅支持 local / remote）".format(mode),
            exit_code=EXIT_CONFIG,
        )
    return "local", remote_host, DEFAULT_API_URL


def read_send_file(path: str) -> List[str]:
    result: List[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            result.append(stripped)
    return result


def request_id(prefix: str) -> str:
    return "{}_{}".format(prefix, int(time.time() * 1000))


def parse_int(value: Any, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def normalize_message_lang(value: Any) -> str:
    lang = str(value or DEFAULT_MESSAGE_LANG).strip().lower()
    if lang in {"en", "eng", "english"}:
        return "en"
    return DEFAULT_MESSAGE_LANG


def detect_level(line: str) -> Optional[str]:
    for pattern, level in LEVEL_PATTERNS:
        if pattern.search(line):
            return level
    return None


def default_log_path(save_dir: str, port: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_port = port.replace("/", "_").replace("\\", "_").replace(":", "_")
    return Path(save_dir) / "{}_{}.log".format(stamp, safe_port)


def split_lines(text: str) -> List[str]:
    lines = text.splitlines()
    return lines if lines else ([text] if text else [])


def safe_console_write(line: str) -> None:
    stream = sys.stdout
    try:
        stream.write(line + "\n")
        stream.flush()
    except UnicodeEncodeError:
        encoding = stream.encoding or "utf-8"
        data = (line + "\n").encode(encoding, errors="replace")
        if hasattr(stream, "buffer"):
            stream.buffer.write(data)
            stream.buffer.flush()
        else:
            stream.write(data.decode(encoding, errors="replace"))
            stream.flush()


def print_error(error: LogError) -> None:
    safe_console_write("ERROR:{}".format(error.message))
    safe_console_write("{}:{}".format(error.code, error.message))
    if error.details:
        safe_console_write("DETAILS:{}".format(json.dumps(error.details, ensure_ascii=False)))


if __name__ == "__main__":
    raise SystemExit(main())
