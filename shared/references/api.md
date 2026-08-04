# BKFIL 公共能力 API 规范

<!-- markdownlint-disable MD060 -->

> 新方案说明：本文是 BKFIL 公共能力 API 的当前协议规范。旧的 gateway lease / executor 协议文档已作废，不再作为 AI/tool 接入依据。
>
> 实现、测试和 Skill 接入时，以本文定义的高层任务 API 为准。
>
> 本文件是 `armino_skills` 仓库内 BKFIL 公共能力 API 的共享协议参考，供 `flash-armino-firmware`、`view-armino-log` 等 skill 共用；和同目录 `README.md` 配套使用。

本文档是 BKFIL 公共能力 API 的协议约束。BKFIL 是唯一资源仲裁者和执行托管者；AI/tool 只能调用本文档定义的高层能力 API，不得直接访问串口、自行启动 `bk_loader` 进程、拼接完整外部命令或依赖 BKFIL 内部实现细节。`raw_task.args` 是提交给 BKFIL 托管 `bk_loader` entrypoint 的参数数组。

默认监听端口段：`17631`–`17640`（起始端口 17631，连续 10 个）。BKFIL 启动时从 17631 升序尝试绑定，取第一个可用端口；监听地址为 `0.0.0.0`。

本机可通过 `http://127.0.0.1:<实际端口>` 访问；局域网机器通过 BKFIL 所在电脑的局域网 IP 访问，例如 `http://192.168.1.20:<实际端口>`。当前版本不提供 token 或账号认证，默认信任所在局域网，请仅在可信网络环境使用。

## 端口发现（契约 A）与身份校验（契约 B）

BKFIL AI 能力服务的端口不是固定单值，而是一条公开规律。寻址与身份是两件互不耦合的事：

- 契约 A（寻址规律）：BKFIL 监听在 `17631`–`17640` 中第一个可绑定的端口。外部 AI/tool 按 `17631` → `17640` 升序探测整个端口段。
- 契约 B（身份校验）：对候选端口 `GET /v1/capabilities`，若返回 `data.service == "bkfil_ai_capability"` 即确认该端口上的服务是 BKFIL（身份成立），再看 `data.state` 判断是否可用（`available` / `unavailable`）。
- 端口选取规则：升序探测端口段，取第一个 `service==bkfil_ai_capability` 且 `state==available` 的端口作为 BKFIL 地址。如果段内有身份匹配端口但全部 `state==unavailable`（例如工厂模式下服务仍监听、`service` 不变而 `state=unavailable`），回退到升序第一个身份匹配端口，以便向上层报告 `factory_mode` 等不可用原因；如果整个端口段都探不到身份匹配端口，则判定 BKFIL 不可达。
- 单实例约定：同一台机器正常只应运行一个 BKFIL。

## BKFIL_API_URL 配置

外部 AI/tool 必须配置 BKFIL API 的可访问主机地址；端口按契约 A 在 `17631`–`17640` 段内发现。建议统一使用环境变量：

```text
BKFIL_API_URL=http://<BKFIL所在电脑可被当前机器访问的IP>:<按契约A发现到的端口>
```

配置规则（下表端口列均为示例，实际端口以契约 A 发现结果为准）：

| 场景 | BKFIL 运行位置 | AI/tool 运行位置 | `BKFIL_API_URL` 示例 |
|---|---|---|---|
| 本机调用 | 当前电脑 | 当前电脑 | `http://127.0.0.1:17631` |
| 局域网远程调用 | 电脑 A | 同一局域网电脑 B | `http://192.168.1.20:17631` |
| Remote SSH 场景 | Windows 电脑 A | Linux 远程电脑 B | `http://电脑A局域网IP:17631` |

重要约束：

- `0.0.0.0` 只表示 BKFIL 服务端监听所有网卡，**不能作为外部 AI/tool 的访问地址**。
- 外部 AI/tool 必须把 `BKFIL_API_URL` 的主机配成自己能访问到的具体地址，例如 `127.0.0.1` 或 `192.168.x.x`；端口按契约 A 发现。
- `BKFIL_API_URL` 不要以 `/v1` 结尾；客户端自行拼接 `/v1/capabilities`、`/v1/files/upload`、`/v1/tasks/start` 等路径。
- 主机地址不提供自动发现：如果电脑 A 的局域网 IP 变化，外部 AI/tool 必须更新 `BKFIL_API_URL` 的主机部分；端口部分由契约 A 在端口段内发现。
- 局域网 / 远程场景，防火墙需放行整个 `17631`–`17640` 端口段，否则端口浮动后可能不可达或发现变慢。

外部工具启动前先按端口段发现并验证，优先取升序第一个 `service==bkfil_ai_capability` 且 `state==available` 的端口：

```shell
for p in $(seq 17631 17640); do
  body=$(curl -sf "http://<host>:$p/v1/capabilities") || continue
  echo "$body" | grep -q '"service":"bkfil_ai_capability"' || continue
  echo "$body" | grep -q '"state":"available"' || continue
  echo "BKFIL available at $p" && break
done
```

如果段内只探到 `service` 命中但 `state=unavailable`（例如工厂模式），应回退到升序第一个身份匹配端口，用于向上层报告 `factory_mode` 等不可用原因。如果整个端口段都探测不到身份匹配的 BKFIL，外部 AI/tool 必须报告 BKFIL API 不可达，不得尝试启动、重启或绕过 BKFIL。

## 协议范围

本文档规定：

- BKFIL 对外能力入口。
- 远程烧录前的固件上传。
- 任务创建、状态查询、事件推送和取消。
- 烧录任务的请求、日志、进度和结果。
- 串口日志任务的请求、日志事件和可选写入。
- 工厂模式、busy、参数错误、任务失败等错误处理。

当前代码已实现的任务类型为 `raw_task` 和 `serial_log`。`raw_task` 是 BKFIL 管理下的托管 `bk_loader` 能力入口，AI/tool 通过 `raw_task.args` 提交参数数组，可覆盖 `download`、`erase`、`read`、`inject_key` 等底层子命令；BKFIL 不维护子命令或参数 allowlist，参数合法性由 `bk_loader` 自己决定。结构化 `type=flash` 不再作为公共能力开放。

本文档不规定：

- BKFIL UI 如何编排业务。
- AI/tool 何时触发任务、是否重试、如何选择端口。
- BKFIL 内部串口仲裁细节。
- `bk_loader` 内部实现、stdout 原始格式、Dart/Python 内部类；`raw_task.args` 的合法性以当前 `bk_loader` CLI 为准。

## 设计原则

