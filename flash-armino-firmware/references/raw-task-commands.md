# raw_task / bk_loader 指令手册

本文用于说明 AI/tool 通过 `raw_task.args` 调用 BKFIL 托管 `bk_loader` 时，每个指令如何使用、参数如何组装。本文件是 skill 内置参考，不要求访问 BKFIL 源码工程。

## 基本规则

`raw_task.args` 不是一整条命令字符串，而是传给 BKFIL-resolved `bk_loader` entrypoint 的参数数组。

BKFIL 内部会把参数数组传给托管的 `bk_loader` entrypoint。概念上等价于：

```text
<BKFIL 托管的 bk_loader entrypoint> <raw_task.args...>
```

AI/tool 只传 `raw_task.args`，不传 `python`、`bk_loader.py`、`bk_loader.exe` 或其它可执行入口。

### 数组组装

- 每个 option 和 value 拆成独立数组元素，例如 `["download", "-p", "COM3", "-i", "D:/fw/app.bin"]`。
- flag 只放 flag 本身，例如 `["erase", "-p", "COM3", "-c"]`。
- JSON 参数作为一个字符串元素传入，例如 `["download", "-p", "COM3", "--infile_json", "[{\"path\":\"D:/fw/app.bin\",\"start\":\"0x11000\"}]"]`。
- Click 全局选项必须放在子命令前，例如 `["--log_level", "3", "download", "-p", "COM3", "-i", "D:/fw/app.bin"]`。
- 子命令参数必须放在子命令后。
- `raw_task.port` 只用于 BKFIL 串口仲裁；它必须由调用方自行保持与 `args` 中实际 `-p/--portnum` 一致。

## 危险等级

| 等级 | 含义 |
|---|---|
| 只读 | 不应写 flash/OTP/efuse/密钥，但可能会复位芯片或占用串口 |
| 文件处理 | 只处理本机文件，不访问设备 |
| 写入/破坏性 | 会写 flash、擦除 flash、写 efuse/OTP、写密钥或改变安全状态 |

## 顶层全局选项

这些选项属于 `bk_loader.py` 顶层，放在子命令前。

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `--initiator` | `0` / `1` | `0` | `0=CLI`，`1=Flutter UI`。raw_task 通常不需要手动传。 |
| `--log_level` | `-1` / `0` / `1` / `2` / `3` / `999` | `None` | 全局日志级别。 |
| `--log_path` | path | `None` | 日志目录。 |
| `--flash_config_path_out` | path | `None` | flash config 输出路径。 |
| `--sensitive_information` | flag | `false` | 允许打印敏感信息。谨慎使用。 |
| `--bk_loader_config_path_out` | path | `None` | bk_loader config 输出路径。 |
| `--bin_parser_path` | string | `None` | 自定义 bin parser 路径。 |

示例：

```json
["--log_level", "3", "download", "-p", "COM3", "-i", "D:/fw/all-app.bin"]
```

## 通用串口/握手参数

多数设备指令共用这些参数。

| 参数 | 类型/取值 | 常见默认 | 说明 |
|---|---|---|---|
| `-p`, `--portnum` | string | `/dev/ttyUSB0` | 串口。Click 标记为 required；Windows 示例为 `COM3`。 |
| `-b`, `--baudrate` | int | `download/erase/batch_download=2000000`，`read/authorize/secure=1000000` | 工作波特率；初始握手仍通常使用 115200。 |
| `-r`, `--reboot` | flag | `false` | 任务后重启。 |
| `--link_type` | `0`/`1`/`2`/`3`/`4`/`5` | `4` | `0=BOOTROM`，`1=BL2`，`2=BOOTROM_PRE`，`3=BOOTROM_EXT`，`4=MIXED`，`5=OTHER`。传 `--link_key` 时强制 `BOOTROM_EXT`。 |
| `--reset_type` | `0`/`1`/`2`/`3` 或部分命令仅 `0`/`1`/`2` | `download/erase/read/batch_download=3`，`authorize/secure=0` | `0=DTR/RTS`，`1=ASCII reboot`，`2=hex 95 27`，`3=multi reset`。 |
| `--reset_baudrate` | int | `115200` | app reset UART baudrate。 |
| `-g`, `--getbus_times` | int | 多数为 `100`，`tools getbus=20` | 握手尝试次数。 |
| `--retrycnt` | int | `5` | 任务重试次数。 |
| `--chipid` | hex string | `None` | 不传时读取芯片；如 `0x3000`、`0x3436`。 |
| `-d`, `--debug` | `0`/`1`/`2`/`3`/`999` | `3` | 子命令日志级别。 |
| `--link_key` | hex string | `None` | 扩展握手 key；传入后源码中使用 `bytes.fromhex()`，必须是偶数长度 hex。 |
| `--random_bin_path` | string | `None` | random.bin 路径；是否校验由 bk_loader config 的 `enable_random_bin_verify` 决定。 |

