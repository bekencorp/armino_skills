---
name: flash-armino-firmware
description: >-
  通过 BKFIL 公共能力 API 发起 ARMINO 固件烧录任务。AI/tool 上传固件后提交
  raw_task 参数数组，由 BKFIL 负责接收固件、统一独占串口仲裁、调用托管
  bk_loader、解析日志/进度并推送任务事件。
  目标芯片由 armino_ai_coding.env 的 CHIP 字段或 --chip 参数决定（默认 bk7258）。
  当用户提到"烧录固件"、"烧录 bk7258/bk7259"、"下载固件"、"flash firmware"、
  "烧录到板子"时使用。
license: Apache-2.0
---

# ARMINO 固件烧录

本 Skill 是 BKFIL 公共能力 API 客户端，只提交协议定义的 `raw_task` 任务，不直接访问串口或内部执行链路，也不启动、拉起、重启或守护 BKFIL 主程序。
协议说明存放在仓库 `shared/references/`，`raw_task.args` 组装规则存放在本 skill 的 `references/raw-task-commands.md`；均属于 `armino_skills` 仓库，不得依赖仓库外的 BKFIL 源码或其它工程目录。

## 面向客户的沟通

面向不懂内部实现的最终客户，执行命令 / 开面板 / 报结果时：

1. **先解释再动作**：开面板或跑脚本前，一句话说清「做什么、为什么、需要你做什么」。
2. **少追问**：能自动发现或用配置面板补齐的（串口、路径）不逐项文字追问；需客户定夺的（芯片 / 方案 / 工程 / TAG）用带说明的选项一次问清。
3. **不外抛原始输出**：`SCAN_xxx:`、`NEXT_ACTION_CMD:`、`DETAILS:{...}` 等仅供 AI 判断，对客户只讲结论和下一步，不贴原始日志 / 命令 / JSON。
4. **报错说人话**：说清「哪一步、为什么、怎么办」，把 `PORT_BUSY`、`FLASH_FAILED` 等错误码翻成人话并给可操作指引。

## 执行流程（必须按序，勿跳步）

1. **先 `scan`**：任何烧录动作前先跑一次 `--action scan`。它会一次性体检本地配置（串口 / 模式 / 远程主机 / 固件）并在最后检查 BKFIL 连通性，即使 BKFIL 未启动也会先把本地缺口列全。
2. **看脚本输出的 `NEXT_ACTION_CMD`**：脚本发现配置缺失或不可达时，会打印一行现成的开面板命令（`NEXT_ACTION_CMD:`）。**先用一句话向客户说明"接下来打开配置面板填 XX（如串口），因为烧录需要知道 XX"，再照抄执行该命令打开面板**——用面板做结构化输入，而不是用文字逐项追问"本机还是远程 / 串口是多少"。
3. **面板保存后重新读取配置并重试**：`--oneshot` 保存退出码 0、取消退出码 2；保存后重跑 `scan`，通过后再 `download`。
4. **仅当脚本明确提示 BKFIL 不可达且非配置问题时**，才提示用户"启动本机/远程 BKFIL（≥4.1.3）"。Skill 不自行拉起 BKFIL。

> 关键原则：优先让**脚本输出**驱动下一步（`NEXT_ACTION` / `NEXT_ACTION_CMD` / `SCAN_CONFIG_INCOMPLETE`），而不是靠 AI 自行推断。缺配置时优先开面板（用面板收集参数，不逐项文字追问）；但**开面板前先用一句人话说明要配什么、为什么**，别把这些 `SCAN_/NEXT_ACTION_` 原始信号直接甩给客户。

## 协议参考

使用 `raw-task` / `raw` 模式前，应先读取仓库共享协议参考，确认公共 API 边界和 `raw_task.args` 组装方式：

1. `../shared/references/README.md`：总体边界和职责。
2. `../shared/references/api.md`：公共 API、任务模型、事件、文件上传/下载和错误处理。
3. `references/raw-task-commands.md`：`raw_task.args` 的 `bk_loader` 子命令参数组装方式。
4. `api.md` 约束公共 API 边界；`raw-task-commands.md` 只用于组装传给 BKFIL 托管 `bk_loader` 的参数数组。

> **前置条件**：需 **BKFIL ≥ 4.1.3**（下载地址：<https://dl.bekencorp.com/tools/bkfil/v4>）。Skill 不自行拉起 BKFIL。

协议流程：

```text
GET /v1/capabilities
POST /v1/files/upload?purpose=raw_input&name=<file>   # 输入文件型任务按需使用
POST /v1/tasks/start type=raw_task, raw_task.args=[...]
WS /v1/tasks/{task_id}/events
可选 GET /v1/files/{file_id}/download 或 GET /v1/files/download?path=...
可选 POST /v1/tasks/{task_id}/cancel
```

## 功能点