- BKFIL 统一解释外部意图，并决定是否执行。
- BKFIL 统一仲裁模式、端口、任务并发和资源占用。
- AI/tool 只提交高层意图，不管理串口锁、租约或内部占用状态。
- AI/tool 只连接已经运行中的 BKFIL 公共能力 API，不启动、拉起、重启或守护 BKFIL 主程序。
- BKFIL 内部必须使用统一串口仲裁入口处理共享/独占冲突；不得在单个 HTTP 接口、UI 入口或能力类型里各自实现冲突处理。
- BKFIL 必须维护统一串口会话时间线；同一端口上的 RX/TX 事实只记录一次，通过 `direction` 与 `source` 区分方向和来源。
- BKFIL 必须维护统一串口生命周期事实流；物理断开、底层写失败、波特率变化等事实只由内部串口服务产生，UI、AI/task、仲裁层只消费事实并翻译成本层语义。
- 所有能力都走统一任务生命周期，不为每个能力设计独立的创建、事件、状态和取消流程。
- BKFIL 对外推送的是解析后的任务事件，不承诺转发原始 stdout。
- 工厂模式下 AI 能力不可用，所有外部能力启动请求必须失败。
- 任务结束、失败或取消后，BKFIL 必须释放内部资源。
- AI API server 只是 AI/tool 的外部入口，绝不能成为 BKFIL 自身 UI 烧录、擦除、读取、注入密钥、串口日志等主功能的必经路径或硬依赖。
- AI API server 启动失败、端口占用、监听异常、请求处理异常或 WebSocket 异常，不得影响 BKFIL 自身 UI 主功能；BKFIL 主功能必须能在公共能力 API 不可用时继续运行。
- BKFIL UI 与 AI API 可以复用内部统一串口仲裁、串口服务和烧录链路，但 UI 不得反向调用 `/v1/*` HTTP 接口或依赖任务事件 WebSocket 才能完成自身操作。

## 对外能力

| 能力 | 接口 | 说明 |
|---|---|---|
| 能力查询 | `GET /v1/capabilities` | 查询 BKFIL 当前对 AI/tool 开放的能力 |
| 文件上传 | `POST /v1/files/upload` | 将远程固件上传到 BKFIL 本机缓存目录，返回 BKFIL 本机可访问的 `path` |
| 创建任务 | `POST /v1/tasks/start` | 创建烧录、串口日志等任务 |
| 日志写入 | `POST /v1/log/{task_id}/write` | 可选，通过 BKFIL 向日志会话写入 CLI/AT 命令 |
| 任务状态 | `GET /v1/tasks/{task_id}` | 查询任务状态 |
| 任务事件 | `WS /v1/tasks/{task_id}/events` | 订阅任务日志、进度、结果 |
| 取消任务 | `POST /v1/tasks/{task_id}/cancel` | 请求 BKFIL 取消任务 |

当前 `GET /v1/capabilities` 返回的能力键：

| 能力键 | 说明 | 当前状态 |
|---|---|---|
| `raw_task` | BKFIL 托管的 `bk_loader` 参数任务 | 已实现 |
| `serial_log` | 公共串口日志任务 | 已实现 |
| `task_events` | 任务事件 WebSocket | 已实现 |
| `file_upload` | `raw_task` 输入文件上传 | 已实现 |
| `file_download` | `raw_task` 输出 artifact 或 BKFIL 本机路径下载 | 已实现 |

以下旧接口不得作为 AI/tool 协议暴露，AI/tool 也不得调用：

- `/v1/status`
- `/v1/ports`
- `/v1/acquire`
- `/v1/heartbeat`
- `/v1/release`
- `/v1/state`
- `/v1/serial/stream`
- 串口占用快照

## 统一资源仲裁模型

本节约束 BKFIL 内部行为，不向 AI/tool 暴露可操作的锁、租约或端口快照。

BKFIL 内部串口任务按资源占用关系分为两类：

| 内部类别 | 对外表现 | 典型能力 | 规则 |
|---|---|---|---|
| 共享串口任务 | 普通任务 | `serial_log` | 可观察同一端口 RX/TX 时间线，必须响应统一仲裁挂起与恢复 |
| 独占串口任务 | 普通任务 | `raw_task` | 启动执行前必须经过统一仲裁入口 |

统一仲裁规则：

- BKFIL 任何需要独占串口的内部任务，在启动子进程、打开底层串口或进入执行阶段之前，必须先调用同一个内部串口仲裁入口。
- 统一仲裁入口负责判断当前模式、端口占用、共享/独占冲突、内部占用记录和串口服务释放。
- 当独占串口任务请求同一端口时，BKFIL 必须挂起该端口上已有的共享串口任务，并等待共享任务关闭串口句柄后，才允许独占任务继续。
- 当同一端口已有独占任务运行时，新的共享任务或独占任务必须失败，返回 `PORT_BUSY`；BKFIL 不得抢占独占任务。
- 共享任务被独占任务临时挂起时，不得进入最终态，必须推送 `task_suspended`，`reason` 应为 `exclusive_task_requested`；独占任务进入 `task_completed` / `task_failed` / `task_cancelled` 终态并释放资源后，BKFIL 必须尝试恢复共享任务，并推送 `task_resuming` / `task_resumed`。
- 这里的共享任务/观察者包括 BKFIL UI 串口日志 tab 和 AI/tool `serial_log` 任务。BKFIL UI 可把同一事实翻译为本地 tab 状态 `paused` / `resuming` / `open`，但不得脱离统一仲裁事件另写独占能力专属恢复逻辑。
- 如果共享任务恢复失败，恢复失败只影响该共享任务，必须推送 `task_failed`，错误码为 `SERIAL_LOG_RESUME_FAILED`；不得反向污染已完成的独占任务结果。
- 该中断规则不属于某个独占能力的专属逻辑；任何独占能力都必须复用同一仲裁入口。
- AI/tool 不得感知或操作 `shared` / `exclusive`；AI/tool 只通过任务开始、挂起、恢复、成功、失败、取消和错误码理解结果。

非串口数据通道，例如工厂模式下独立的 PLC/CTS 触发监听，如果不打开烧录数据端口、不承载 AI/tool 公共能力任务，可以不作为公共能力 API 的串口任务暴露；但一旦某个功能要占用烧录数据端口或对 AI/tool 提供能力，必须接入统一仲裁入口。

## 通用 HTTP 约定

除 `POST /v1/files/upload` 使用原始二进制 body 外，其他 `POST` 请求使用 JSON。

推荐请求格式：

```json
{
  "request_id": "req_20260702_0001",
  "params": {}
}
```

成功响应：

```json
{
  "ok": true,
  "data": {}
}
```

失败响应：

```json
{
  "ok": false,
  "error": {
    "code": "AI_CAPABILITY_UNAVAILABLE",
    "reason": "factory_mode",
    "message": "AI capability is unavailable in factory mode."
  }
}
```

客户端必须以 `ok` 判断成功或失败，不应只依赖 HTTP 状态码。

## 任务模型

BKFIL 对 AI/tool 暴露统一任务模型。当前已实现的 `raw_task` 和 `serial_log` 都通过同一个 `POST /v1/tasks/start` 创建；后续独占串口能力也应优先映射为托管 `raw_task`，不得另建独立生命周期。

### Task

```json
{
  "task_id": "task_1780000000000000_1",
  "type": "raw_task",
  "state": "running",
  "created_at": "2026-07-02T16:00:00.000",
  "updated_at": "2026-07-02T16:00:03.000",
  "port": "COM8",
  "summary": "raw_task download"
}
```

