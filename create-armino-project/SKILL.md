---
name: create-armino-project
description: >-
  基于 SDK 自带的 projects/app 工程创建 ARMINO 方案工程，生成包含 projects/ 和
  components/ 的标准目录结构。工程与芯片无关（编译目标芯片由 armino_ai_coding.env 的 CHIP
  在编译阶段决定）。当用户提到"新建工程"、"创建 bk7258/bk7259 工程"、"初始化方案"、
  "创建项目"时使用。
license: Apache-2.0
---

# 创建 ARMINO 方案工程

## 面向客户的沟通

面向不懂内部实现的最终客户，执行命令 / 询问选择 / 报结果时：

1. **先解释再动作**：开面板或跑脚本前，一句话说清「做什么、为什么、需要你做什么」。
2. **少追问**：能自动查找/推断的（如 SDK 路径）不追问；需客户定夺的（方案目录名 / 工程名）一次问清，并说明填写要求（如工程名用英文+下划线）。
3. **不外抛原始输出**：脚本的中间信号仅供 AI 判断，对客户只讲结论和下一步，不贴原始日志 / 命令。
4. **报错说人话**：说清「哪一步、为什么、怎么办」，把「找不到 SDK / 找不到基础工程」等翻成人话并给可操作指引（开面板补 SDK 路径、先下载 SDK 等）。

## 执行原则

使用 `scripts/create_project.py` 作为统一入口，支持 Linux / Windows / macOS。
新工程直接从 SDK `projects/app` 拷贝生成；本 skill 不选择芯片，芯片由编译阶段的 `CHIP`
配置决定。

## SDK 路径查找

脚本按以下优先级自动查找 SDK 路径：

1. 读取配置文件 `<workspace>/armino_ai_coding.env` 中的 `SDK_DIR` 值
2. 在当前工作空间目录下自动扫描含 `projects/app/CMakeLists.txt` 的子目录，**找到后自动
   回写到配置文件并提醒用户**
3. 如果都找不到，报错并引导补齐配置

### 配置文件

位置：工作空间根目录下 `armino_ai_coding.env`，格式为 `KEY=VALUE`（每行一个）：

```
SDK_DIR=bk_avdk_smp_sdk
SOLUTION_DIR=solution
CURRENT_PROJECT=scooter_1280_720
CHIP=bk7258
```

| 字段 | 说明 | 示例 |
|------|------|------|
| `SDK_DIR` | SDK 根目录路径；相对路径按工作空间解析，留空时脚本自动扫描并回填 | `bk_avdk_smp_sdk` |
| `SOLUTION_DIR` | 当前方案目录名（相对于工作空间） | `solution` |
| `CURRENT_PROJECT` | 当前工程名称（`projects/` 下的子目录名） | `scooter_1280_720` |
| `CHIP` | 编译目标芯片，本 skill 不写入；由 **编译 skill** 使用 | `bk7258` / `bk7259` |

## 工作流程

### Step 1: 收集信息

向用户收集以下信息（使用 AskQuestion 工具）：

| 信息 | 说明 | 示例 |
|------|------|------|
| 方案目录名 | 方案根目录名称，在工作空间下创建 | `my_solution` |
| 工程名称 | 英文+下划线，用作 projects/ 下的子目录名 | `scooter_1280_720` |

SDK 路径不需要用户手动填写，脚本会自动查找。**不需要询问芯片**（芯片在编译阶段确定）。

### Step 2: 执行创建脚本

运行 Skill 附带的自动化脚本（`<SKILL_DIR>` 为本 skill 目录，显式传入工作空间根）：

```bash
python3 "<SKILL_DIR>/scripts/create_project.py" --workspace <工作空间根> <方案目录名> <工程名称>
```

Windows 可使用：

```powershell
python "<SKILL_DIR>\scripts\create_project.py" --workspace <工作空间根> <方案目录名> <工程名称>
```

脚本按 `--workspace` > `WORKSPACE_DIR` > 向上查找 `armino_ai_coding.env` > `cwd` 的顺序定位工作空间；Agent 默认传 `--workspace`。

**如果脚本报错找不到 SDK**（或需要用户补充 `SDK_DIR` 等配置），**优先**运行以下命令打开
可视化配置面板让用户填写，保存后重新执行本脚本；仅在无浏览器/图形环境时才回退到
AskQuestion 询问或让用户手改 `armino_ai_coding.env`：

```bash
python3 "<SKILL_DIR>/../open-armino-config/open_config.py" --workspace <工作空间根> --focus sdk --oneshot
```

**如果脚本报错找不到基础工程 `projects/app`**，说明 SDK 未下载或不完整：先用
`download-armino-sdk` 下载 SDK 后重试。

### Step 3: 验证

完成后检查以下事项：

1. 目录结构是否完整（config/partitions 内容取决于 SDK app 工程，通常含其支持的多个芯片）：

```
<workspace>/
└── <方案目录名>/
    ├── components/
    └── projects/
        └── <工程名>/
            ├── .gitignore
            ├── CMakeLists.txt
            ├── Makefile
            ├── dbuild.sh
            ├── dbuild.ps1
            ├── pj_config.mk
            ├── ap/
            │   ├── CMakeLists.txt
            │   ├── ap_main.c
            │   └── config/
            ├── cp/
            │   ├── CMakeLists.txt
            │   ├── cp_main.c
            │   └── config/
            └── partitions/
```

2. `CMakeLists.txt` 中已注入 `EXTRA_COMPONENTS_DIRS` 指向 `../../components`
3. Linux/macOS 下 `dbuild.sh` 可执行；Windows 下可使用 `dbuild.ps1`
4. `ap/ap_main.c`、`cp/cp_main.c` 与 SDK `projects/app` 一致（直接拷贝，无手工改动）
5. `armino_ai_coding.env` 中 `SOLUTION_DIR` / `CURRENT_PROJECT` 与所建工程一致
