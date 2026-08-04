# Armino SDK AI Coding Skills

**[中文](README.md) | [English](README.en.md)**

Agent Skills for end-to-end ARMINO SDK automation on **BK7258 / BK7259** and related chips. Use natural language to **download SDK → create project → build → flash → serial debug**.

Follows the [Agent Skills spec](https://docs.claude.com/en/docs/agent-sdk/skills) (`SKILL.md` + `scripts/`). Works on Cursor, Claude Code, and other compatible platforms.

---

## Skills

| Skill | Path | Description |
|-------|------|-------------|
| download-armino-sdk | [download-armino-sdk/](download-armino-sdk/) | Download `bk_avdk_smp` SDK from Gitee/GitHub/GitLab |
| create-armino-project | [create-armino-project/](create-armino-project/) | Scaffold a standard project (`projects/` + `components/`) |
| build-armino-project | [build-armino-project/](build-armino-project/) | Build the project (Docker or local make) |
| flash-armino-firmware | [flash-armino-firmware/](flash-armino-firmware/) | Flash firmware via BKFIL |
| view-armino-log | [view-armino-log/](view-armino-log/) | Serial log viewing, CLI/AT commands |
| open-armino-config | [open-armino-config/](open-armino-config/) | Visual editor for `armino_ai_coding.env` |

---

## Quick Start

Follow these steps in order:

| Step | Action | Notes |
|------|--------|-------|
| 1. Install build environment | Follow the chip docs | Skip if already installed. BK7258: [Get Started · v3.1.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7258/zh_CN/v3.1.1/get-started/index.html); BK7259: [Get Started · v4.0.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html) |
| 2. Download & start BKFIL | Install [BKFIL ≥ v4.1.3](https://dl.bekencorp.com/tools/bkfil/v4) and keep it running | **BKFIL must run on the machine with the board USB.** Local: install on this machine. **Cursor Remote SSH** (code on Linux, board on Windows): install BKFIL on the **Windows PC** and keep it open; on the Linux side, set `BKFIL_MODE=remote` in step 6 below |
| 3. Install skills | See [Installation](#installation) | Clone into the agent's skills directory, or let the AI install |
| 4. Download SDK | Tell the AI "download bk7259 sdk" | The AI downloads the SDK automatically |
| 5. Create project | Tell the AI "create project" | Scaffolds from SDK `projects/app` |
| 6. Open config panel | Tell the AI "open config panel" | Set chip, board serial port, BKFIL mode / remote host, etc. |
| 7. Build / flash / log | "build project", "flash firmware", "view serial log" | Can be chained, e.g. "build, flash, then view log" |

Config and paths are reused across skills — no need to reconfigure.

---

## Typical Workflow

```mermaid
flowchart LR
    A[Download SDK] --> B[Create Project]
    B --> C[Build]
    C --> D[Flash]
    D --> E[View Logs]
    E -.Debug.-> C
```

On first use or missing config, the agent opens **open-armino-config** to pick the target chip and other required fields.

---

## Local / Remote Development

Flash and serial log go through the **BKFIL** (≥ v4.1.3) public API, with two connection modes (controlled by `BKFIL_MODE` in `armino_ai_coding.env`):

| Mode | Scenario | Connection |
|------|----------|------------|
| **local** | Board and BKFIL on the same machine | `http://127.0.0.1:<port>` (discovered in 17631-17640) |
| **remote** | Code on Linux / SSH host, board on another PC | `http://<BKFIL_REMOTE_HOST>:<port>` (discovered in 17631-17640) |

**Why remote matters:** firmware is uploaded to the remote BKFIL over HTTP — no SMB or network share needed. You can build on a Linux server while flash and log target the Windows PC where the board is connected.

Typical case: **Cursor Remote SSH** to Linux for builds, dev board on USB to your Windows machine — set `BKFIL_MODE=remote` and the Windows LAN IP.

---

## Shared Config: `armino_ai_coding.env`

`armino_ai_coding.env` at the workspace root is the **single source of truth** for all skills: chip, SDK path, current project, BKFIL connection, serial ports, etc. Any field written by one skill is read by the others — **no need to repeat config to the AI**.

**How to configure:**

| Method | Description |
|--------|-------------|
| Tell the AI "open config panel" | Agent launches the visual form (recommended) |
| Run the root shortcut | Auto-created per OS after first panel open: `./armino_ai_coding_config.sh` on Linux/macOS, double-click `armino_ai_coding_config.cmd` on Windows |
| Edit the env file directly | For CI or advanced users |

The file is auto-created on first skill run; if required fields (e.g. `CHIP`) are missing, the agent opens the config panel automatically.

**Common fields:**

| Category | Field | Description |
|----------|-------|-------------|
| Chip | `CHIP` | Target chip (`bk7258` / `bk7259`), no default |
| SDK / Project | `SDK_DIR` | SDK root path; relative paths are resolved from the workspace |
| | `SOLUTION_DIR` / `CURRENT_PROJECT` | Solution dir / project name |
| BKFIL | `BKFIL_MODE` | `local` or `remote` |
| | `BKFIL_PORT` / `BKFIL_REMOTE_HOST` | Serial port / remote host (required for remote) |
| Log | `LOG_PORT` / `LOG_BAUDRATE` | Log port (defaults to `BKFIL_PORT` if empty) |

---

## Installation

### Option 1: Clone manually

Clone the repo into your agent's skills directory (project-level is recommended for version control):

```bash
# Example: Cursor project-level
git clone https://github.com/bekencorp/armino_skills .cursor/skills/armino_skills
```

**Common skills directories:**

| Platform | Project-level path |
|----------|-------------------|
| Cursor | `<workspace>/.cursor/skills/` |
| Claude Code | `<workspace>/.claude/skills/` |
| OpenClaw | `<workspace>/.openclaw/skills/` |

After cloning, the layout should be `<skills_dir>/armino_skills/<skill-name>/SKILL.md` — no need to move files.

### Option 2: Let the AI install

Send the GitHub repo URL to your AI agent, for example:

> **"Please install armino skills: https://github.com/bekencorp/armino_skills"**

The agent will clone into the correct skills directory, check dependencies, and create `armino_ai_coding.env` or open the config panel when needed.

---

## Dependencies

| Dependency | Purpose | Required |
|------------|---------|----------|
| Python 3.6+ | Skill clients (stdlib only) | Yes |
| Git | SDK download | Yes |
| Armino SDK build environment | Build | Yes |
| [BKFIL ≥ v4.1.3](https://dl.bekencorp.com/tools/bkfil/v4) | Flash / serial log (API ready after BKFIL starts) | Required for flash & log skills |

**Build environment setup guides:**

| Chip | Documentation |
|------|---------------|
| BK7258 | [Get Started · v3.1.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7258/zh_CN/v3.1.1/get-started/index.html) |
| BK7259 | [Get Started · v4.0.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html) |

---

## Maintenance & Contribution

- New skill layout: `<skill-name>/SKILL.md` + `<skill-name>/scripts/`
- `SKILL.md` must include YAML front-matter (`name` / `description` / `license`)
- BKFIL public API protocol: `shared/references/` (shared by `flash-armino-firmware` and `view-armino-log`; maintain in one place)
- New chip support: update the support matrix in README and add TAG prefix in `download-armino-sdk`

---

## License

[Apache License 2.0](LICENSE)
