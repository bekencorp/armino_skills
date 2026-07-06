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

## 设计说明

新工程**直接以 SDK 自带的 `projects/app` 工程为基础拷贝生成**：

- ap/cp 主程序（`ap/ap_main.c`、`cp/cp_main.c`）、`CMakeLists.txt`、`Makefile`、
  `pj_config.mk`，以及各芯片的 `ap/config/`、`cp/config/`、`partitions/`，全部来自 SDK
  的 `projects/app`，与 SDK 版本保持一致。
- 工程本身与芯片无关：SDK app 工程内已包含其支持的所有芯片配置，具体**编译哪个芯片由
  编译阶段的 `CHIP`（`armino_ai_coding.env`）决定**，本 skill 不选择芯片、不接收 chip 参数。

脚本在拷贝后只做少量方案化适配：

- 在根 `CMakeLists.txt` 注入 `EXTRA_COMPONENTS_DIRS`，指向方案的 `../../components`；
- 生成 docker 方案模式编译入口 `dbuild.sh` / `dbuild.ps1`；
- 若工程内无 `.gitignore` 则补一个；
- 把 `SOLUTION_DIR` / `CURRENT_PROJECT` 写入 `armino_ai_coding.env`。

## SDK 路径查找

脚本按以下优先级**自动查找 SDK 路径**（不依赖 shell 环境变量），用于定位基础工程
`projects/app` 并写入 `armino_ai_coding.env`：

1. 读取配置文件 `<workspace>/armino_ai_coding.env` 中的 `SDK_DIR` 值
2. 在当前工作空间目录下自动扫描含 `projects/app/CMakeLists.txt` 的子目录，**找到后自动
   回写到配置文件并提醒用户**
3. 如果都找不到，报错并引导用户创建配置文件

### 配置文件

位置：工作空间根目录下 `armino_ai_coding.env`，格式为 `KEY=VALUE`（每行一个）：

```
SDK_DIR=/home/user/sdk/bk_avdk_smp_sdk
SOLUTION_DIR=solution
CURRENT_PROJECT=scooter_1280_720
CHIP=bk7258
```

| 字段 | 说明 | 示例 |
|------|------|------|
| `SDK_DIR` | SDK 根目录绝对路径，留空时脚本自动扫描并回填 | `/home/user/sdk/bk_avdk_smp_sdk` |
| `SOLUTION_DIR` | 当前方案目录名（相对于工作空间） | `solution` |
| `CURRENT_PROJECT` | 当前工程名称（`projects/` 下的子目录名） | `scooter_1280_720` |
| `CHIP` | 编译目标芯片，本 skill 不写入/不要求；由 **编译 skill** 使用 | `bk7258` / `bk7259` |

`SOLUTION_DIR` / `CURRENT_PROJECT` 在创建工程时由脚本写入，后续编译及其他 skill 通过读取
这些字段确定操作对象。用户切换工程时可手动修改这些值。`CHIP` 由编译阶段决定，本 skill
不处理。

如果脚本报错找不到 SDK，Agent 应**询问用户 SDK 路径并帮助写入配置文件**。

## 工作流程

### Step 1: 收集信息

向用户收集以下信息（使用 AskQuestion 工具）：

| 信息 | 说明 | 示例 |
|------|------|------|
| 方案目录名 | 方案根目录名称，在工作空间下创建 | `my_solution` |
| 工程名称 | 英文+下划线，用作 projects/ 下的子目录名 | `scooter_1280_720` |
| 工程简述 | 一句话描述工程用途（可选） | 两轮车仪表盘方案 |

SDK 路径不需要用户手动填写，脚本会自动查找。**不需要询问芯片**（芯片在编译阶段确定）。

### Step 2: 执行创建脚本

运行 Skill 附带的自动化脚本（路径相对于本 Skill 目录）：

```bash
bash scripts/create_project.sh <方案目录名> <工程名称>
```

脚本会自动完成：

- 按优先级自动查找 SDK 路径（配置文件 → 工作空间扫描），写入 `armino_ai_coding.env`
- 在当前工作目录下创建 `<方案目录名>/` 作为方案根目录，内建 `projects/<工程名>/` 和 `components/`
- 把 SDK 的 `projects/app/` 完整拷贝到 `projects/<工程名>/`（含 ap/cp、config、partitions）
- 在根 `CMakeLists.txt` 注入 `EXTRA_COMPONENTS_DIRS` 指向 `../../components`
- 生成 `dbuild.sh` 和 `dbuild.ps1`
- 将 `SOLUTION_DIR` / `CURRENT_PROJECT` 写入 `armino_ai_coding.env`

**如果脚本报错找不到 SDK**（或需要用户补充 `SDK_DIR` 等配置），**优先**运行以下命令打开
可视化配置面板让用户填写，保存后重新执行本脚本；仅在无浏览器/图形环境时才回退到
AskQuestion 询问或让用户手改 `armino_ai_coding.env`：

```bash
python3 ../open-armino-config/open_config.py --focus sdk --oneshot
```

**如果脚本报错找不到基础工程 `projects/app`**，说明 SDK 未下载或不完整：先用
`download-armino-sdk` 下载 SDK 后重试。

**macOS**：系统自带 BSD `sed`，脚本通过 `sed_inplace` 自动区分 GNU/BSD 写法。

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
3. `dbuild.sh` 可执行
4. `ap/ap_main.c`、`cp/cp_main.c` 与 SDK `projects/app` 一致（直接拷贝，无手工改动）
5. `armino_ai_coding.env` 中 `SOLUTION_DIR` / `CURRENT_PROJECT` 与所建工程一致
