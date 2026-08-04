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

"""BKFIL 公共能力 API 的端口发现（烧录 / 日志 / 配置面板共用的单一实现来源）。

契约 A：BKFIL 在 [PORT_SCAN_START, PORT_SCAN_START + PORT_SCAN_COUNT) 端口段内监听，
服务端自身在段内取第一个空闲端口作为监听端口。注意这是服务端占用行为，客户端侧
不能据此假定"最小端口一定可用"——段内可能残留工厂模式等实例，故按下方发现策略
优先选 state=available 的端口。
契约 B：命中端口必须返回 service == BKFIL_SERVICE_ID 才认定为 BKFIL。

发现策略：
- 使用线程池并行探测整个端口段，最坏耗时仅约单口超时，避免远程 + 防火墙静默丢包时
  逐口串行等满超时。
- 用 service 字段判定身份；在身份命中的端口里**优先选 state=available 的最小端口**。
  端口段内可能同时存在多个 BKFIL 实例（例如低端口是工厂模式、其余正常），此时必须
  跳过工厂模式实例连到可用实例，而不是盲目取最小端口。
- 仅当没有任何 available 实例时，才回退到某个响应但不可用的端口（取最小），让上层
  按 state 报出 factory_mode 等原因，保留诊断信息。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

PORT_SCAN_START = 17631
PORT_SCAN_COUNT = 10
BKFIL_SERVICE_ID = "bkfil_ai_capability"
PORT_PROBE_TIMEOUT = 1.0


def _probe_one(scheme: str, host: str, port: int, timeout: float):
    """探测单个端口。命中 BKFIL 身份返回 (port, state)，否则返回 None。

    state 为 capabilities.data.state 字符串（如 available / unavailable），缺失时为 ""。
    """
    url = "{}://{}:{}/v1/capabilities".format(scheme, host, port)
    try:
        request = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except Exception:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, dict) and data.get("service") == BKFIL_SERVICE_ID:
        return port, str(data.get("state") or "")
    return None


def discover_bkfil_port(
    scheme: str,
    host: str,
    *,
    timeout: float = PORT_PROBE_TIMEOUT,
) -> Optional[int]:
    """按契约 A + B 在端口段内发现 BKFIL 实际监听端口。

    并行探测端口段，优先返回 state=available 的最小端口；没有任何 available 时回退
    到响应端口里的最小者（让上层报出 factory_mode 等原因）；全部未命中返回 None。
    """
    candidates = range(PORT_SCAN_START, PORT_SCAN_START + PORT_SCAN_COUNT)
    hits = []  # [(port, state), ...]
    with ThreadPoolExecutor(max_workers=PORT_SCAN_COUNT) as executor:
        futures = {
            executor.submit(_probe_one, scheme, host, port, timeout): port
            for port in candidates
        }
        for future in as_completed(futures):
            result = future.result()
            if result is not None:
                hits.append(result)
    if not hits:
        return None
    available = [port for port, state in hits if state == "available"]
    if available:
        return min(available)
    return min(port for port, _ in hits)
