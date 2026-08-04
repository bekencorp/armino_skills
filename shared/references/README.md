# BKFIL 公共能力 API 协议

> 新方案说明：本目录是 BKFIL 与 AI/tool 对接的当前方案。旧的 `docs/dev-notes/ai-capability/archive/old-gateway/` gateway / lease / executor 方案已作废，仅保留用于历史追溯。
>
> 后续 AI/tool 能力接入、烧录任务、串口日志任务和任务事件协议，应以本文档和 `api.md` 为准。
>
> 本文件是 `armino_skills` 仓库内 BKFIL 公共能力 API 的共享协议说明，供 `flash-armino-firmware`、`view-armino-log` 等 skill 共用；和同目录 `api.md` 配套使用。

本文档目录用于约束 BKFIL 与 AI/tool 的行为边界。BKFIL 是唯一资源仲裁者和执行托管者；AI/tool 只向 BKFIL 提交意图，不直接访问串口、不自行启动 `bk_loader` 进程、不调用 BKFIL 内部 Dart/Python 实现。`raw_task.args` 是提交给 BKFIL 托管 `bk_loader` entrypoint 的参数数组，不是外部进程命令行。

阅读顺序：

- 先读本文，确认总体边界和各方职责。
- 再读 `api.md`，按公共能力 API 实现 AI/tool 客户端或 BKFIL 服务端。
- `view-armino-log` 主要使用 `serial_log`、日志写入、任务状态、任务事件和取消接口。
- `flash-armino-firmware` 如需组装 `raw_task.args`，再读 `flash-armino-firmware/references/raw-task-commands.md`。
- 如果代码行为与本文档冲突，以本文档为协议目标，代码应按本文档调整。

## 核心原则

- BKFIL 对外只暴露公共能力 API，例如烧录、串口日志、任务状态、任务事件和取消任务。
- AI/tool 不申请串口租约，不查看串口占用快照，不管理 `shared/exclusive`，不直接打开串口。
- AI/tool 不启动、拉起、重启、守护 BKFIL 主程序或 BKFIL 调试进程；BKFIL 必须由用户、系统服务或部署流程预先启动。
- BKFIL 内部自行维护模式、端口、任务、串口占用和子进程状态。
- BKFIL 接收 AI/tool 意图后，负责校验、仲裁、执行、解析日志、推送事件和清理资源。
- BKFIL 内部必须使用统一串口仲裁入口处理端口共享/独占关系；不得在某个 HTTP 接口、某个 UI 按钮或某个能力类型里各自实现一套冲突处理。
- BKFIL 必须维护统一串口会话时间线；同一端口上的 RX/TX 事实只记录一次，并通过 `source` 标明来源。
- BKFIL 必须维护统一串口生命周期事实流；物理断开、底层写失败、波特率变化等事实只由内部串口服务产生，UI、AI/tool 任务和仲裁参与者只消费该事实流，不各自探测或猜测串口状态。
- 公共能力 API server 只是 AI/tool 的外部入口，绝不能成为 BKFIL 自身 UI 烧录、擦除、读取、注入密钥、串口日志等主功能的必经路径或硬依赖。
- 公共能力 API server 启动失败、端口占用、监听异常、请求处理异常或 WebSocket 异常，不得影响 BKFIL 自身 UI 主功能；BKFIL 主功能必须能在公共能力 API 不可用时继续运行。
- BKFIL UI 与 AI/tool 可以复用内部统一串口仲裁、串口服务和烧录链路，但 UI 不得反向调用 `/v1/*` HTTP 接口或依赖任务事件 WebSocket 才能完成自身操作。
- 工厂模式下 AI 能力不可用；AI/tool 请求必须得到明确的不可用错误。
- 所有外部能力都走统一任务模型，不为每个能力设计独立生命周期。
- 协议不规定业务编排，例如何时触发烧录、是否重试、如何选择端口、如何组织 UI 或自动化流程。

## 当前实现状态

当前已开放的公共能力：

|能力|对外任务类型 / 接口|状态|
|---|---|---|
|能力查询|`GET /v1/capabilities`|已实现|
|文件上传|`POST /v1/files/upload`|已实现，用于 `raw_task` 输入文件|
|文件下载|`GET /v1/files/{file_id}/download` / `GET /v1/files/download?path=...`|已实现，用于 upload/raw_task artifact 或 BKFIL 本机路径直下|
|raw 任务|`POST /v1/tasks/start`，`type=raw_task`|已实现|
|串口日志任务|`POST /v1/tasks/start`，`type=serial_log`|已实现|
|任务事件|`WS /v1/tasks/{task_id}/events`|已实现|
|日志写入|`POST /v1/log/{task_id}/write`|已实现，仅支持 `text`|
|任务状态 / 取消|`GET /v1/tasks/{task_id}` / `POST /v1/tasks/{task_id}/cancel`|已实现|

