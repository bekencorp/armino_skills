#!/bin/bash
# Thin wrapper for the BKFIL-protocol ARMINO log adapter.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

find_python() {
    local candidate
    for candidate in python3 python; do
        if command -v "${candidate}" >/dev/null 2>&1 && "${candidate}" -c 'import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)' >/dev/null 2>&1; then
            echo "${candidate}"
            return 0
        fi
    done
    return 1
}

PYTHON_BIN="$(find_python)" || {
    echo "ERROR: 未找到 Python 3，无法运行 log_adapter.py" >&2
    exit 1
}

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/log_adapter.py" "$@"
