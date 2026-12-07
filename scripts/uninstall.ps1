<#
.SYNOPSIS
  Removes the autostart task. With -RemoveAddon also deletes the add-on, with -RemoveData the local database and config.
  Your SavedVariables (the add-on's data inside the game's WTF folder) are never touched.
#>
[CmdletBinding()]
param(
  [string]$TaskName = "ClaudeSyncCompanion",
  [switch]$RemoveAddon,
  [switch]$RemoveData
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
  Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
  Write-Host "Removed task '$TaskName'."
} else {
  Write-Host "Task '$TaskName' is not registered."
}

$cfgPath = Join-Path $Root "config.json"
if ($RemoveAddon) {
  if (Test-Path $cfgPath) {
    $cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
    $addon = Join-Path $cfg.wow_path "$($cfg.flavour)\Interface\AddOns\ClaudeSync"
    if (Test-Path $addon) { Remove-Item -Recurse -Force $addon; Write-Host "Removed $addon." }
  } else {
    Write-Host "config.json not found: remove Interface\AddOns\ClaudeSync from your game folder by hand."
  }
}
if ($RemoveData) {
  foreach ($p in @((Join-Path $Root "data"), $cfgPath, (Join-Path $Root "server.log"))) {
    if (Test-Path $p) { Remove-Item -Recurse -Force $p; Write-Host "Removed $p." }
  }
}