公共 API 职责划分：

- HTTP / WebSocket 层只负责协议适配、请求参数校验、任务创建入口和响应封装。
- 能力注册表按 `type` 查找对应能力实现，避免 API 入口按能力类型堆叠业务分支。
- 任务模型保存公共状态、结果和事件缓存，不暴露具体能力的串口连接或进程细节。
- 统一事件构造器负责保证 `event_id`、`event_type`、`task_id`、`terminal` 等字段一致。
- 统一串口仲裁入口负责 shared / exclusive 冲突处理、共享任务挂起和独占任务释放后的恢复。
- `raw_task` 能力只校验外层结构、申请独占执行权、托管执行并转发日志/进度/artifact；不解释 `bk_loader` 参数语义。
- `serial_log` 能力负责串口日志事件、挂起、恢复、写入和断开处理。

新增公共能力时，必须接入统一任务事件和资源仲裁接口；不得把 read / erase / inject key 的执行细节堆入 HTTP 入口，也不得让公共任务模型保存具体能力资源。HTTP API 只负责把能力实现返回的统一结果翻译成 HTTP 响应。

当前代码只接受 `type=raw_task` 和 `type=serial_log`。结构化 `type=flash` 不再作为公共能力开放；`download`、`erase`、`read`、`inject_key` 等底层能力通过 BKFIL 管理下的 `raw_task.args` 参数数组接入，参数合法性由 `bk_loader` 自己决定，并复用同一 `POST /v1/tasks/start` 任务模型和 BKFIL 内部统一串口仲裁入口。

## 各方职责

BKFIL 必须做到：

- 启动公共能力 API，监听地址 `0.0.0.0`，端口在 `17631`–`17640` 段内取第一个可用端口（契约 A）；本机可通过 `127.0.0.1:<实际端口>` 访问，局域网机器通过 BKFIL 所在电脑的局域网 IP 访问。`GET /v1/capabilities` 的 `service=bkfil_ai_capability` 作为身份标识（契约 B）。
- 当前版本不提供 token 或账号认证，默认信任所在局域网；只能在可信网络环境使用。
- 研发模式开放 AI 能力；工厂模式禁用 AI 能力。
- 接收外部请求后自行判断模式、参数、端口冲突、任务冲突和执行条件。
- 远程烧录时先接收固件上传，将文件保存到 BKFIL 本机固定缓存目录，并返回 BKFIL 本机可访问的 `path`。
- 通过统一任务入口接收外部意图，并根据 `type` 分发到 BKFIL 内部能力。
- 所有需要独占串口的内部任务，在启动子进程、打开底层串口或进入执行阶段之前，必须先经过 BKFIL 内部统一仲裁入口。
- 当独占串口任务与同端口共享串口任务冲突时，BKFIL 必须由统一仲裁入口挂起共享任务、等待串口句柄释放，再启动独占任务；独占任务进入终态并释放资源后必须尝试恢复之前被挂起的共享任务。
- 烧录时复用 BKFIL 现有烧录链路，例如 `Action` / `Bridge` / `bk_loader` / 现有 formatter。
- 串口日志时复用 BKFIL 现有串口日志服务和解析/格式化逻辑。
- BKFIL UI 与 AI/tool 通过同一串口事件源观察日志；展示层可过滤来源，但底层事件不得割裂。
- BKFIL UI、AI/tool 任务和内部仲裁只消费统一串口生命周期事件；不得在快捷指令、HTTP 接口、任务回调等局部入口各自实现“端口是否还可用”的判断。
- 将 BKFIL 解析后的日志、进度、结果以任务事件形式推送给 AI/tool。
- 任务结束、失败或取消后释放内部资源。
- AI API 异常不得影响 BKFIL 主功能；公共能力 API 不可用时，BKFIL 自身 UI 烧录和 UI 串口日志仍必须可用。

AI/tool 必须做到：

