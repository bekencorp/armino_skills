# Copyright 2026 BEKEN Corporation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

<#
.SYNOPSIS
  Open the armino_ai_coding.env visual config panel (Windows launcher).
.DESCRIPTION
  Starts serve_config.py, opens the browser, and waits for the service to exit.
  Save this file as UTF-8 with BOM so Windows PowerShell 5.1 parses it correctly.
.PARAMETER Focus
  Focus group on open: chip / sdk / bkfil / flash / log
.PARAMETER Oneshot
  Exit after save or cancel (for skill automation)
.PARAMETER Port
  Listen port (0 = random)
.PARAMETER NoBrowser
  Print URL only; do not open a browser
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File open_config.ps1 -Focus bkfil -Oneshot
#>
[CmdletBinding()]
param(
    [string]$Focus = "",
    [switch]$Oneshot,
    [int]$Port = 0,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

function Resolve-ScriptDirectory {
    if ($PSScriptRoot) { return $PSScriptRoot }
    if ($PSCommandPath) { return (Split-Path -Parent -LiteralPath $PSCommandPath) }
    $invPath = $MyInvocation.MyCommand.Path
    if ($invPath) { return (Split-Path -Parent -LiteralPath $invPath) }
    return $null
}

function Find-WorkspaceRootFrom {
    param([string]$StartDir)
    if (-not $StartDir) { return $null }
    $probe = $StartDir
    while ($probe) {
        if (Test-Path ([System.IO.Path]::Combine($probe, "armino_ai_coding.env"))) { return $probe }
        foreach ($marker in @(".cursor", ".claude", ".openclaw", ".agent")) {
            if (Test-Path ([System.IO.Path]::Combine($probe, $marker, "skills"))) { return $probe }
        }
        $parent = Split-Path $probe -Parent
        if (-not $parent -or $parent -eq $probe) { break }
        $probe = $parent
    }
    return $null
}

function Test-LiteralPathSafe {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    return Test-Path -LiteralPath $Path
}

$ScriptDir = Resolve-ScriptDirectory
if (-not $ScriptDir) {
    Write-Error "Cannot determine script directory. Run with: powershell -File open_config.ps1"
    exit 1
}

# Workspace root priority: WORKSPACE_DIR env > cwd walk-up > script dir walk-up > cwd
$WorkspaceDir = $null
$explicitWs = if ($env:WORKSPACE_DIR) { $env:WORKSPACE_DIR.Trim() } else { "" }
if ($explicitWs) {
    $WorkspaceDir = $explicitWs
} else {
    $WorkspaceDir = Find-WorkspaceRootFrom -StartDir (Get-Location).Path
    if (-not $WorkspaceDir) { $WorkspaceDir = Find-WorkspaceRootFrom -StartDir $ScriptDir }
    if (-not $WorkspaceDir) { $WorkspaceDir = (Get-Location).Path }
}
if (-not $WorkspaceDir) {
    Write-Error "Cannot determine workspace directory. Set WORKSPACE_DIR or run from workspace root."
    exit 1
}

$EnvFile = Join-Path $WorkspaceDir "armino_ai_coding.env"

# Idempotent workspace shortcut: armino_ai_coding_config.cmd
$ensureScript = Join-Path $ScriptDir "ensure_root_launcher.ps1"
if ((Test-LiteralPathSafe $ensureScript) -and $WorkspaceDir) {
    try {
        $null = Start-Process -FilePath "powershell.exe" -ArgumentList @(
            "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $ensureScript,
            "-WorkspaceDir", $WorkspaceDir
        ) -Wait -NoNewWindow
    } catch {
        Write-Warning "Failed to create workspace launcher: $_"
    }
}

# Python: prefer py -3, then python / python3
$Py = $null
$PyPrefix = @()
foreach ($cand in @("py", "python", "python3")) {
    if (Get-Command $cand -ErrorAction SilentlyContinue) {
        $Py = $cand
        if ($cand -eq "py") { $PyPrefix = @("-3") }
        break
    }
}
if (-not $Py) {
    Write-Error "python/py was not found. Please install Python 3 and add it to PATH."
    exit 1
}

$pyArgs = @()
$pyArgs += $PyPrefix
$pyArgs += [System.IO.Path]::Combine($ScriptDir, "serve_config.py")
$pyArgs += @("--env-file", $EnvFile, "--port", "$Port")
if ($Focus)   { $pyArgs += @("--focus", $Focus) }
if ($Oneshot) { $pyArgs += "--oneshot" }

$OutLog = $null
$ErrLog = $null

try {
    $OutLog = [System.IO.Path]::GetTempFileName()
    $ErrLog = [System.IO.Path]::GetTempFileName()
    $proc = Start-Process -FilePath $Py -ArgumentList $pyArgs -NoNewWindow -PassThru `
        -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog

    # Wait for serve_config.py to print CONFIG_PANEL_URL
    $url = ""
    for ($i = 0; $i -lt 50; $i++) {
        if (Test-LiteralPathSafe $OutLog) {
            $hit = Select-String -Path $OutLog -Pattern '^CONFIG_PANEL_URL:' -ErrorAction SilentlyContinue |
                Select-Object -First 1
            if ($hit) { $url = ($hit.Line -replace '^CONFIG_PANEL_URL:', '').Trim(); break }
        }
        if ($proc.HasExited) { break }
        Start-Sleep -Milliseconds 100
    }

    if ($url) {
        Write-Host "[INFO] Config panel started: $url"
        Write-Host "[INFO] Env file: $EnvFile"
        if (-not $NoBrowser) { Start-Process $url | Out-Null }
    } else {
        Write-Host "[WARN] Service started but URL was not captured. Check the output below."
    }

    $proc.WaitForExit()

    if (Test-LiteralPathSafe $OutLog) {
        Get-Content -LiteralPath $OutLog | ForEach-Object { Write-Host $_ }
    }
    if (Test-LiteralPathSafe $ErrLog) {
        $errText = Get-Content -LiteralPath $ErrLog -ErrorAction SilentlyContinue
        if ($errText) { $errText | ForEach-Object { Write-Host $_ } }
    }
    exit $proc.ExitCode
}
finally {
    foreach ($tmp in @($OutLog, $ErrLog)) {
        if (Test-LiteralPathSafe $tmp) {
            Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
        }
    }
}
