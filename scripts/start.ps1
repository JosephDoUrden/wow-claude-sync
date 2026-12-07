<#
.SYNOPSIS
  Starts the companion server (through the autostart task if it is installed) and opens the dashboard.
#>
[CmdletBinding()]
param([string]$TaskName = "ClaudeSyncCompanion", [switch]$NoBrowser)
$Root = Split-Path -Parent $PSScriptRoot
$port = 8137
$cfgPath = Join-Path $Root "config.json"
if (Test-Path $cfgPath) { $c = Get-Content $cfgPath -Raw | ConvertFrom-Json; if ($c.port) { $port = $c.port } }

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
  Start-ScheduledTask -TaskName $TaskName
} else {
  $py = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
  if (-not $py) { $py = (Get-Command python).Source }
  Start-Process -FilePath $py -ArgumentList "`"$Root\companion\server.py`" --port $port" -WorkingDirectory $Root -WindowStyle Hidden
}
Start-Sleep -Seconds 1
if (-not $NoBrowser) { Start-Process "http://localhost:$port" }
Write-Host "http://localhost:$port"