## 文件输入格式

### `-i/--infile`

源码 `parse_binfile_info()` 支持以下格式：

| 格式 | 说明 |
|---|---|
| `D:/fw/app.bin` | 单文件，起始地址使用 `-s/--startaddr`，默认 `0x0`。 |
| `D:/fw/app.bin@0x11000-0x1000` | 文件路径 + 起始地址 + 长度。最后一个 `@` 用于分隔路径和范围，所以路径中可以包含 `@`。 |
| `D:/fw/boot.bin,D:/fw/app.bin@0x11000-0x20000` | 多文件用英文逗号分隔。 |

`start` 和 `len` 解析为 16 进制；长度缺省时由文件类型解析逻辑决定。

### `--infile_json`

源码 `parse_binfile_info_json()` 要求 JSON 字符串是非空数组，每个元素是 object，并且必须有 `path`。

```json
[
  {
    "path": "D:/fw/app.bin",
    "start": "0x11000",
    "len": "0x1000"
  }
]
```

组装为 raw_task：

```json
[
  "download",
  "-p",
  "COM3",
  "--infile_json",
  "[{\"path\":\"D:/fw/app.bin\",\"start\":\"0x11000\",\"len\":\"0x1000\"}]"
]
```

`start` 为空时使用 `-s/--startaddr`；`len` 为空时按 `0` 传给底层 `LoadBinFile()`。

## `download`

危险等级：写入/破坏性。

用途：写 flash、写 safe json、写 efuse/OTP/OTP 权限、写 device name/MAC、自定义数据等。源码中至少需要一个写入目标，否则抛出：

```text
Argument error, need at least one write target such as -i, --safe_json, --expand_data, --mac, --dev_name, --otp or --efuse
```

注意：`--aes_key`、`--check_words`、`--custom_data` 单独传入不会被源码计入 `has_write_target`；它们应与实际写入目标配合使用。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| 通用串口参数 | 见上文 |  | `-p` 必填。 |
| `-c`, `--chip_all` | flag | `false` | `DownloadInfo.bAllFlash=true`，会影响写入前擦除范围；谨慎。 |
| `-e`, `--pre_erase` | `0`/`1` | `1` | 写入前擦除。源码转为 int。 |
| `-i`, `--infile` | path/string | `None` | 输入 bin，可多文件/带范围。 |
| `--infile_json` | JSON string | `None` | 输入 bin JSON，适合路径含逗号或复杂场景。 |
| `--del_after` | flag | `false` | 解析后删除输入文件/安全 json；慎用。 |
| `-s`, `--startaddr` | hex string | `0x0` | 默认烧录起始地址。 |
| `--safe_json` | path | `None` | safe json 文件路径，源码会读取并转小写后解析。 |
| `--aes_key` | string | `None` | 替换 safe json 中 AES key；单独传不构成写入目标。 |
| `--efuse` | string | `None` | 写 efuse。格式见下方。 |
| `--otp` | string | `None` | 写 OTP。格式见下方。 |
| `--otp_pm` | string | `None` | 写 OTP 权限。 |
| `--otp_reverse` | flag | `false` | OTP 写入时每 4 字节反转。 |
| `--otp_big_endian` | flag | `false` | OTP 数据按 big-endian 写入。 |
| `--dev_name` | string | `None` | `name@startAddress-length`，name 按 ASCII 编码。 |
| `-m`, `--mac` | string | `None` | `hex@startAddress-length`，hex 用 `bytes.fromhex()`。 |
| `--big_endian` | flag | `false` | device ID/MAC big-endian。 |
| `--flash_otp` | string | `None` | 写 flash OTP，格式按底层 action 解析。 |
| `--check_words` | string | `None` | 重启后检查关键字，格式 `words@baudrate`。 |
| `--custom_data` | string | `None` | 传入 `DownloadInfo.custom_data`；源码未把它单独计入写入目标。 |
| `--expand_data` | string | `None` | 扩展写入数据，格式见下方。 |
| `--cbus` | flag | `false` | 使用 cbus download。 |