- 只调用 BKFIL 暴露的公共能力 API。
- 配置 `BKFIL_API_URL` 的主机为当前运行环境可访问的 BKFIL 地址（本机 `127.0.0.1`，局域网远程用 `<BKFIL电脑局域网IP>`），端口按契约 A 在 `17631`–`17640` 段内升序探测、取第一个 `service==bkfil_ai_capability` 且 `state==available` 的端口（若段内身份匹配但都 `unavailable`，回退到升序第一个身份匹配端口以便上报原因）；不得把 `0.0.0.0` 配为客户端访问地址。
- 只连接已经运行中的 BKFIL 公共能力 API；如果 API 不可达，必须向上层报告 BKFIL 未运行或不可用，不得自行启动 BKFIL。
- 通过 `GET /v1/capabilities` 判断能力是否可用。
- 远程输入文件不在 BKFIL 本机时，先通过 `POST /v1/files/upload?purpose=raw_input&name=<file>` 上传原始二进制内容，再在 `raw_task.args` 中使用返回的 BKFIL 本机路径。
- 通过 `POST /v1/tasks/start` 发起烧录、串口日志等任务意图。
- 通过 `WS /v1/tasks/{task_id}/events` 接收日志、进度和结果。
- 通过 `POST /v1/tasks/{task_id}/cancel` 请求取消任务。
- 收到不可用、busy、参数错误、任务失败等错误时停止当前动作，并把 BKFIL 返回的原因展示给上层。
- 不直接调用 `bk_loader`、Dart 内部服务、Python 内部脚本或外部烧录工具绕过 BKFIL。
- 不执行 `flutter run`、BKFIL 可执行文件、调试启动脚本或任何用于启动 BKFIL 的命令。

## AI 如何烧录

```text
按契约 A 发现端口（升序探测 17631-17640）
  -> 主机本机: 127.0.0.1
  -> 主机远程: <BKFIL电脑局域网IP>
  -> 逐端口 GET http://<主机>:<p>/v1/capabilities，取升序第一个 service==bkfil_ai_capability 且 state==available 的端口（都 unavailable 时回退第一个身份匹配端口报告原因）
  -> 组装 BKFIL_API_URL=http://<主机>:<发现端口>（不要用 0.0.0.0）
GET $BKFIL_API_URL/v1/capabilities
  -> 确认 raw_task 能力 available
可选 POST /v1/files/upload
  -> URL query 带 purpose=raw_input 和文件名
  -> Content-Type 使用 application/octet-stream
  -> body 直接发送固件原始二进制内容
  -> 远程固件上传到 BKFIL 本机
  -> 使用返回 path 作为 raw_task 输入参数
POST /v1/tasks/start
  -> type=raw_task
  -> params 提交仲裁端口和 bk_loader 参数数组
  -> BKFIL 返回 task_id
WS /v1/tasks/{task_id}/events
  -> 接收 task_log / task_progress / task_completed / task_failed
可选 POST /v1/tasks/{task_id}/cancel
```

BKFIL 内部流程：

```text
校验请求
  -> 判断当前模式和参数
  -> 如使用上传接口，固件已位于 BKFIL 本机缓存目录
  -> 进入统一独占串口仲裁入口获取执行权
  -> 如同端口存在共享日志任务，由 BKFIL 挂起并释放底层串口句柄
  -> 必要时由统一仲裁入口 force close 目标串口
  -> 原样转发 raw_task.args 给 Bridge 托管的 bk_loader entrypoint
  -> 调用现有 bk_loader 执行链路
  -> 复用现有日志/进度解析
  -> 推送任务事件
  -> 释放内部占用和子进程资源
```

## 统一串口仲裁模型

BKFIL 内部可以有共享串口任务和独占串口任务，但这些概念只用于 BKFIL 内部实现，不作为 AI/tool 协议暴露。

共享串口任务：

- 典型任务是 `serial_log`。
- 同一端口可以被 BKFIL UI 与 AI/tool 共同观察；物理串口只有一个实际生效波特率（effective baudrate）。
- 当后加入的共享观察者请求不同波特率时，BKFIL 内部串口服务优先动态切换已打开串口的波特率；切换成功后所有观察者继续使用同一串口时间线，已有观察者会收到波特率变化提示。
- 波特率切换失败时，旧观察者保持旧波特率继续工作，新请求失败；BKFIL 不会为了新请求强制关闭旧共享会话。
- 当物理串口拔出、reader 结束、底层写入失败或句柄失效时，BKFIL 内部串口服务必须广播 `disconnected` 状态事件；所有共享观察者必须停止继续写入，释放占用，并提示重新打开串口/任务。
- 共享任务必须响应 BKFIL 统一仲裁入口发出的中断事件，并关闭串口句柄、释放内部占用、推送 `task_suspended` 非终态事件；只有用户取消、物理断开或不可恢复错误才推送最终任务状态。
- BKFIL UI 的串口日志 tab 与 AI/tool 的 `serial_log` 任务都属于共享串口观察者；二者必须消费同一套仲裁中断与独占释放事件。独占任务完成并释放端口后，仍处于暂停态的共享观察者必须尝试恢复，不得只为某个独占能力单独实现恢复逻辑。