字段说明：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | string | 是 | BKFIL 生成的任务 ID |
| `type` | string | 是 | `raw_task`、`serial_log` 等 |
| `state` | string | 是 | `pending`、`running`、`suspended`、`resuming`、`completed`、`failed`、`cancelled` |
| `created_at` | string | 是 | ISO-8601 时间 |
| `updated_at` | string | 是 | ISO-8601 时间 |
| `port` | string | 否 | 任务关联端口 |
| `summary` | string | 否 | 任务摘要 |
| `result` | object | 否 | 成功结果 |
| `error` | object | 否 | 失败原因 |

### Task Event

任务事件统一通过 `WS /v1/tasks/{task_id}/events` 推送。

事件类型：

| 事件 | 说明 |
|---|---|
| `task_started` | 任务开始 |
| `task_suspended` | 任务被临时挂起；非终态，后续可能恢复 |
| `task_resuming` | 任务正在从挂起状态恢复；非终态 |
| `task_resumed` | 任务已恢复运行 |
| `task_log` | 任务日志 |
| `task_progress` | 任务进度 |
| `task_completed` | 任务成功完成 |
| `task_failed` | 任务失败 |
| `task_cancelled` | 任务取消 |
| `task_heartbeat` | 预留事件，当前实现未主动发送 |
| `baudrate_changed` | 串口日志任务关联端口的实际生效波特率发生变化 |
| `disconnected` | 串口日志任务关联端口物理断开或底层句柄失效 |

事件语义要求：

- 每个事件必须包含 `event_id`、`event_type`、`type`、`task_id`、`task_type`、`timestamp`、`terminal`。
- 关联串口任务必须包含 `port`。
- 状态迁移事件必须包含 `from_state`、`to_state`、`reason`；由另一个任务触发时必须包含 `caused_by_task_id`。
- BKFIL 内部事件发射器必须校验状态迁移事件字段，新增 runner 不得绕过统一事件构造入口直接手写 WebSocket 事件。
- runner 只能提供业务字段，不得覆盖 `event_id`、`type`、`event_type`、`task_id`、`task_type`、`terminal`、`timestamp` 等核心字段。
- 部分事件在核心字段之外会附带便利字段，客户端应容忍并可选消费：`task_started` 会附带 `task`（当前任务快照，等价于 `GET /v1/tasks/{task_id}` 的 `task` 对象）；`task_suspended` 会附带 `message`（面向人类的挂起说明文本）。这些附带字段不改变事件语义，客户端不得依赖其作为状态判断的唯一依据。
- 非状态迁移事件也必须有最小语义：`task_log` 至少包含 `message` 或 `text`，`task_progress` 至少包含 `progress` 或 `summary`，`baudrate_changed` 必须包含端口、旧/新波特率和解释文本，`disconnected` 必须包含端口、`reason` 和解释文本。
- `task_completed` 的 `reason` 表示完成来源，例如 `task_completed`、`process_exit_zero`。
- `task_failed` 的 `reason` 表示失败来源，例如 `task_failed`、`process_exit_non_zero`、`serial_port_disconnected`。
- `task_suspended` 表示任务临时挂起，后续由 BKFIL 尝试恢复；它不是终态。
- AI/tool 收到 `task_suspended` / `task_resuming` / `task_resumed` 时只能更新展示或状态提示，不得自行关闭串口、抢占端口、重新打开底层串口或改走外部工具。
- `task_cancelled` 表示任务被取消并进入终态，BKFIL 不会自动恢复。取消来源体现在 `reason`，除用户主动取消（`user_cancelled`）外，还包括：BKFIL 从研发模式切换到工厂模式时交接串口并终止所有进行中的公共能力任务（`bkfil_mode_switched_to_factory`），以及 `serial_log` 任务在无事件订阅者的空闲保护下被自动取消（`websocket_idle_timeout`）。
- `task_failed` 表示任务失败并进入终态，BKFIL 不会自动恢复。
- `completed`、`failed`、`cancelled` 是终态；`pending`、`running`、`suspended`、`resuming` 是非终态。

日志事件示例：

```json
{
  "event_id": "evt_1780000001000000_1",
  "type": "task_log",
  "event_type": "task_log",
  "task_id": "task_1780000000000000_1",
  "task_type": "serial_log",
  "port": "COM8",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:01.000",
  "level": "info",
  "message": "Connecting to COM8..."
}
```

串口日志接收事件示例：

```json
{
  "event_id": "evt_1780000001000000_2",
  "type": "task_log",
  "event_type": "task_log",
  "task_id": "task_1780000000000000_1",
  "task_type": "serial_log",
  "port": "COM8",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:01.000",
  "direction": "rx",
  "source": "device",
  "connection_id": "COM8-1780000000000000-1",
  "message": "boot ok\r\n",
  "text": "boot ok\r\n",
  "data_base64": "Ym9vdCBvaw0K",
  "bytes": 9
}
```

串口日志写入事件示例：

```json
{
  "event_id": "evt_1780000002000000_3",
  "type": "task_log",
  "event_type": "task_log",
  "task_id": "task_1780000000000000_1",
  "task_type": "serial_log",
  "port": "COM8",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:02.000",
  "direction": "tx",
  "source": "ai",
  "connection_id": "COM8-1780000000000000-1",
  "message": "help\r\n",
  "text": "help\r\n",
  "bytes": 6
}
```

`serial_log` 的串口日志事件字段要求。`raw_task` 的 `task_log` 来自 `bk_loader` 标准日志解析，至少包含 `message`，通常包含 `level`，不要求 `direction` / `source` / `bytes`。

串口日志事件字段要求：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `direction` | string | 是 | `rx` 或 `tx` |
| `source` | string | 是 | `rx` 固定为 `device`；`tx` 可为 `ai`、`bkfil_ui`、`bkfil_internal` |
| `connection_id` | string | 否 | 底层串口连接生命周期标识；同名端口重开后会变化 |
| `message` | string | 是 | BKFIL 解码后的文本 |
| `text` | string | 否 | 与 `message` 等价，供客户端直接展示 |
| `data_base64` | string | 否 | RX 原始字节；TX 可按需省略 |
| `bytes` | int | 是 | 字节数 |

串口生命周期状态事件公共字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `port` | string | 是 | 关联串口名 |
| `connection_id` | string | 否 | 底层串口连接生命周期标识；同名端口重开后必须变化 |
| `reason_code` | string | 否 | 机器可读原因码；用于测试、追溯和自动化判断 |
| `source` | string | 否 | 事实来源，例如 `serial_reader`、`serial_writer`、`serial_service` |
| `message` | string | 是 | 面向人类展示的解释文本；客户端不得仅依赖该字段判断状态 |

串口波特率变化事件示例：