写入目标格式：

| 参数 | 格式 | 源码解析 |
|---|---|---|
| `--dev_name` | `beken@0x2e000-5` | `parse_device_name_info()`，地址 hex，长度 decimal。 |
| `--mac` | `aabbccddeeff@0x1e000-6` | `parse_device_mac_info()`，数据 hex，地址 hex，长度 decimal。 |
| `--efuse` | `0x1-0x10,1@0x2-0x1` | `parse_writeinfo_efuse()` 支持 byte/value 或 bit 写法。 |
| `--otp` | `73c7...d6bf@0x4b100460-8` | `parse_writeinfo_otp()`，value hex，地址 hex，长度 decimal。 |
| `--otp_pm` | `ro@0x4b100460-32` | 权限字符串 + 地址/长度。 |
| `--expand_data` | `name@type@addr@value` | `type`: `0=HEX_LITTER`，`1=HEX_BIG`，`2=STRING_LITTER`，`3=STRING_BIG`。多个用逗号分隔。 |

raw_task 示例：

```json
{
  "type": "raw_task",
  "raw_task": {
    "port": "COM3",
    "args": [
      "download",
      "-p",
      "COM3",
      "-b",
      "2000000",
      "-i",
      "D:/fw/all-app.bin",
      "-s",
      "0x11000",
      "--pre_erase",
      "1"
    ]
  }
}
```

## `batch_download`

危险等级：写入/破坏性。

用途：多串口批量下载。源码要求必须提供 `-i/--infile` 或 `--infile_json`，否则抛出：

