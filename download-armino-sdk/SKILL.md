---
name: download-armino-sdk
description: >-
  下载 ARMINO SDK 源码（bk_avdk_smp），支持 BK7258 / BK7259 等芯片。根据网络可达性
  自动在 Gitee/GitHub/GitLab 之间选择下载源（Gitee > GitHub > GitLab），按目标芯片
  只展示对应 TAG 前缀的版本，支持指定下载目录，并把芯片/下载源/TAG/路径
  回写到 armino_ai_coding.env。当用户提到"下载 sdk"、"下载 bk7258/bk7259 sdk"、"clone sdk"、
  "获取 sdk 源码"、"切换 sdk 版本"、"更新 sdk"、"拉取 bk_avdk_smp"时使用。
license: Apache-2.0
---

# 下载 ARMINO SDK（bk7258 / bk7259）

BK7258 与 BK7259 共用同一个 `bk_avdk_smp` 仓库，仅 **TAG 前缀不同**。脚本按
`armino_ai_coding.env` 中的 `CHIP` 字段（或 `--chip` 参数）选择对应芯片的 TAG 体系。

## 面向客户的沟通

面向不懂内部实现的最终客户，执行命令 / 询问选择 / 报结果时：

1. **先解释再动作**：跑脚本前，一句话说清「做什么、为什么、需要你做什么」。
2. **少追问**：能自动探测/推断的（可达下载源、协议）不追问；需客户定夺的（芯片 / TAG / 下载目录 / 是否覆盖）用带说明的选项一次问清。
3. **不外抛原始输出**：`SOURCE_AVAILABLE:`、`TAG:` 等仅供 AI 判断，对客户只讲结论和下一步（结尾的下载完成边框块可原样转给客户）。
4. **报错说人话**：说清「哪一步、为什么、怎么办」，把网络 / 凭证 / git 等错误翻成人话并给可操作指引。

## 芯片 TAG 前缀（重要）

| 芯片 | TAG 前缀 |
|------|----------|
| bk7258 | `release/v3.1.1.` |
| bk7259 | `release/v4.0.1.` |

- BK7258 与 BK7259 共用同一个 `bk_avdk_smp` 仓库，靠 TAG 主版本前缀区分：目标芯片的 TAG **必须以其对应前缀开头**，其他 TAG 属于别的芯片，脚本会自动过滤，**绝不展示给用户**。

## 仓库地址

三个源同时支持 HTTPS 和 SSH 两种协议，脚本会**先尝试 HTTPS、失败后回退到 SSH**：

| 优先级 | 来源   | HTTPS | SSH |
|--------|--------|-------|-----|
| 1      | Gitee  | `https://gitee.com/bekencorp/bk_avdk_smp` | `git@gitee.com:bekencorp/bk_avdk_smp.git` |
| 2      | GitHub | `https://github.com/bekencorp/bk_avdk_smp` | `git@github.com:bekencorp/bk_avdk_smp.git` |
| 3      | GitLab | `https://gitlab.bekencorp.com/armino/bk_avdk_smp` | `git@gitlab.bekencorp.com:armino/bk_avdk_smp.git` |

脚本通过 `git ls-remote` 探测可达性，**任一协议能拉到 HEAD 即视为可用**。
SSH 探测通过 `BatchMode=yes ConnectTimeout=5 StrictHostKeyChecking=accept-new` 防止
弹密码框/卡住，因此即使没配 SSH key 也能快速判失败、不会阻塞流程。
鉴权依赖用户本地 git credential helper 或 `~/.ssh/` 下的 key，无须额外配置 token。

## 工作流程

> **工作空间定位**：脚本按 `--workspace` > `WORKSPACE_DIR` > 向上查找 `armino_ai_coding.env` > `cwd` 的顺序确定工作空间根。Agent 默认传 `--workspace <工作空间根>`，不要依赖当前目录。

### Step 0: 确认目标芯片与下载目录

本 skill **不主动打开配置面板**，全程由 Agent 用 **AskQuestion** 与用户确认必要信息（芯片、下载目录；TAG 见 Step 4）。

- **芯片（必选，无默认值）**：解析顺序为 `--chip` > `armino_ai_coding.env` 的 `CHIP`。
  - 若两者都拿不到，**直接用 AskQuestion 让用户在 `bk7258` / `bk7259` 之间明确二选一**（不设默认，不得擅自假定）。
  - 拿到明确芯片前，**不要**调用 `--action list-tags` / `--action clone`（脚本也会因缺 `--chip` 直接报错）。
- **下载目录（保存位置）**：用 AskQuestion 让用户确认：

| 选项 | 含义 |
|------|------|
| 默认（推荐） | 下载到 `<workspace>/bk_avdk_smp_sdk` |
| 自定义 | 让用户输入目录名/路径（相对路径相对工作空间，绝对路径直接用） |

