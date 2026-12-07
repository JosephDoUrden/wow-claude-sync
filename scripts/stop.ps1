<#
.SYNOPSIS
  Stops the companion server until the next log-on (autostart stays installed).
#>
[CmdletBinding()]
param([string]$TaskName = "ClaudeSyncCompanion")
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
  Stop-ScheduledTask -TaskName $TaskName
  Write-Host "Stopped '$TaskName'. It starts again at your next log-on (scripts\uninstall.ps1 removes it)."
} else {
  Write-Host "Task '$TaskName' is not registered. If you started the server by hand, close it there."
}