```json
{
  "event_id": "evt_1780000003000000_4",
  "type": "baudrate_changed",
  "event_type": "baudrate_changed",
  "task_id": "task_1780000000000000_1",
  "task_type": "serial_log",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:03.000",
  "port": "COM8",
  "connection_id": "COM8-1780000000000000-1",
  "reason_code": "baudrate_changed",
  "source": "serial_service",
  "old_baudrate": 115200,
  "new_baudrate": 2000,
  "changed_by": "bkfil",
  "message": "COM8 baud rate was changed to 2000 by BKFIL."
}
```

说明：

- `baudrate_changed` 是 BKFIL 串口服务状态事件，不是设备 RX/TX 日志，不得当作 `task_log` 处理。
- `changed_by` 标明触发本次切换的观察者，当前可为 `ai` 或 `bkfil`。
- `connection_id` 标明本次底层串口连接生命周期；同名端口重插/重开后必须产生新的 `connection_id`。
- 事件出现后，该任务后续写入与日志观察均使用新的实际生效波特率。

串口断开事件示例：

```json
{
  "event_id": "evt_1780000004000000_5",
  "type": "disconnected",
  "event_type": "disconnected",
  "task_id": "task_1780000000000000_1",
  "task_type": "serial_log",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:04.000",
  "port": "COM8",
  "reason": "serial_port_disconnected",
  "connection_id": "COM8-1780000000000000-1",
  "reason_code": "stream_done",
  "source": "serial_reader",
  "message": "COM8 disconnected. Reopen the serial log task to continue."
}
```

说明：

- `disconnected` 是 BKFIL 串口服务状态事件，不是设备 RX/TX 日志，不得当作 `task_log` 处理。
- 当物理设备拔出、串口 reader 结束、底层写入失败或句柄失效时，BKFIL 必须通过统一串口服务广播该事件。
- `reason_code` 用于结构化解释断开原因；当前可为 `stream_done`、`stream_error`、`write_failed`、`port_closed`。
- `source` 用于标明事实来源；当前可为 `serial_reader`、`serial_writer`、`serial_service`。
- 同一个 `connection_id` 的 `disconnected` 只能广播一次；同名端口重新打开必须使用新的 `connection_id`。
- 收到 `disconnected` 后，关联 `serial_log` 任务必须失败结束；客户端如需继续观察或写入，应在设备重新插入后重新发起串口日志任务。
- BKFIL 不应在第一版中自动重连或自动重发命令，避免误发到重插后的其他设备。

可见性要求：

- 同一端口上的 BKFIL UI 写入、AI/tool 写入和设备回包必须进入同一条 BKFIL 串口会话时间线。
- BKFIL UI 与 AI/tool 观察到的串口任务事件必须来自同一事件源。
- 同一端口实际只有一个 effective baudrate；后加入的共享串口日志观察者如果请求不同波特率，BKFIL 会在动态切换成功后通过 `baudrate_changed` 告知所有已有观察者。
- 同一端口物理断开时，BKFIL 会通过 `disconnected` 告知所有已有观察者，并要求用户或客户端重新打开串口/任务。
- 展示层可以按 `source` 过滤显示，但底层协议不得拆成“AI 只看 AI 写入、BKFIL UI 只看 BKFIL 写入”的两套事实。

串口生命周期不变量：

- 串口生命周期事实只由 BKFIL 内部统一串口服务产生；UI、AI/task、仲裁层不得各自探测并生成并行事实。
- `close` / `cancel` / `interrupt` / `disconnect` / `release` 必须幂等，重复调用不得导致重复释放或重复终态事件。
- `disconnected` 后，旧连接不得继续写入；恢复必须由用户或客户端显式重新打开串口/任务。
- `connection_id` 是追踪同名端口不同连接生命周期的依据，事件日志和调试日志必须尽量保留该字段。
- `reason_code` 用于机器可读追溯；`message` 只用于展示，不作为状态判断依据。
- 事件消费者只能翻译事实，不得反向生成物理事实：UI 只改会话状态，AI API 只推任务事件/错误码，仲裁层只释放或拒绝资源。

进度事件示例：

```json
{
  "event_id": "evt_1780000002000000_6",
  "type": "task_progress",
  "event_type": "task_progress",
  "task_id": "task_1780000000000000_1",
  "task_type": "raw_task",
  "port": "COM8",
  "terminal": false,
  "timestamp": "2026-07-02T16:00:02.000",
  "name": "download",
  "stage_task_id": "stage_1",
  "progress": 6
}
```

说明：

- `progress` 为 `0` 到 `100` 的整数进度。
- `name`、`stage_task_id` 由 BKFIL 现有 loader 日志解析得到，AI/tool 可展示但不得反向依赖其内部含义。

完成事件示例：

```json
{
  "event_id": "evt_1780000020000000_7",
  "type": "task_completed",
  "event_type": "task_completed",
  "task_id": "task_1780000000000000_1",
  "task_type": "raw_task",
  "port": "COM8",
  "terminal": true,
  "timestamp": "2026-07-02T16:00:20.000",
  "from_state": "running",
  "to_state": "completed",
  "reason": "bk_loader_completed",
  "result": {
    "success": true
  }
}
```

失败事件示例：

```json
{
  "event_id": "evt_1780000020000000_8",
  "type": "task_failed",
  "event_type": "task_failed",
  "task_id": "task_1780000000000000_1",
  "task_type": "raw_task",
  "port": "COM8",
  "terminal": true,
  "timestamp": "2026-07-02T16:00:20.000",
  "from_state": "running",
  "to_state": "failed",
  "reason": "bk_loader_failed",
  "error": {
    "code": "RAW_TASK_FAILED",
    "message": "Download failed."
  }
}
```

## GET /v1/capabilities

查询 BKFIL 当前对 AI/tool 开放的公共能力。

响应示例：

```json
{
  "ok": true,
  "data": {
    "service": "bkfil_ai_capability",
    "state": "available",
    "unavailable_reason": null,
    "capabilities": {
      "raw_task": {
        "available": true
      },
      "serial_log": {
        "available": true
      },
      "task_events": {
        "available": true
      },
      "file_upload": {
        "available": true,
        "max_size": 104857600,
        "supported_purposes": ["raw_input"],
        "supports_sha256": false
      },
      "file_download": {
        "available": true
      }
    }
  }
}
```

工厂模式响应示例：

```json
{
  "ok": true,
  "data": {
    "service": "bkfil_ai_capability",
    "state": "unavailable",
    "unavailable_reason": "factory_mode",
    "capabilities": {
      "raw_task": {
        "available": false,
        "reason": "factory_mode"
      },
      "serial_log": {
        "available": false,
        "reason": "factory_mode"
      },
      "task_events": {
        "available": false,
        "reason": "factory_mode"
      },
      "file_upload": {
        "available": false,
        "max_size": 104857600,
        "supported_purposes": ["raw_input"],
        "supports_sha256": false,
        "reason": "factory_mode"
      },
      "file_download": {
        "available": false,
        "reason": "factory_mode"
      }
    }
  }
}
```

说明：