```text
Argument error, need input bin file such as [-i firmware.bin]
```

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-p`, `--portnum` | string | required | 逗号分隔串口，如 `COM3,COM4`。 |
| `-b`, `--baudrate` | int | `2000000` | 工作波特率。 |
| `-r`, `--reboot` | flag | `false` | 完成后重启。 |
| `--link_type` | `0`-`5` | `4` | 同通用说明。 |
| `--reset_type` | `0`/`1`/`2`/`3` | `3` | 同通用说明。 |
| `--reset_baudrate` | int | `115200` | reset 波特率。 |
| `-g`, `--getbus_times` | int | `100` | 握手尝试次数。 |
| `--retrycnt` | int | `5` | 重试次数。 |
| `--chipname` | string | `None` | 如 `BK7259`、`BK7236N`；不传则读设备。 |
| `-e`, `--erase` | `none`/`all`/`bin` | `bin` | `none` 不擦；`all` 全片擦；`bin` 按 bin 区域擦。 |
| `-d`, `--debug` | `0`/`1`/`2`/`3`/`999` | `3` | 日志级别。 |
| `--link_key` | hex string | `None` | 强制 BOOTROM_EXT。 |
| `-i`, `--infile` | path/string | `None` | 必须与 `--infile_json` 二选一。 |
| `--infile_json` | JSON string | `None` | 必须与 `-i` 二选一。 |
| `--del_after` | flag | `false` | 解析后删除输入文件/safe json；慎用。 |
| `-s`, `--startaddr` | hex string | `0x0` | 默认起始地址。 |
| `--safe_json` | path | `None` | safe json。 |
| `--expand_data` | string | `None` | 同 download。 |
| `--expand_data_batch` | string | `None` | `name@type@addr@value` 或 `name@type@addr@value@step`，多个逗号分隔。 |
| `--random_bin_path` | string | `None` | random.bin 路径。 |

raw_task 示例：

```json
[
  "batch_download",
  "-p",
  "COM3,COM4",
  "-i",
  "D:/fw/all-app.bin",
  "--erase",
  "bin"
]
```

## `erase`

危险等级：写入/破坏性。

用途：擦除 flash 或 flash OTP。源码要求至少满足之一：

- `-c/--chip_all`
- `-f/--freedom`
- `--flash_otp`

否则抛出：

```text
Argument error, need input address and length such as [-f 0-1000]
```

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| 通用串口参数 | 见上文 |  | `-p` 必填，`baudrate` 默认 `2000000`。 |
| `-c`, `--chip_all` | flag | `false` | 全片擦除，极危险。 |
| `-f`, `--freedom` | string | `None` | 擦除范围，格式 `start-length`，多个用逗号分隔；start/length 都按 hex 解析。 |
| `--flash_otp` | string | `None` | flash OTP 擦除范围。 |

示例：

```json
["erase", "-p", "COM3", "-f", "0x11000-0x1000"]
```

全片擦除示例：

```json
["erase", "-p", "COM3", "-c"]
```

## `read`

危险等级：只读。

用途：读 flash、UID、efuse、OTP、safe json 等。源码没有在 CLI 层统一强制“必须提供读取目标”，但实际调用应至少提供一个读取目标。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| 通用串口参数 | 见上文 |  | `-p` 必填，`baudrate` 默认 `1000000`。 |
| `-c`, `--chip_all` | flag | `false` | 读全片；源码默认输出 `dump_all.bin`。 |
| `-o`, `--out_path` | path | `None` | read flash 输出目录前缀。源码会在该目录下追加时间戳子目录，并把最终 dump 文件路径通过 `dump_bin_info` 输出。 |
| `-s`, `--startaddr` | hex string | `0x0` | 读取起始地址。 |
| `-f`, `--freedom` | string | `None` | 读范围；格式见下方。 |
| `--console` | flag | `false` | 读后打印到 console。 |
| `--read_uid` | flag | `false` | 读 UID。 |
| `--read_efuse` | string | `None` | 读 efuse，格式 `0x10-4`，多个可用逗号；地址和长度都按 16 进制解析；`0-0` 表示读取全部 eFuse。 |
| `--read_otp` | string | `None` | 读 OTP，格式 `0x4b010000-4`，多个可用逗号；地址和长度都按 16 进制解析。 |
| `--read_otp_efuse_auto` | string | `None` | 按地址自动读 OTP/efuse，格式 `0x44850014-4`；地址和长度都按 16 进制解析。 |
| `--reverse_content` | flag | `false` | 读 OTP 类数据时每 4 字节反转。 |
| `--flash_otp` | string | `None` | 读 flash OTP，格式 `startAddress-length`。 |
| `--read_otp_efuse_uid` | string | `None` | 读 otp/efuse/uid；OTP 需提供地址和长度。 |
| `--read_as_safe_json` | path | `None` | 按 safe json 读取安全配置。 |
| `--cbus` | flag | `false` | 使用 cbus read。 |

`-f/--freedom` 格式由 `parse_dump_info()` 解析：

| 格式 | 说明 |
|---|---|
| `0x0-0x1000` | 输出到自动文件名 `dump0.bin`。 |
| `D:/dump/read.bin@0x0-0x1000` | 输出到指定路径。 |
| `D:/dump/a.bin@0x0-0x1000,D:/dump/b.bin@0x1000-0x1000` | 多段读取。 |

源码会对每个 `sFilePath` 追加后缀：

```text
<root>_0x<start>-0x<length>_<YYYYMMDDHHMMSS><ext>
```

如果传了 `-o/--out_path`，源码还会把输出放到：

```text
<out_path>/<yy_MM_dd_HH_MM_SS>/<最终文件名>
```

并且只有 `read_path` 非空，即传了 `-o/--out_path`，`Dump.print_dump_file_info()` 才会输出 `dump_folder_info` 和 `dump_bin_info` marker，BKFIL raw_task 才能自动登记 `task_completed.result.artifacts`。

raw_task 示例：

```json
["read", "-p", "COM3", "-o", "D:/dump", "-f", "read-com3.bin@0x0-0x1000"]
```

下载读取结果：

如果任务事件返回 artifact，优先使用 `task_completed.result.artifacts[].download_url`。如果你已经知道 BKFIL 本机实际输出路径，也可以直接使用 path 下载：

```http
GET /v1/files/download?path=D%3A%2Fdump%2F26_07_06_212300%2Fread-com3_0x0-0x1000_20260706212300.bin
```

## `authorize`

危险等级：可能改变设备授权状态；按写入/敏感操作对待。

用途：执行授权任务，可传 AES key。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| 通用串口参数 | 见上文 |  | `-p` 必填，`baudrate` 默认 `1000000`，`reset_type` 只支持 `0/1/2` 且默认 `0`。 |
| `--aes_key` | string | `None` | AES128 ECB key stream。 |

源码注意：`authorize` 的 Click 参数中存在 `--link_key`，但当前实现没有把该值传入 `Authorize(...)` 服务对象，因此不要依赖它改变授权任务握手行为。

示例：

```json
["authorize", "-p", "COM3", "--aes_key", "00112233445566778899aabbccddeeff"]
```

## `secure`

危险等级：安全状态相关；按敏感操作对待。

用途：进入 secure debug。源码只有传 `--enter_debug` 才执行任务；否则抛出 `No valid task`。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| 通用串口参数 | 见上文 |  | `-p` 必填，`baudrate` 默认 `1000000`，`reset_type` 只支持 `0/1/2` 且默认 `0`。 |
| `--enter_debug` | flag | `false` | 进入 secure debug，未传则无有效任务。 |
| `--key_path` | string | `None` | key 文件路径。 |

源码注意：`secure` 的 Click 参数中存在 `--link_key`，但当前实现没有把该值传入 `SecDebug(...)` 服务对象，因此不要依赖它改变 secure debug 任务握手行为。

示例：

```json
["secure", "-p", "COM3", "--enter_debug", "--key_path", "D:/keys/debug_key.json"]
```

## `inject_key`

危险等级：写入/破坏性，密钥相关。

用途：注入 AES key 和/或 Random key。源码要求至少传一个 key 文件；并先检查文件存在。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-p`, `--portnum` | string | required | 串口。 |
| `-d`, `--debug` | `0`/`1`/`2`/`3`/`999` | `3` | 日志级别。 |
| `--aes_key_path` | path | `None` | AES key JSON 文件。 |
| `--random_key_path` | path | `None` | Random key JSON 文件。 |

