---
name: build-armino-project
description: >-
  编译 ARMINO 方案工程（BK7258 / BK7259 等），支持本地 make 和 Docker 编译、clean，并提供 menuconfig 手动执行指引。
  目标芯片由 armino_ai_coding.env 的 CHIP 字段决定（无默认值，缺失时须先打开配置面板选择）。
  当用户提到"编译工程"、"编译 bk7258"、"编译 bk7259"、"构建工程"、"make 工程"、"编译固件"、"build project"时使用。
license: Apache-2.0
---

# 编译 ARMINO 工程（bk7258 / bk7259）

## 面向客户的沟通

面向不懂内部实现的最终客户，执行命令 / 开面板 / 报结果时：

1. **先解释再动作**：开面板或跑脚本前，一句话说清「做什么、为什么、需要你做什么」。
2. **少追问**：能自动发现或用配置面板补齐的（如 SDK 路径）不逐项文字追问；需客户定夺的（芯片 / 方案 / 工程）用带说明的选项一次问清。
3. **不外抛原始输出**：`SCAN_xxx:` 等仅供 AI 判断，对客户只讲结论和下一步；编译失败时按下文「处理编译结果」归类汇总关键错误，不甩整段编译日志。
4. **报错说人话**：说清「哪一步、为什么、怎么办」，把编译 / 依赖 / Docker 等错误翻成人话并给可操作指引。

## 前置条件

- 工作空间中已有符合标准目录结构的方案工程（可通过 `create-armino-project` Skill 创建）
- `armino_ai_coding.env` 中的 `CHIP` 字段指定目标芯片（`bk7258` / `bk7259`），脚本据此决定编译目标与产物路径 `build/<chip>/`；**无默认值**，缺失时须先打开配置面板选择

### 平台支持矩阵

- **Linux**：支持 Docker 和本地 `make`。默认 Docker 优先；Docker 不可用时自动降级为本地 `make`。
- **Windows**：支持 **Armino Bash** 本地编译和 **Docker** 编译。已配置 `ARMINO_BASH_PATH`（环境变量或 `armino_ai_coding.env`）时使用 Armino Bash；未配置则使用 Docker，并提示安装 Armino Bash 的文档链接。
- **macOS**：仅支持 Docker 编译。Docker 不可用时直接报错，不降级为本地 `make`。
- Docker 编译需要本机已安装并启动 Docker，且存在 `bekencorp/armino-idk` 镜像。
- Linux 本地 make 编译需要系统具备 SDK 所需交叉工具链、`make`、`python3`、`cmake`、`ninja` 等基础依赖，并保证 `SDK_DIR` 指向有效 SDK。
- Windows 本地编译需要安装 [Armino Bash](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html)，并在配置面板（Windows 可见）或环境变量中填写 `ARMINO_BASH_PATH`（安装根目录）。**不自动搜索**安装路径；未配置时默认走 Docker。
- macOS Apple Silicon（`arm64`）和其它非 x86_64 主机下，Python 入口会自动为 Docker 添加 `--platform linux/amd64`。
- Docker 未安装或未启动时，见下文「Docker 环境安装」。

### Docker 环境安装

编译前须满足：`which docker` 可用，且 `docker info` 无报错。

**macOS**

- `brew install --cask docker` 在部分版本（如 Sequoia 15.x）可能失败，可改用官方 DMG：
  - Apple Silicon: https://desktop.docker.com/mac/main/arm64/Docker.dmg
  - Intel: https://desktop.docker.com/mac/main/amd64/Docker.dmg
- 安装：`hdiutil attach Docker.dmg` 后将 `Docker.app` 拖入「应用程序」，执行 `/Applications/Docker.app/Contents/MacOS/install`，再 `open -a Docker`。
- 首次启动后轮询 `docker info`，直至 Docker 守护进程就绪。

**Linux**

- 安装 Docker Engine 或 Docker Desktop，并确保当前用户可以执行 `docker info`。
- 确认 `docker info` 可用后再编译。

## 工作流程

### Step 1: 读取并校验配置

从 `<workspace>/armino_ai_coding.env` 读取：

| 字段 | 用途 |
|------|------|
| `SDK_DIR` | SDK 根目录路径（相对路径按工作空间解析，绝对路径直接使用） |
| `SOLUTION_DIR` | 方案目录名（相对工作空间） |
| `CURRENT_PROJECT` | 当前工程名（`projects/` 下子目录名） |

工程目录 = `<workspace>/<SOLUTION_DIR>/projects/<CURRENT_PROJECT>/`

### Step 1.5: 配置缺失时的自动发现与交互

当 `armino_ai_coding.env` **不存在**或其中 **任一字段缺失/无效** 时，执行以下流程：

#### 0) 优先：可视化配置面板（推荐）

需要用户补充/确认配置时，**优先**打开可视化配置面板：

```bash
python3 "<SKILL_DIR>/../open-armino-config/open_config.py" --workspace <工作空间根> --focus sdk --oneshot
```