串口生命周期事实流：

- BKFIL 内部只维护一套串口生命周期事实流；所有 UI、AI/tool 任务、仲裁参与者只消费这套事实流，不各自猜测串口状态。
- 生命周期事件必须尽量携带 `connection_id`、`reason_code`、`source`、`timestamp` 和可展示的 `message`，确保同名端口重插/重开后仍可追溯。
- 事件类型保持少量稳定；原因差异优先放入 `reason_code`，避免为每个异常场景新增业务型事件。
- 事件消费者只能把事实翻译为本层语义：UI 翻译为会话状态和提示，AI API 翻译为任务事件和错误码，仲裁层翻译为资源释放或冲突处理；消费者不得反向修改事实来源。

独占串口任务：

- 独占是资源占用模式，不是业务类型。无论来源是 BKFIL UI、工厂烧录还是 AI/tool 的 `raw_task`，只要任务声明需要 exclusive 占用串口，就必须走同一套独占串口仲裁语义。
- 当前已接入的典型 AI 独占任务是 `raw_task`。它通过 BKFIL 托管的 `bk_loader` 参数数组覆盖下载、擦除、读取、注入密钥等需要独占端口的任务。
- 独占任务启动前必须先经过统一独占串口仲裁入口；不得直接启动 `bk_loader`、不得直接打开烧录端口、不得在具体入口自行判断并关闭日志任务。
- 独占任务与同端口共享任务冲突时，BKFIL 的统一仲裁入口必须先挂起共享任务并等待串口服务释放，再允许独占任务进入执行阶段；独占任务进入终态并释放资源后必须尝试恢复之前被挂起的共享任务，包括 BKFIL UI 日志 tab 和 AI/tool 日志任务。
- 独占仲裁入口必须负责 shared 挂起后的底层串口句柄释放确认；必要时统一调用 force close 释放目标串口，避免具体业务入口各自实现抢占细节。
- 如果同端口已有另一个独占任务运行，新的独占任务必须失败并返回 busy 类错误；不得抢占、不得轮询争抢。

AI/tool 只会看到高层结果：

- 启动任务成功，返回 `task_id` 和事件地址。
- 启动任务失败，返回明确错误码，例如 `PORT_BUSY`。
- 已运行的日志任务被独占任务临时挂起时，日志任务收到 `task_suspended`，原因使用 BKFIL 定义的公共 reason，例如 `exclusive_task_requested`；独占任务进入终态并释放资源后，日志任务收到 `task_resuming` / `task_resumed`。只有用户取消或不可恢复错误才进入 `task_cancelled` / `task_failed`。

## AI 如何看日志

```text
GET /v1/capabilities
  -> 确认 serial_log 能力 available
POST /v1/tasks/start
  -> type=serial_log
  -> params 提交端口、波特率
  -> BKFIL 返回 task_id
WS /v1/tasks/{task_id}/events
  -> 接收 task_log 事件，包含 direction/source
  -> 接收 baudrate_changed 状态事件，了解同端口实际生效波特率变化
  -> 接收 task_suspended / task_resuming / task_resumed，了解同端口独占任务导致的临时挂起与恢复
  -> 接收 disconnected 状态事件，了解端口已物理断开且任务需要重新打开
可选 POST /v1/log/{task_id}/write
  -> 通过 BKFIL 向当前日志会话写入 CLI/AT 命令
POST /v1/tasks/{task_id}/cancel
  -> 停止日志会话
```

BKFIL 内部流程：

```text
校验请求
  -> 判断当前模式和参数
  -> 进入统一串口仲裁入口获取共享观察权
  -> 使用 BKFIL 内部串口日志服务打开串口
  -> 如同端口共享日志已存在且波特率不同，由串口日志服务动态切换实际生效波特率并广播状态事件
  -> 如物理串口断开，由串口日志服务广播 disconnected，任务失败结束并释放资源
  -> 解析/格式化串口日志
  -> 推送任务事件
  -> 关闭日志会话并释放资源
```

串口日志波特率说明：

- `serial_log.baudrate` 表示请求波特率；同一端口实际只有一个 effective baudrate。
- 如果 BKFIL UI 与 AI/tool 先后以不同波特率观察同一端口，后加入者的请求波特率会在动态切换成功后成为 effective baudrate。
- BKFIL UI 会在日志窗口和保存文件中写入系统提示，例如 `SYS COM8 波特率已被 AI 切换为 2000`。
- AI/tool 会通过任务事件收到 `baudrate_changed`；该事件是 BKFIL 系统状态事件，不是设备 RX 日志。