AES key 文件格式由 `parse_aes_key_file()` 解析：

```json
{
  "AES_KEY": "00112233445566778899aabbccddeeff"
}
```

`AES_KEY` 必须是字符串；会移除空白；必须是偶数长度 hex；最大 65535 字节。

Random key 文件格式由 `parse_random_key_file()` 解析：

```json
{
  "RANDOM_KEY": ["part1", "part2"]
}
```

`RANDOM_KEY` 必须是数组；源码把数组元素 `str(item)` 后拼接，再用 ASCII 编码；最大 65535 字节。

示例：

```json
["inject_key", "-p", "COM3", "--aes_key_path", "D:/keys/aes.json"]
```

## `tools`

`tools` 是子命令组。通过 raw_task 调用时，`args` 的前两个元素通常是 `["tools", "<tool-command>"]`。

注意：当前 `RawTaskRunner` 外层仍要求 `raw_task.port` 非空，即使 `tools list_ports` 这类工具本身不需要 `-p`。

### `tools list_ports`

危险等级：只读。

参数：无。

示例：

```json
["tools", "list_ports"]
```

### `tools getbus`

危险等级：只读但会打开串口并执行 DTR/RTS 握手复位。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-p`, `--portnum` | string | required | 串口。 |
| `-g`, `--getbus_times` | int | `20` | 握手尝试次数。 |

示例：

```json
["tools", "getbus", "-p", "COM3", "-g", "20"]
```

### `tools bin_info`

危险等级：文件处理。

用途：解析 bin 信息，通过 UI marker 输出 `bin_info`。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-i`, `--infile` | path/string | `None` | 输入 bin，可用与 download 相同的 `-i` 格式。 |
| `--infile_json` | JSON string | `None` | 输入 bin JSON。 |

示例：