面板会打开本地网页、写回 `armino_ai_coding.env` 后自动退出（退出码 0）。命令返回后**重新读取 `armino_ai_coding.env`** 继续本流程。
仅当**无图形/浏览器环境**（如纯 SSH/CI）时，才回退到下面的"扫描 + AskQuestion 询问"或让用户手改 `armino_ai_coding.env`。

#### 1) 扫描工作空间

运行脚本的扫描模式，自动发现可用的 SDK、方案目录和工程：

```bash
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根> --action scan
```

脚本会输出结构化结果，格式为：
```
SCAN_SDK:<路径>
SCAN_SOLUTION:<方案目录名>
SCAN_PROJECT:<方案目录名>/<工程名>
```

**SDK 识别规则**：目录下包含 `tools/build_tools/` 子目录。
**方案目录识别规则**：非 SDK 目录，且包含 `projects/` 子目录，`projects/` 下至少有一个含 `Makefile` 的工程子目录。

#### 2) 根据扫描结果决定是否询问用户

对 **SDK_DIR**、**SOLUTION_DIR**、**CURRENT_PROJECT** 分别判断：

| 场景 | 行为 |
|------|------|
| 扫描到 **0 个** 候选项 | 报错并提示用户检查工作空间结构 |
| 扫描到 **恰好 1 个** 候选项 | **自动选用**，无需询问 |
| 扫描到 **多个** 候选项 | **必须询问用户**选择哪一个 |

**示例交互**（多个方案目录 + 多个工程时）：
> 检测到工作空间中有多个方案目录：
> 1. solution
> 2. solution_v2
>
> 请选择要编译的方案目录。

用户选择后，若该方案目录下有多个工程，继续询问：
> 该方案目录下有多个工程：
> 1. scooter_1280_720
> 2. scooter_640_480
>
> 请选择要编译的工程。

#### 3) 创建/更新 armino_ai_coding.env

将最终确定的 SDK_DIR、SOLUTION_DIR、CURRENT_PROJECT 写入 `<workspace>/armino_ai_coding.env`，供后续编译使用。SDK 位于工作空间内时，优先写成相对工作空间路径，方便整体复制工作空间。

### Step 1.6: Docker 镜像准备（无镜像时）

脚本检测到缺少 `bekencorp/armino-idk` 镜像时：Linux 默认策略会降级为本地 make；Windows 若已配置 `ARMINO_BASH_PATH` 则仍可用本地编译，否则须先准备 Docker 镜像；macOS 会报错并提示先准备 Docker 镜像。若用户希望 Docker 编译，须先获得并导入镜像。

**获取方式**：

| 途径 | 说明 |
|------|------|
| 官方下载 | https://dl.bekencorp.com/tools/arminosdk/docker_img/armino-idk ，按页面提供的文件名下载（常见前缀 `bekencorp-armino-idk-`，后缀可能是 `.tar`、`.tar.gz`、`.tar.gz.bin` 等，以站点为准） |
| 离线拷贝 | U 盘或内网共享拷贝到本机，文件名以实际为准 |
| 在线拉取 | 可选：`docker pull bekencorp/armino-idk:<tag>`（tag ≥ `1.0`）；失败时用离线包 |

**不应默认**工作空间内已有镜像文件；无镜像时提示用户从下载站或离线渠道获取。

**导入步骤**（按文件实际格式选择命令，先用 `file <路径>` 判断）：

| 类型 | 典型表现 | 导入命令 |
|------|----------|----------|
| gzip 压缩 | `file` 显示 `gzip compressed`（含 `.tar.gz`、部分 `.bin` 等） | `gunzip -c <文件> \| docker load` |
| 未压缩 tar | `file` 显示 `tar archive` | `docker load -i <文件>` |

示例：

```bash
file /path/to/bekencorp-armino-idk-1.5_new.tar.gz.bin   # 若为 gzip
gunzip -c /path/to/bekencorp-armino-idk-1.5_new.tar.gz.bin | docker load

file /path/to/bekencorp-armino-idk-1.5.tar              # 若为 tar
docker load -i /path/to/bekencorp-armino-idk-1.5.tar
```

导入后确认 tag ≥ `1.0`：`docker images bekencorp/armino-idk`（如 `1.5`）。

### Step 2: 执行编译

> **路径约定（重要）**：本 Skill 可能被安装在不同根目录下（工作空间 `.cursor/skills/`、`~/.cursor/`、`.claude`、`.agent` 等），**不要**假设固定安装路径。下文用 `<SKILL_DIR>` 表示**本 Skill（build-armino-project）所在目录的绝对路径**（Agent 已知），脚本即 `<SKILL_DIR>/scripts/build_project.py`。
>
> **工作空间定位**：脚本按 `--workspace` > `WORKSPACE_DIR` > 向上查找 `armino_ai_coding.env` > `cwd` 的顺序定位工作空间根。Agent 默认应传 `--workspace <工作空间根>`，并用脚本的绝对路径调用；不要依赖当前目录是否刚好在工程根。

用脚本绝对路径和 `--workspace` 运行 Skill 脚本，无需向用户确认参数：

```bash
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根>
```

脚本自动从 `armino_ai_coding.env` 读取配置，并遵循以下默认策略：