- `state=available` 表示 AI/tool 可以发起能力请求。
- `state=unavailable` 表示 AI/tool 不得发起能力请求。
- `file_upload` 用于将远程输入文件上传为 BKFIL 管理文件；上传成功后客户端可在 `raw_task.args` 中引用返回的 `path`，同时应优先记录 `file_id` 以便后续追溯。
- `file_upload.supported_purposes` 只声明可上传的 purpose（当前仅 `raw_input`）；`raw_task` 产生的输出 artifact 由 BKFIL 登记为 `raw_output`，仅用于下载，不是可上传的 purpose。
- `file_download` 用于下载 BKFIL 登记过的 upload（`raw_input`）/artifact（`raw_output`）文件，也支持直接传入 BKFIL 本机可访问的文件路径下载。
- `service` 字段固定为 `bkfil_ai_capability`，作为契约 B 的身份标识：外部在端口段内探测时，用它确认某端口上的服务确实是 BKFIL（区别于碰巧占用该端口的其它服务）。
- BKFIL 不通过该接口暴露串口占用状态。

## POST /v1/files/upload

将远程输入文件上传到 BKFIL 所在机器。BKFIL 保存到本机固定缓存目录，登记为 `raw_input` 文件，并返回 `file_id`、`path` 和 `download_url`。该接口只服务 `raw_task` 输入文件中转，不作为通用文件管理 API。

请求：

```http
POST /v1/files/upload?purpose=raw_input&name=all-app.bin
Content-Type: application/octet-stream
```

查询参数：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `purpose` | string | 是 | 当前只允许 `raw_input` |
| `name` | string | 否 | 原始文件名；BKFIL 会清洗文件名，未传时使用 `firmware.bin` |

请求 body：

| 内容 | 必填 | 说明 |
|---|---|---|
| 固件原始二进制内容 | 是 | 直接上传 bin 文件内容，不使用 JSON，不使用 multipart |

如果客户端不方便在 URL 中传 `name`，也可以使用请求头：

```http
X-BKFIL-Filename: all-app.bin
```

`name` 查询参数优先级高于 `X-BKFIL-Filename`。

curl 示例：

```shell
curl -X POST "http://192.168.1.20:17631/v1/files/upload?purpose=raw_input&name=all-app.bin" \
  -H "Content-Type: application/octet-stream" \
  --data-binary "@all-app.bin"
```

成功响应：

```json
{
  "ok": true,
  "data": {
    "name": "all-app.bin",
    "file_id": "file_1780000000000000_1",
    "purpose": "raw_input",
    "size": 1234567,
    "path": "D:\\BKFIL\\uploads\\fw_20260703_195200\\all-app.bin",
    "created_at": "2026-07-03T19:52:00.000",
    "download_url": "/v1/files/file_1780000000000000_1/download"
  }
}
```

响应字段 `created_at` 为 BKFIL 登记该文件的 ISO-8601 时间，供追溯使用；`download_url` 为 `/v1/files/{file_id}/download` 的相对路径。

要求：

- BKFIL 必须使用自己管理的固定上传目录，客户端不得指定保存目录。
- BKFIL 必须清洗文件名，防止路径穿越。
- BKFIL 必须限制单文件大小，当前上限为 `104857600` 字节。
- 上传请求必须使用 `Content-Type: application/octet-stream`，body 必须是固件原始二进制内容；当前版本不支持 `multipart/form-data`。
- `name` 参数如包含空格、中文或其他特殊字符，客户端必须按 URL query 规则编码；BKFIL 最终仍会清洗文件名。
- 上传成功后，AI/tool 可以把返回的 `path` 原样用于 `raw_task.args` 中的输入文件参数，不得自行猜测或拼接 BKFIL 本机上传路径。
- 当前版本不提供 `GET /v1/files`、删除、分片上传、上传进度、sha256 校验或 hash 去重；sha256 校验作为后续遗留增强项。

当前妥协与遗留项：

| 妥协项 | 当前行为 | 后续应补回 |
|---|---|---|
| 不使用 `multipart/form-data` | 上传接口使用 `application/octet-stream` 原始 body，文件名通过 query 或 `X-BKFIL-Filename` 传入 | 如后续需要兼容标准表单上传，再引入可靠 multipart parser 或成熟依赖 |
| 不做 sha256 校验 | `supports_sha256=false`，上传响应不返回 hash，也不校验客户端声明 | 补服务端 sha256 计算、请求校验、响应返回 hash，并新增 `SHA256_MISMATCH` 错误码 |
| 引入最小 `file_id` | 上传和 raw_task artifact 登记为 `file_id -> path`，同时支持按本机 `path` 直接下载 | 后续可补状态查询、过期清理和正在使用文件保护 |
| 不做文件管理 API | 没有 `GET /v1/files`、`DELETE /v1/files/{id}` | 补文件列表、状态查询、删除、过期清理和正在使用文件保护 |
| 不做上传进度/分片 | 单次请求直接上传完整固件，大小上限 `104857600` 字节 | 补分片上传、断点续传或上传进度事件 |
| 不做认证 | 当前默认信任可信局域网 | 如进入非可信网络或产品化发布，补 token 或等价认证机制 |

这些妥协只适用于当前初版远程烧录闭环；后续增强时应优先补回 `sha256`、文件生命周期管理和正在使用文件保护。

## GET /v1/files/{file_id}/download

下载 BKFIL 登记过的文件。该接口用于下载 `POST /v1/files/upload` 登记的输入文件，或 `raw_task` 产生并登记的输出 artifact。

请求：

```http
GET /v1/files/file_1780000000000000_1/download
```

成功响应：

```http
200 OK
Content-Type: application/octet-stream
Content-Disposition: attachment; filename="read-com8-0x0-0x1000.bin"

<binary bytes>
```

失败响应：

| 场景 | 错误码 |
|---|---|
| `file_id` 未登记 | `FILE_NOT_FOUND` |
| 文件已不存在 | `FILE_NOT_FOUND` |

## GET /v1/files/download?path={path}

按 BKFIL 本机路径直接下载文件。该接口用于 AI/tool 已经知道 BKFIL 本机输出路径的场景。例如 `read` 命令通常应使用 `-o C:/Users/xxx/Desktop/dump -f read.bin@0x0-0x1000`，`bk_loader` 会生成带地址、长度和时间戳的最终文件名；客户端拿到或推导出实际存在的最终路径后，可直接传入该路径下载。

请求：

```http
GET /v1/files/download?path=C%3A%2FUsers%2Fxxx%2FDesktop%2Fdump%2F26_07_06_212300%2Fread_0x0-0x1000_20260706212300.bin
```

成功响应：

- `Content-Type: application/octet-stream`
- body 为文件原始二进制内容

错误：

| 场景 | 错误码 |
|---|---|
| `path` 为空 | `INVALID_REQUEST` |
| 文件不存在或 BKFIL 无法访问 | `FILE_NOT_FOUND` |

说明：

- `path` 必须是 BKFIL 所在机器上的本机路径，不是 AI/tool 所在机器路径。
- 客户端必须按 URL query 规则编码 `path`，尤其是 Windows 盘符、反斜杠、空格和中文。
- 当前最小方案不提供文件列表、删除、目录浏览、分片下载或通用文件管理。