- `scan`：检查 BKFIL 公共能力 API、`raw_task` / `task_events` / `file_upload` / `file_download` 能力、默认固件路径和本地配置。
- `download`：先上传固件到 BKFIL 本机缓存目录，再创建 `type=raw_task` 烧录任务，组装 `bk_loader download` 参数，并订阅任务事件直到完成或失败。`raw_task download` 是同端口 exclusive 任务，串口抢占、shared 日志挂起、句柄释放/必要时 force close、完成后恢复共享任务都由 BKFIL 统一仲裁入口处理。
- `raw-task` / `raw`：通用 `raw_task.args` 入口。AI/tool 可按 `raw-task-commands.md` 组装 `read`、`erase`、`tools getbus`、`inject_key` 等参数数组，由 BKFIL 托管 `bk_loader` 执行；脚本只负责配置、能力检查、端口一致性校验、任务启动和事件订阅，不解释各子命令语义。

## 本地 / 远程两种模式（`BKFIL_MODE`）

BKFIL 连接配置与日志 skill 共用，由配置面板 `bkfil` 分组管理。脚本内部推导 BKFIL API 主机；服务端口在 `17631`–`17640` 段内**并行探测**（身份用 `service==bkfil_ai_capability` 判定），**优先取 `state=available` 的最小端口**——段内可能同时有多个 BKFIL 实例（如低端口处于工厂模式、其余正常），须跳过工厂模式实例连到可用实例；仅当无任何可用实例时才回退到响应端口的最小者，让上层报出 `factory_mode` 等原因。端口发现逻辑由仓库内 `shared/scripts/bkfil_discovery.py` 统一实现，烧录 / 日志 / 配置面板三者共用：

| 模式 | 用户配置 | 脚本内部 API 地址 |
| --- | --- | --- |
| `local`（默认） | `BKFIL_PORT` | `http://127.0.0.1:<在 17631-17640 段内发现的端口>` |
| `remote` | `BKFIL_REMOTE_HOST` + `BKFIL_PORT` | `http://<BKFIL_REMOTE_HOST>:<在 17631-17640 段内发现的端口>` |

脚本会把本地 `all-app.bin` 通过 `POST /v1/files/upload?purpose=raw_input&name=all-app.bin` 上传给 BKFIL，使用 BKFIL 返回的本机 `path` 组装 `raw_task.args` 发起烧录。

## 配置字段

| 字段 | 说明 | 默认值 |
| --- | --- | --- |
| `BKFIL_MODE` | BKFIL 连接模式 `local` / `remote`（与日志共用） | 未设置时视为 `local` |
| `BKFIL_REMOTE_HOST` | 远程 BKFIL 主机 IP/主机名（仅 remote） | 空 |
| `BKFIL_PORT` | BKFIL 所在机器上的串口（烧录与日志共用） | 空 |
| `CHIP` | 目标芯片 | `bk7258` |
| `SOLUTION_DIR` | 方案目录名 | 无 |
| `CURRENT_PROJECT` | 当前工程名 | 无 |
| `FLASH_BAUDRATE` | 下载波特率 | `1500000` |
| `FLASH_RESET_BAUDRATE` | 复位波特率 | `115200` |
| `FLASH_START_ADDR` | 文件起始地址 | `0x00000000` |
| `FLASH_ERASE` | 擦除策略；`none` 映射为 `--pre_erase 0`，`auto`/`bin` 映射为 `--pre_erase 1`，`all` 额外映射为 `-c` | `auto` |
| `FLASH_REBOOT` | 烧录后是否重启 | `true` |

默认固件路径：

```text
<SOLUTION_DIR>/projects/<CURRENT_PROJECT>/build/<CHIP>/<CURRENT_PROJECT>/package/all-app.bin
```

## 配置缺失时：优先打开配置面板并回填

当 `armino_ai_coding.env` 缺少必要字段，优先运行配置面板；保存后重新读取配置并重试。`scan` 与各配置类错误会直接在输出里打印现成命令行 `NEXT_ACTION_CMD:`，照抄执行即可；等价的手写形式：

```bash
python3 "<SKILL_DIR>/../open-armino-config/open_config.py" --workspace <工作空间根> --focus bkfil --oneshot
```

常见缺失场景：

- `BKFIL_PORT` 为空：未指定 BKFIL 所在机器上的串口。
- `MISSING_REMOTE_CONFIG`（remote 模式缺 `BKFIL_REMOTE_HOST`）：打开配置面板 `bkfil` 分组填写远程主机。
- BKFIL 不可达：BKFIL 未启动、地址错误或 Windows 防火墙未放行端口段 `17631`–`17640`。

CLI 传参（`--mode` / `--remote-host` / `--port` / `--baudrate` 等）同样会经脚本回填对应字段。

## 使用方式

> 脚本按 `--workspace` > `WORKSPACE_DIR` > 向上查找 `armino_ai_coding.env` > `cwd` 的顺序定位工作空间根。Agent 默认传 `--workspace <工作空间根>`。（`<SKILL_DIR>` 为本 skill 目录）