| 策略 | 行为 |
|------|------|
| **编译方式** | Linux 默认 Docker 优先，Docker 不可用时降级本地 make；Windows 已配置 `ARMINO_BASH_PATH` 时用 Armino Bash，否则用 Docker（并提示 Armino Bash 文档）；macOS 仅 Docker |
| **编译动作** | 默认直接编译（build） |
| **是否清除** | 自动检测 defconfig 是否比上次构建产物更新，若更新则自动清除后重编；无历史构建时不额外清除 |

用户明确指定时可通过选项覆盖：

| 选项 | 说明 |
|------|------|
| `--method make` | 强制本地 make（Linux）或 Armino Bash 本地编译（Windows） |
| `--method docker` | 强制 Docker 编译 |
| `--clean` | 强制清除后编译 |
| `--no-clean` | 强制不清除 |
| `--action clean` | 仅清除构建产物 |
| `--action menuconfig` | 仅打印 menuconfig 手动执行指引，不直接打开交互界面 |

示例：

```bash
# 默认编译（Linux Docker 优先、Windows 按 ARMINO_BASH_PATH / Docker、自动检测 clean）
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根>

# 强制本地 make（Linux）或 Armino Bash（Windows）
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根> --method make

# 强制清除后重编
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根> --clean

# 仅 clean
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根> --action clean

# 打印 menuconfig 手动执行指引
python3 "<SKILL_DIR>/scripts/build_project.py" --workspace <工作空间根> --action menuconfig
```

**注意**：menuconfig 需要交互式终端。当前 Python 入口不直接执行交互式 menuconfig；Linux 本地 make 或 Windows Armino Bash 会打印 AP/CP menuconfig 命令，Docker menuconfig 暂未接入。

### Step 3: 处理编译结果

#### 编译成功

产物路径：`<工程目录>/build/<chip>/<工程名>/package/all-app.bin`（`<chip>` 为 `armino_ai_coding.env` 中的 `CHIP`，如 `bk7258` / `bk7259`）

告知用户：
1. 编译成功
2. 固件文件路径
3. 固件文件大小

#### 编译失败

分析编译日志，按以下优先级排查：

1. **SDK 路径错误**：检查 `armino_ai_coding.env` 中 `SDK_DIR` 是否正确
2. **缺少依赖**：检查错误日志中的 `No such file or directory` 等；Docker 未安装/未启动见「Docker 环境安装」，无镜像见「Docker 镜像准备」；Windows 本地编译需安装 Armino Bash 并设置 `ARMINO_BASH_PATH`；Linux 本地 make 缺 `cmake` 时可改 `--method docker`
3. **代码语法错误**：定位报错的源文件和行号，提供修复建议
4. **链接错误**：检查未定义符号、重复定义等
5. **空间不足**：内存/Flash 超出分区限制

将错误信息按类别汇总后呈现给用户，并给出修复建议。

## Python 依赖排查

- 打包阶段报 Python import/crypto 错误时，先确认当前解释器加载的 `Crypto` 来源：

  ```bash
  python3 - <<'PY'
  import Crypto
  print(Crypto.__file__, getattr(Crypto, "__version__", "unknown"))
  PY
  ```

- 若报 `PY_SSIZE_T_CLEAN macro must be defined`，通常是旧 `pycrypto 2.6.1` 抢占 `Crypto`；用用户级 `pycryptodome` 覆盖：

  ```bash
  python3 -m pip install --user --force-reinstall pycryptodome
  ```

## 编译命令速查

| 场景 | 本地 make / Armino Bash | Docker |
|------|-------------------------|--------|
| 编译 | Linux: `make <chip> SDK_DIR=<sdk>`；Windows: 在 Armino Bash 中 `make <chip> SDK_DIR=<sdk>`，或 `python3 ... --method make` | `python3 <SKILL_DIR>/scripts/build_project.py --workspace <工作空间根> --method docker` |
| 清除 | `rm -rf build/`（Linux / Armino Bash） | `python3 <SKILL_DIR>/scripts/build_project.py --workspace <工作空间根> --action clean` |
| menuconfig | `make <chip> SDK_DIR=<sdk> <chip>_ap_menuconfig` / `make <chip> SDK_DIR=<sdk> <chip>_cp_menuconfig`（Linux 或 Armino Bash 终端） | 暂未接入交互式 Docker menuconfig |

本地 make / Armino Bash 需在工程目录下执行；Skill Python 入口命令默认传 `--workspace <工作空间根>`。

## Agent 执行检查清单

编译前快速自检（按顺序）：

| 检查项 | 命令/条件 |
|--------|-----------|
| 配置文件 | `<workspace>/armino_ai_coding.env` 三项齐全 |
| Armino Bash（Windows 本地编译） | 已配置 `ARMINO_BASH_PATH`（配置面板或环境变量） |
| Docker 环境 | 见「Docker 环境安装」，`docker info` 成功 |
| 编译镜像 | `docker images bekencorp/armino-idk` 有 tag ≥ 1.0 |
| Python 入口 | `<SKILL_DIR>/scripts/build_project.py` 存在，调用时传 `--workspace <工作空间根>` |
| 工程入口 | `<工程目录>/Makefile` 存在 |