## POST /v1/tasks/start

创建 BKFIL 公共能力任务。AI/tool 只提交任务类型和高层参数；BKFIL 负责校验、仲裁、分发到内部能力、解析日志和推送事件。

raw_task 最小接入流程：

```text
1. 确认 BKFIL API 地址，例如 http://192.168.1.20:17631。
2. GET /v1/capabilities，确认 data.state=available，且 capabilities.raw_task.available=true。
3. 如果固件文件不在 BKFIL 本机，调用：
   POST /v1/files/upload?purpose=raw_input&name=all-app.bin
   Content-Type: application/octet-stream
   body: all-app.bin 原始二进制内容
4. 读取上传响应 data.path / data.file_id。
5. POST /v1/tasks/start，type=raw_task，raw_task.args 使用 bk_loader 参数数组。
6. 连接返回的 events_url，持续消费 task_log / task_progress / task_suspended / task_resumed 等事件，并等待 task_completed、task_failed 或 task_cancelled。
7. 对 `serial_log` 任务，收到 `task_suspended` / `task_resuming` / `task_resumed` 时继续保持事件订阅；这些事件不是失败或取消。
```

外部工具不得把远程机器路径直接放入 `raw_task.args`；输入文件应先通过 upload 转成 BKFIL 本机路径。输出文件只要写到 BKFIL 本机可访问路径，即可通过 `GET /v1/files/download?path=...` 直接下载；如果 `bk_loader` 输出了 formatter 可识别的 artifact 路径，也可以通过 `file_id` 下载。

raw_task 下载请求示例：

```json
{
  "request_id": "req_raw_001",
  "params": {
    "type": "raw_task",
    "raw_task": {
      "port": "COM8",
      "args": [
        "download",
        "-p",
        "COM8",
        "-b",
        "2000000",
        "--infile_json",
        "[{\"path\":\"D:\\\\BKFIL\\\\uploads\\\\fw_20260703_195200\\\\all-app.bin\",\"start\":\"0x11000\"}]",
        "--reboot"
      ]
    }
  }
}
```

串口日志请求示例：

```json
{
  "request_id": "req_log_001",
  "params": {
    "type": "serial_log",
    "serial_log": {
      "port": "COM8",
      "baudrate": 115200
    }
  }
}
```

通用参数：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `type` | string | 是 | 当前支持 `raw_task`、`serial_log`；未知类型返回 `CAPABILITY_NOT_SUPPORTED` |
| `raw_task` | object | 否 | `type=raw_task` 时必填 |
| `serial_log` | object | 否 | `type=serial_log` 时必填 |

`raw_task` 参数：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `port` | string | 是 | 串口名 |
| `args` | array | 是 | 传给 BKFIL-resolved `bk_loader` entrypoint 的参数数组；BKFIL 不解释参数语义，合法性由 `bk_loader` 决定 |

`raw_task` 行为边界：

- BKFIL 只通过自身 `Bridge` 解析和启动 BKFIL-resolved `bk_loader` entrypoint；`args` 永远作为该 entrypoint 的参数传入，不作为可执行入口解析。
- BKFIL 不维护 `bk_loader` 子命令 allowlist 或参数 allowlist，不判断 `args[0]` 是不是合法子命令，也不判断参数组合是否合法；这些全部交给 `bk_loader`。
- `raw_task.port` 只用于 BKFIL 内部 shared/exclusive 串口仲裁；AI/tool 必须自行保证它与 `args` 中实际传给 `bk_loader` 的端口一致。
- 输入文件建议先通过 `POST /v1/files/upload?purpose=raw_input` 上传，使用返回的 BKFIL 本机 `path` 组装 `args`。
- `read` 等输出型命令如果需要对外下载结果，客户端可以直接调用 `GET /v1/files/download?path=...` 下载 BKFIL 本机路径；如果 `bk_loader` 输出可被 formatter 识别的 artifact 路径，也可以通过 `task_completed.result.artifacts[].file_id` 调用 `GET /v1/files/{file_id}/download`。
- `raw_task.args` 的 `bk_loader` 子命令参数组装方式见 `flash-armino-firmware/references/raw-task-commands.md`。

`serial_log` 参数：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `port` | string | 是 | 串口名 |
| `baudrate` | int | 否 | 请求串口波特率；同一端口实际生效波特率可能因其他共享观察者后续请求而变化 |

成功响应：

```json
{
  "ok": true,
  "data": {
    "task_id": "task_1780000000000000_1",
    "events_url": "ws://192.168.1.20:17631/v1/tasks/task_1780000000000000_1/events"
  }
}
```

说明：

- `events_url` 必须按本次请求的 `Host` 生成，端口为本次请求到达的实际 API 服务端口（即契约 A 发现到的端口），不写死为某个固定值。
- `events_url` 不得使用串口名、串口号或任务关联端口作为 URL 端口。
- AI/tool 可以直接连接 `events_url`，也可以按 `task_id` 拼接同等路径；两者必须等价。

BKFIL 行为要求：