```json
["tools", "bin_info", "-i", "D:/fw/all-app.bin"]
```

### `tools cal_crc32`

危险等级：文件处理。

用途：读取本机文件，按 0x100 对齐补 `0xff` 后计算 CRC32 并打印。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-i`, `--infile` | path | `None` | 输入文件。源码未设置 required，但不传会在 open 时失败。 |

示例：

```json
["tools", "cal_crc32", "-i", "D:/fw/all-app.bin"]
```

### `tools addcrc`

危险等级：文件处理，会生成新文件。

用途：每 0x20 字节追加 2 字节 CRC，输出 `<root>_crc<ext>`。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-i`, `--infile` | path | `None` | 输入文件。源码未设置 required，但不传会在 open 时失败。 |

示例：

```json
["tools", "addcrc", "-i", "D:/fw/data.bin"]
```

### `tools rmcrc`

危险等级：文件处理，会生成新文件。

用途：尝试从带 CRC 的文件中去除 CRC，输出 `<root>_rmcrc<ext>`。

参数同 `tools addcrc`。

示例：

```json
["tools", "rmcrc", "-i", "D:/fw/data_crc.bin"]
```

### `tools encrypt` / `tools package`

危险等级：当前源码仅打印日志。

源码注意：这两个 `tools` 子命令当前是占位实现，只打印 `Encrypting data on port ...` / `Packaging data on port ...`，不执行真实加密或打包流程。

参数：

| 参数 | 类型/取值 | 默认值 | 说明 |
|---|---|---|---|
| `-p`, `--portnum` | string | `/dev/ttyUSB0` | 当前实现只用于日志文本。 |

示例：

```json
["tools", "encrypt", "-p", "COM3"]
```

## raw_task HTTP 示例

```json
{
  "params": {
    "type": "raw_task",
    "raw_task": {
      "port": "COM3",
      "args": [
        "read",
        "-p",
        "COM3",
        "-o",
        "D:/dump",
        "-f",
        "read-com3.bin@0x0-0x1000"
      ]
    }
  }
}
```

## 验证记录

已做验证：

- 读取 `bk_loader.py` 全部 Click 命令定义。
- 读取 `common.py` 中 `parse_binfile_info()`、`parse_binfile_info_json()`、`parse_erase_info()`、`parse_dump_info()`、`parse_expand_data()`、`parse_expand_data_batch()` 等解析函数。
- 读取 `inject_key.py` 中 AES/Random key 文件解析逻辑。
- 运行 `python bk_loader.py --help` 和每个子命令 `--help`，确认命令名、参数名、默认值、flag 和 required 状态。
- 运行 `python -m serial.tools.list_ports`，当前系统可见 `COM3`。
- 运行 `python bk_loader.py tools list_ports`，命令退出码为 0。
- 运行 `python bk_loader.py download -p COM3`，确认缺少写入目标时输出 `Argument error, need at least one write target...`。
- 运行 `python bk_loader.py batch_download -p COM3`，确认缺少输入 bin 时输出 `Argument error, need input bin file...`。
- 运行 `python bk_loader.py inject_key -p COM3`，确认缺少 key 文件时输出 `At least one of --aes_key_path or --random_key_path must be provided`。
- 实机运行 `python bk_loader.py read -p COM3 --read_efuse 0x0-4 --read_otp 0x4b1007e0-16`，确认 `read_otp` 长度按 16 进制解析，`16` 实际读取 `0x16=22` 字节。

注意：`bk_loader.py` 部分业务错误会打印 ERROR 并通过 UI marker 上报失败，但进程退出码可能仍为 0；AI/tool 必须以 BKFIL task event、formatter 解析结果和日志内容判断业务成功失败，不能只看进程退出码。

未自动执行的验证：

- `download`、`batch_download`、`erase`、`authorize`、`secure`、`inject_key` 都可能写 flash、擦除 flash、写安全区或改变设备安全状态，未在没有明确测试目标和授权前执行。
- `read`、`tools getbus` 虽不写 flash，但会打开串口并可能复位/占用设备；如需做硬件验证，应先确认端口、读地址范围、输出路径和当前 BKFIL UI 是否占用串口。