```bash
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --workspace <工作空间根> --action scan

# 本机 BKFIL 烧录（BKFIL_MODE=local 或留空）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --workspace <工作空间根> --action download --port COM8

# 局域网远程 BKFIL 烧录（回写 BKFIL_MODE=remote、BKFIL_REMOTE_HOST）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --workspace <工作空间根> --action download --remote-host 192.168.1.20 --port COM8

# 通用 raw_task：读取 0x0-0x100 flash 区域（输出路径必须是 BKFIL 所在机器可访问的本机路径）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --workspace <工作空间根> --action raw-task --port COM8 \
  --raw-args-json '["read","-p","COM8","-o","D:/dump","-f","read-com8.bin@0x0-0x100"]'

# 也可把 raw args 放在 --raw-args 后，每个 option/value 独立传入
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --workspace <工作空间根> --action raw-task --port COM8 \
  --raw-args read -p COM8 -o D:/dump -f read-com8.bin@0x0-0x100
```

## 参数速查

| 参数 | 说明 |
| --- | --- |
| `--action` | `scan` / `download` / `raw-task` / `raw` |
| `--workspace` | 工作空间根目录（优先级最高；未传时依次查 `WORKSPACE_DIR`、向上查找 env、cwd） |
| `--chip` | 目标芯片，并写回 `CHIP` |
| `--mode` | BKFIL 连接模式 `local` / `remote`，并写回 `BKFIL_MODE` |
| `--remote-host` | 远程 BKFIL 主机，并写回 `BKFIL_MODE=remote` 与 `BKFIL_REMOTE_HOST` |
| `--port` | 串口，并写回 `BKFIL_PORT` |
| `--baudrate` | 下载波特率，并写回 `FLASH_BAUDRATE` |
| `--reset-baudrate` | 复位波特率，并写回 `FLASH_RESET_BAUDRATE` |
| `--bin` | download 使用的固件路径 |
| `--start-addr` | 文件起始地址，并写回 `FLASH_START_ADDR` |
| `--erase` | 擦除策略，并写回 `FLASH_ERASE` |
| `--reboot` / `--no-reboot` | 烧录后是否重启，并写回 `FLASH_REBOOT` |
| `--raw-args-json` | JSON 字符串数组，作为 `raw_task.args` 原样提交给 BKFIL 托管的 `bk_loader` |
| `--raw-args` | `--raw-args` 后面的剩余参数作为 `raw_task.args`；不要包含 `python`、`bk_loader.py` 或可执行文件路径 |

## 错误处理

- 无法连接 BKFIL 或 `state=unavailable` 时停止，并输出 `HINT:` 行（含 BKFIL 下载地址 <https://dl.bekencorp.com/tools/bkfil/v4>）：
  - **local 模式**：让用户确认**本机 BKFIL 已启动**（≥ 4.1.3）。
  - **remote 模式**：让用户确认**远程机器上的 BKFIL 已启动**、`BKFIL_REMOTE_HOST` 正确、端口段 17631-17640 可达。
  - Skill 不会自行启动 BKFIL。
- `raw_task`、`task_events`、`file_upload` 或 `file_download` 能力不可用时停止。`download` 需要 `file_upload`；输出型 `raw-task` 的读取产物可通过 BKFIL 返回的 artifact / `download_url`，或 `GET /v1/files/download?path=...` 取回。
- 固件上传失败时停止；不得改用 SMB/scp/路径映射绕过 BKFIL 上传接口。
- 通用 `raw-task` 模式只接受 `raw_task.args` 参数数组，不允许把 `python`、`bk_loader.py`、`bk_loader.exe` 当作参数开头；`raw_task.port` 必须与 `args` 中 `-p` / `--portnum` 一致。
- `PORT_BUSY`、`FILE_NOT_FOUND`、`FLASH_FAILED` 等错误原样展示给用户。
- 如果同端口已有公共日志任务、BKFIL UI 日志 tab 或其他共享串口观察者，由 BKFIL 的统一独占串口仲裁入口临时挂起并释放串口句柄；必要时该入口会 force close 目标串口，flash 任务完成并释放独占占用后，BKFIL 会尝试恢复仍处于暂停态的共享观察者。AI/tool 不自行管理串口释放顺序，不调用任何租约、端口快照、串口关闭或 force close 接口。
- 如果 BKFIL 返回 `PORT_BUSY`，表示同端口已有不可抢占的独占任务；skill 必须停止并展示错误，不轮询抢占、不改走底层工具。
- 事件订阅优先按推导出的 API 地址 + `task_id` 拼接 `WS /v1/tasks/{task_id}/events`，返回的 `events_url` 仅作为等价备选。
- 如果事件流关闭但未收到最终事件，会查询 `GET /v1/tasks/{task_id}`；任务仍 `running` / `pending` 时重连事件流，最终态按 `completed` / `failed` / `cancelled` 处理。
- 不调用未在 `../shared/references/api.md` 定义的旧接口。
- 不调用任何 BKFIL 内部实现，不启动本地 `bk_loader`，不自行打开串口；`bk_loader` 只能由 BKFIL 托管 raw_task 启动。