- 工厂模式必须拒绝，返回 `AI_CAPABILITY_UNAVAILABLE`，`reason=factory_mode`。
- `type` 必须由 BKFIL 识别；未知 `type` 返回 `CAPABILITY_NOT_SUPPORTED`。
- BKFIL 只校验公共 API 外层结构，例如 `type`、`raw_task.port` 和 `raw_task.args` 是否存在且类型正确；BKFIL 不解释 `raw_task.args` 的 `bk_loader` 参数语义。
- BKFIL 内部必须通过统一 capability registry 按 `type` 查找 runner；新增能力时注册 runner，不得在 HTTP 入口按能力类型继续堆叠分支业务。
- runner 不得直接依赖 `HttpResponse` 或 WebSocket 连接；runner 只返回统一启动/命令结果，HTTP API 负责把结果翻译为响应。
- 任务级命令必须通过 runner 的命令入口分发；HTTP 入口不得因为某个能力需要写入、暂停、继续等操作而继续新增能力专属业务分支。
- 端口 busy 或与 BKFIL 内部任务冲突时必须拒绝，返回 `PORT_BUSY`。
- 任何需要独占串口的任务在执行前必须经过 BKFIL 内部统一独占串口仲裁入口；该规则按资源占用模式生效，不按 flash / raw_task / read / erase 等业务目的区分。
- 独占串口任务如果与同端口公共 `serial_log` 等共享串口任务冲突，BKFIL 必须先挂起共享任务、等待串口句柄释放，再启动独占任务；独占任务进入终态并释放资源后，BKFIL 必须尝试恢复之前被挂起的共享任务。AI/tool 不需要也不得自行管理串口释放顺序。
- 统一独占串口仲裁入口必须负责确认 shared 任务释放底层串口句柄；必要时由该入口统一 force close 目标串口，具体 runner 或 UI 入口不得各自实现抢占细节。
- `type=raw_task` 时，BKFIL 必须复用 `Bridge` 作为 Dart 到 BKFIL-resolved `bk_loader` entrypoint 的唯一子进程出口，并复用现有 formatter 的标准日志解析能力。
- `type=raw_task` 时，如果内部进程正常退出且退出码为 `0`，即使未解析到内部结束标记，也必须推送 `task_completed` 作为兜底最终状态。
- `type=raw_task` 时，如果内部进程退出码非 `0`，且任务尚未进入最终态，必须推送 `task_failed`，错误码为 `RAW_TASK_FAILED`。
- `type=raw_task` 时，获取独占串口过程中若发生未预期异常（非端口冲突），必须推送 `task_failed`，错误码为 `INTERNAL_ERROR`、`reason=acquire_error`；只有真正的端口/任务冲突才返回 `PORT_BUSY`，避免客户端把内部异常当作 busy 反复轮询。
- `type=raw_task` 时，如果 formatter 从 `bk_loader` 标准日志中识别到输出文件路径，且该路径实际存在，BKFIL 必须登记为 artifact，并在 `task_completed.result.artifacts` 中返回 `file_id`、`name`、`purpose`、`size` 和 `download_url`。artifact 的 `purpose` 固定为 `raw_output`，区别于上传输入文件的 `raw_input`。
- `type=serial_log` 时，BKFIL 必须复用现有串口日志服务和解析/格式化逻辑。
- `type=serial_log` 时，BKFIL 必须将同一端口上的 RX/TX 统一推送为 `task_log` 事件，并用 `source` 标明写入来源。
- `type=serial_log` 时，如果同一端口已有共享日志且请求波特率不同，BKFIL 应优先动态切换已打开串口的实际生效波特率；切换成功后推送 `baudrate_changed`，切换失败时保持旧波特率并拒绝新请求。
- `type=serial_log` 时，如果底层串口服务广播 `disconnected`，BKFIL 必须推送 `disconnected` 事件，并以 `SERIAL_PORT_DISCONNECTED` 结束该任务；客户端必须重新创建任务才能继续观察或写入。
- BKFIL 推送给 AI/tool 的是统一任务事件，不承诺原样转发内部 stdout 或串口原始数据。
- 未在本文档列出的请求字段必须拒绝，不能静默接受或忽略。
- 任务结束、失败或取消后必须清理子进程和内部占用。

AI/tool 行为要求：

- 不得自行调用 `bk_loader`。
- 不得根据 BKFIL 内部实现拼接完整外部命令；只能通过 `raw_task.args` 提交参数数组。
- 必须通过任务事件判断进度和最终结果。
- 如果 `POST /v1/tasks/start` 失败，不得绕过 BKFIL 重试底层工具。

## POST /v1/log/{task_id}/write

向已启动的日志任务写入 CLI/AT 命令。该接口可选；如果能力类型本身不存在，应返回 `CAPABILITY_NOT_SUPPORTED`；如果任务类型存在但不支持写入命令，例如 `raw_task`，当前返回 `COMMAND_NOT_SUPPORTED`。

请求示例：

```json
{
  "request_id": "req_log_write_001",
  "params": {
    "text": "help\r\n"
  }
}
```

成功响应：

```json
{
  "ok": true,
  "data": {
    "task_id": "task_log_1780000000000000_1",
    "bytes_written": 6
  }
}
```

要求：

- BKFIL 必须确认 `task_id` 对应的是运行中的日志任务。
- BKFIL 必须基于统一串口生命周期事实判断日志任务是否仍可写，不得在写入接口内单独探测串口状态。
- 如果日志任务已因 `disconnected` 失败结束，写入必须失败；AI/tool 应重新发起 `serial_log` 任务，而不是继续写旧任务。
- AI/tool 不得通过其他接口直接写串口。
- 该接口只接受 `text` 字段，不接受原始串口 WebSocket 的 `data_base64` 写入格式。

## GET /v1/tasks/{task_id}

查询任务当前状态。

成功响应：

```json
{
  "ok": true,
  "data": {
    "task": {
      "task_id": "task_1780000000000000_1",
      "type": "raw_task",
      "state": "running",
      "created_at": "2026-07-02T16:00:00.000",
      "updated_at": "2026-07-02T16:00:03.000",
      "port": "COM8",
      "summary": "raw_task download"
    }
  }
}
```

失败响应：

- `TASK_NOT_FOUND`：任务不存在或已被清理。

## WS /v1/tasks/{task_id}/events

订阅任务事件。

连接规则：

- `task_id` 必须存在。
- 事件流只传递该任务的事件。
- 如果任务已完成，BKFIL 可以发送最终状态后关闭连接。
- WebSocket 断开一般不等于取消任务；但 `serial_log` 任务有下述空闲保护例外。
- AI/tool 如需取消任务，必须调用 `POST /v1/tasks/{task_id}/cancel`。

`serial_log` 事件订阅空闲保护：

- `serial_log` 任务把「是否仍有事件 WebSocket 订阅者」作为存活判据。任务启动后若一直没有订阅者，或所有订阅者断开后持续无人重新连接，BKFIL 会在约 5 秒无订阅者的宽限期后自动取消该任务，推送 `task_cancelled`，`reason=websocket_idle_timeout`。
- 因此 `serial_log` 客户端必须在创建任务后尽快连接 `WS /v1/tasks/{task_id}/events` 并保持连接；仅靠 `POST /v1/log/{task_id}/write` 而不保持事件订阅，会被判为空闲并取消。
- 该空闲保护只作用于 `serial_log`；`raw_task` 不因事件 WebSocket 断开而被取消。
- 收到 `websocket_idle_timeout` 取消后，如需继续观察或写入，客户端应重新发起 `serial_log` 任务并保持事件订阅。

## POST /v1/tasks/{task_id}/cancel

请求 BKFIL 取消任务。

请求示例：

```json
{
  "request_id": "req_cancel_001",
  "params": {
    "reason": "user_cancelled"
  }
}
```

成功响应：

```json
{
  "ok": true,
  "data": {
    "task_id": "task_1780000000000000_1",
    "cancel_requested": true
  }
}
```

要求：

- BKFIL 收到取消请求后应尽力取消任务。
- 如果任务已经完成，取消请求应返回成功但 `cancel_requested=false`。
- BKFIL 必须推送 `task_cancelled` 或最终 `task_completed` / `task_failed` 事件，让 AI/tool 得到最终状态；被独占任务临时挂起的共享任务应通过 `task_suspended` / `task_resuming` / `task_resumed` 表达非终态变化。

## 错误码

