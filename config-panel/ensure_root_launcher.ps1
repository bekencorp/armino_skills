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

# 在工作空间根目录幂等生成配置面板便捷入口 armino_ai_coding_config.cmd。
# 与 ensure_root_launcher.sh 对齐，供 open_config.ps1 等 skill 共享调用。
param(
    [Parameter(Mandatory = $true)]
    [string]$WorkspaceDir
)

$ErrorActionPreference = "Stop"
$RootLauncher = Join-Path $WorkspaceDir "armino_ai_coding_config.cmd"

if (Test-Path -LiteralPath $RootLauncher) {
    return
}

$launcherBody = @'
@echo off
rem ARMINO AI coding config panel shortcut (auto-generated on first open; safe to delete/commit).
rem Double-click, or run: armino_ai_coding_config.cmd [-Focus bkfil] [-Oneshot] [-Port N] [-NoBrowser]
setlocal
set "ROOT=%~dp0"
set "WORKSPACE_DIR=%ROOT%"
set "TARGET="
for %%D in (.cursor .claude .openclaw .agent) do (
  if not defined TARGET if exist "%ROOT%%%D\skills\config-panel\open_config.ps1" set "TARGET=%ROOT%%%D\skills\config-panel\open_config.ps1"
  if not defined TARGET if exist "%ROOT%%%D\skills\armino_skills\config-panel\open_config.ps1" set "TARGET=%ROOT%%%D\skills\armino_skills\config-panel\open_config.ps1"
)
if not defined TARGET (
  echo ERROR: config-panel\open_config.ps1 not found. Make sure config-panel is installed in this workspace.
  echo.
  pause
  exit /b 1
)
set "PS=powershell"
where pwsh >nul 2>nul && set "PS=pwsh"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%TARGET%" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" ( echo. & pause )
exit /b %RC%
'@

try {
    Set-Content -LiteralPath $RootLauncher -Value $launcherBody -Encoding Ascii
    Write-Host "[INFO] Created workspace launcher: $RootLauncher"
    Write-Host "[INFO] You can double-click armino_ai_coding_config.cmd next time."
} catch {
    Write-Warning "Failed to create workspace launcher at ${RootLauncher}: $_"
}