记录最终路径作为后续 `--dir` 参数。

### Step 1: 探测可达源

```bash
python3 "<SKILL_DIR>/scripts/download_sdk.py" --workspace <工作空间根> --action probe
```

脚本会按 Gitee → GitHub → GitLab 顺序探测，每个源依次尝试 HTTPS 和 SSH，
单次探测 8 秒超时。输出格式（最后一段为实际可用的协议）：

```
SOURCE_AVAILABLE:gitlab:ssh
SOURCE_AVAILABLE:github:https
SOURCE_UNAVAILABLE:gitee
```

冒号分隔三段：`SOURCE_AVAILABLE:<name>:<protocol>`。Agent 解析时可只读 `<name>`
判断是否可用，protocol 字段仅作信息展示。

Agent 必须调用 `scripts/download_sdk.py`。

### Step 2: 选源

| 可达数 | Agent 行为 |
|--------|------------|
| 0 个   | 报错并提示用户检查网络/VPN/git 凭证 |
| 1 个   | 自动使用 |
| 多个   | 默认按 Gitee > GitHub > GitLab 取第一个可达的 |

### Step 3: 列出 TAG

```bash
python3 "<SKILL_DIR>/scripts/download_sdk.py" --workspace <工作空间根> --action list-tags \
    --source <gitlab|github|gitee> --chip <bk7258|bk7259>
```

输出形如（以 bk7259 为例，按版本号倒序，最新在最前）：

```
TAG:release/v4.0.1.2
TAG:release/v4.0.1.3
```

只包含该芯片 TAG 前缀的版本，按版本号倒序排列。

### Step 4: 让用户选 TAG

用 AskQuestion 列出 TAG（已按版本号倒序），把最新的 TAG 作为默认推荐项，其余按从新到旧排列。

默认显示前 5 个最新 TAG；用户指定具体 TAG 时，直接使用该 TAG。

### Step 5: 处理已存在目录

如果 Step 0 的目标路径已存在且非空，先用 AskQuestion 询问：

| 选项 | 行为 |
|------|------|
| 覆盖 | Agent 删除后再下载（`rm -rf`） |
| 改路径 | 回到 Step 0 重新选 |
| 取消 | 终止 |

### Step 6: 执行下载

```bash
python3 "<SKILL_DIR>/scripts/download_sdk.py" --workspace <工作空间根> --action clone \
    --source <X> --tag <Y> --chip <bk7258|bk7259> --dir <Step0 选定路径>
```

脚本使用 `git clone --branch <tag> --depth 1 --single-branch` 下载，完成后：

1. 自动把以下三项增量写入 `armino_ai_coding.env`（保留其他字段）：

```
CHIP=bk7259
SDK_DIR=<相对工作空间路径；工作空间外目录则为绝对路径>
SDK_TAG=release/v4.0.1
```

2. 按当前系统在工作空间根目录幂等生成配置面板便捷入口：Linux/macOS 为 `armino_ai_coding_config.sh`，Windows 为 `armino_ai_coding_config.cmd`。

### Step 7: 报告结果

把脚本结尾的边框块原样转给用户，例如：

```
======================================================
  bk7259 SDK 下载完成
  芯片: bk7259
  来源: GitLab (ssh)
  URL : git@gitlab.bekencorp.com:armino/bk_avdk_smp.git
  TAG : release/v4.0.1
  路径: /home/user/workspace/bk_avdk_smp_sdk
======================================================
```

## 脚本参数速查

| 参数 | 必填 | 说明 |
|------|------|------|
| `--action probe` | 是 | 探测三个源的连通性 |
| `--action list-tags --source <name>` | 是 | 列出指定源、指定芯片的 TAG |
| `--action clone --source <name> --tag <tag>` | 是 | 下载指定 TAG |
| `--chip <bk7258\|bk7259>` | 视情况 | 目标芯片（**无默认值**；取 `--chip` 或 `armino_ai_coding.env` 的 `CHIP`。`list-tags`/`clone` 缺芯片会直接报错，提示用 `--chip` 指定；`probe` 与芯片无关，可不传） |
| `--dir <path>` | 否 | 下载目标目录（默认 `<workspace>/bk_avdk_smp_sdk`，相对路径相对工作空间） |
| `--force` | 否 | 与 `--action clone` 配合使用，目标存在时直接删除重建 |
| `--workspace <path>` | 否 | 显式指定工作空间根（优先级最高） |

## 不做的事

- 不实现 GitLab token 注入。鉴权依赖用户本地 git credential helper / SSH key。
- 不强制用户在 HTTPS 与 SSH 之间二选一，脚本自动 HTTPS → SSH fallback。
- 不做 git submodule 自动拉取。
- 不改变 SDK 仓库内容，仅在 `armino_ai_coding.env` 中追加可选字段。