| 错误码 | HTTP | 含义 | AI/tool 处理 |
|---|---|---|---|
| `AI_CAPABILITY_UNAVAILABLE` | `503` | AI 能力不可用 | 停止当前请求，展示 `reason` |
| `CAPABILITY_NOT_SUPPORTED` | `404` | 能力未开放 | 不得自行推断替代接口 |
| `INVALID_REQUEST` | `400` | 参数错误 | 修正请求 |
| `INVALID_PORT` | `400` | 端口为空或格式非法 | 修正请求 |
| `FILE_NOT_FOUND` | `400`/`404` | BKFIL 无法访问文件、路径不存在或 `file_id` 不存在 | 提示用户检查文件路径 |
| `PORT_BUSY` | `409` | 端口或任务冲突 | 停止当前请求，等待用户重新触发 |
| `TASK_NOT_FOUND` | `404` | 任务不存在 | 停止查询或重新发起任务 |
| `TASK_NOT_RUNNING` | `409` | 任务已不处于运行态 | 停止写入或取消，重新查询任务状态 |
| `RAW_TASK_FAILED` | 事件/`500` | raw_task 失败 | 展示 BKFIL 返回原因 |
| `SERIAL_LOG_FAILED` | 事件/`500` | 日志任务失败 | 展示 BKFIL 返回原因 |
| `SERIAL_LOG_RESUME_FAILED` | 事件/`500` | 独占任务释放后，共享日志任务恢复失败 | 重新发起 `serial_log` |
| `SERIAL_PORT_DISCONNECTED` | 事件/`500` | 串口物理断开或底层句柄失效 | 提示用户重新插入设备并重新发起任务 |
| `COMMAND_NOT_SUPPORTED` | `404` | 任务类型存在，但不支持该任务级命令 | 停止该命令，不得推断替代接口 |
| `COMMAND_FAILED` | `4xx`/`5xx` | 任务级命令（如日志写入）执行失败的兜底错误码，当 runner 未返回更具体错误码时使用 | 展示 BKFIL 返回原因，必要时重新查询任务状态 |
| `TASK_START_FAILED` | `500` | runner 启动任务时发生未预期异常 | 记录并失败退出 |
| `INTERNAL_ERROR` | `500`/事件 | BKFIL 内部错误；也用于任务执行中获取独占串口等阶段发生的未预期异常 | 记录并失败退出，不得当作 `PORT_BUSY` 轮询重试 |

任务取消不作为上表的 `error.code` 返回：`POST /v1/tasks/{task_id}/cancel` 成功时返回 `ok=true`，任务最终取消结果通过 `task_cancelled` 事件（含 `reason`）表达，客户端应据事件而非某个 `error.code` 判断取消。

常见 `reason`：

| reason | 说明 |
|---|---|
| `factory_mode` | 工厂模式下 AI 能力不可用 |
| `coordinator_unavailable` | AI 能力协调器未启动或已停止 |
| `port_busy` | 端口忙 |
| `task_conflict` | 与现有任务冲突 |
| `invalid_file` | 文件路径不可用、文件不存在或上传文件不可用 |
| `unsupported_capability` | 当前版本未开放该能力 |
| `user_cancelled` | 用户或调用方取消 |
| `exclusive_task_requested` | 共享串口任务因同端口独占任务请求而临时挂起 |
| `exclusive_task_released` | 独占任务释放同端口后，共享串口任务开始恢复 |
| `acquire_error` | 任务在获取独占串口阶段发生未预期异常（`task_failed`，错误码 `INTERNAL_ERROR`） |
| `websocket_idle_timeout` | `serial_log` 任务在无事件 WebSocket 订阅者的宽限期后被自动取消（`task_cancelled`） |
| `bkfil_mode_switched_to_factory` | BKFIL 从研发模式切换到工厂模式，交接串口并终止所有进行中的公共能力任务（`task_cancelled`） |

## AI/tool 行为要求

AI/tool 必须遵守：

- 只调用本文档定义的公共能力 API。
- 只连接已经运行中的 BKFIL；如果配置的 BKFIL API 地址不可达，必须向上层报告 BKFIL 未运行或 API 不可用。
- 不得执行 BKFIL 可执行文件、`flutter run`、调试启动脚本、系统服务控制命令或其他用于启动/重启 BKFIL 的命令。
- 先调用 `GET /v1/capabilities` 判断能力是否可用。
- 如果输入文件位于远程机器而非 BKFIL 本机，必须先调用 `POST /v1/files/upload?purpose=raw_input&name=<file>`，以 `application/octet-stream` body 上传原始二进制内容，再在 `raw_task.args` 中使用返回的 BKFIL 本机路径。
- 通过 `POST /v1/tasks/start` 发起 `raw_task`、串口日志等任务。
- 通过 `WS /v1/tasks/{task_id}/events` 获取日志、进度和结果。
- 通过 `POST /v1/tasks/{task_id}/cancel` 请求取消。
- 收到 `AI_CAPABILITY_UNAVAILABLE` 时必须停止调用，不得绕过 BKFIL。
- 收到 `PORT_BUSY` 时不得轮询抢占。
- 不得自行调用 `bk_loader`、Dart/Python 内部接口、原始串口工具或外部烧录工具绕过 BKFIL。
- 不得依赖 BKFIL 内部状态机、内部串口占用记录或原始 stdout 格式；`raw_task.args` 的参数语义以 `bk_loader` CLI 为准。

## BKFIL 行为要求

BKFIL 必须遵守：

- BKFIL 主程序及其公共能力 API 的启动由用户、系统服务或部署流程负责，不由 AI/tool 负责。
- 只由 BKFIL 解释 AI/tool 请求。
- 只由 BKFIL 仲裁模式、端口、任务并发和内部资源。
- 工厂模式必须让 AI 能力不可用，并返回 `AI_CAPABILITY_UNAVAILABLE`、`reason=factory_mode`。
- BKFIL 内部 UI/业务代码必须直接调用 BKFIL 内部能力，不通过 HTTP/WebSocket 调自己。
- BKFIL 内部所有独占串口能力必须接入统一串口仲裁入口，不得在具体按钮、具体 HTTP 接口或具体任务类型中复制中断逻辑。
- BKFIL 内部所有共享串口能力必须响应统一仲裁入口发出的中断事件，并释放串口句柄。
- 烧录任务必须复用 BKFIL 现有烧录链路；除 `raw_task.args` 约定的 `bk_loader` 参数数组外，BKFIL-resolved entrypoint、子进程启动方式和内部实现细节不得外泄给 AI/tool。
- 日志任务必须复用 BKFIL 内部串口日志能力，串口打开、读取、写入和关闭都由 BKFIL 控制。
- 日志任务必须使用统一串口事件源；BKFIL UI 与 AI/tool 对同一端口的观察不得产生两套不一致时间线。
- BKFIL 推送给 AI/tool 的事件必须使用本文档定义的任务事件模型。
- BKFIL 不得因为 AI API 异常影响主功能。
- 任务结束、失败或取消后必须释放内部占用、关闭串口或子进程。

## 演进规则

新增能力时，必须遵守同一任务模型：

- 先定义能力接口。
- BKFIL 接收意图。
- BKFIL 自行校验和仲裁。
- 如果能力需要独占串口，必须接入统一串口仲裁入口；如果能力共享串口，必须响应统一仲裁中断。
- BKFIL 执行内部能力。
- BKFIL 推送任务事件。
- BKFIL 清理内部资源。
- 不得为新能力另建独立生命周期；新能力只能扩展 `type`、参数、事件字段和错误码。

未经本文档定义的能力，AI/tool 不得自行推断调用方式。