串口物理断开说明：

- `disconnected` 表示端口物理拔出、底层 reader 结束、写入失败或句柄失效。
- 该事件由 BKFIL 内部统一串口服务发现和广播，BKFIL UI、AI/tool 串口日志任务、内部仲裁相关参与者都必须消费同一事实。
- 收到 `disconnected` 后，BKFIL 不自动重连、不自动重发命令；用户或 AI/tool 必须在设备重新插入后重新打开串口/任务，避免误发到错误设备。

串口生命周期不变量：

- 同一个底层 `connection_id` 的 `disconnected` 只能广播一次。
- 同名端口重插/重开必须产生新的 `connection_id`。
- 断开后的旧连接不可继续写入。
- `close`、`cancel`、`interrupt`、`disconnect`、`release` 必须幂等。
- 健康会话重复打开只切换到已有 Tab；物理断开或不可恢复错误后的会话由用户显式重新打开。被独占任务临时挂起的共享观察者由 BKFIL 在独占释放后自动尝试恢复。
- `reason_code` 用于机器可读追溯，`message` 用于展示；测试和上层自动化不得依赖 `message` 反推状态。

## 对外不暴露的内容

以下内容属于 BKFIL 内部实现，不进入 AI/tool 协议：

- 串口占用快照。
- `shared` / `exclusive` 的内部仲裁细节。
- 外部租约、heartbeat、release 串口租约协议。
- `bk_loader` 内部实现细节；`raw_task.args` 的合法性以当前 `bk_loader` CLI 为准。
- BKFIL Dart/Python 内部类和调用链。
- 子进程 stdout 原始格式。
- 上传文件的管理 API、删除 API、分片上传和上传进度。

## 串口日志可见性

- 同一端口上的 BKFIL UI 写入、AI/tool 写入和设备回包都属于同一条 BKFIL 串口会话时间线。
- TX 事件必须带 `source`，例如 `ai`、`bkfil_ui`、`bkfil_internal`。
- RX 事件表示设备输出，`source=device`。
- 波特率变化属于 BKFIL 系统状态事件，通过 `baudrate_changed` 表示，不属于 RX/TX 设备日志。
- 物理断开属于 BKFIL 系统状态事件，通过 `disconnected` 表示，不属于 RX/TX 设备日志。
- BKFIL UI 与 AI/tool 都可以观察同一任务公开的 RX/TX 事件；是否隐藏某些来源只能作为展示层过滤，不能在底层拆成两套事实。

## 当前组成

本目录为 `armino_skills` 仓库内共享协议参考，使用时不需要访问仓库外的其它工程目录：

- 协议入口：`README.md`
- API 规范：`api.md`
- raw_task / bk_loader 指令手册：`flash-armino-firmware/references/raw-task-commands.md`（仅烧录 skill 需要）

## 当前妥协与后续补回

当前远程固件上传能力为初版闭环方案，刻意保持简单：

- 上传接口使用 `application/octet-stream` 原始 body，不支持 `multipart/form-data`；后续如需标准表单上传，应补可靠 multipart parser 或成熟依赖。
- 当前不做 sha256 计算和校验，`file_upload.supports_sha256=false`；后续应补服务端 hash 计算、客户端 hash 校验和 `SHA256_MISMATCH` 错误码。
- 当前上传成功后返回 BKFIL 本机 `path`、`file_id` 和 `download_url`；`raw_task` 可使用返回 path 作为输入，输出文件既可通过 `GET /v1/files/download?path=...` 按本机路径直接下载，也可在登记为 artifact 后通过 `file_id` 下载。
- 当前不开放文件列表、文件查询、删除、上传进度、分片上传、hash 去重；后续应补文件生命周期管理和正在使用文件保护。
- 当前不引入 token、账号或权限系统，默认信任可信局域网；后续若进入非可信网络或产品化发布，应补认证。

这些是明确遗留项，不代表长期最终形态。当前版本目标只是不依赖 SMB/scp/路径映射，先打通远程编译产物上传并烧录的最小链路。

## 非目标

- 不开放原始串口 WebSocket 给 AI/tool。
- 不让 AI/tool 管理串口锁或租约。
- 不规定上层业务如何编排能力调用。
- 不引入独立 gateway 进程。
- 不在当前版本引入 token、账号、角色或权限系统。
- 不把上传能力做成通用文件管理系统；上传接口仅用于远程烧录前的固件中转。
- 不约束未接入本协议的独立外部工具；凡以 AI/tool 身份接入 BKFIL 公共能力 API，必须遵守本文档，不得绕过 BKFIL。
