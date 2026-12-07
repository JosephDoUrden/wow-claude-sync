<#
.SYNOPSIS
  Installs the ClaudeSync add-on and the local companion server (Windows).

.DESCRIPTION
  Safe to run again: every step is idempotent.
    1. Finds Python 3.10+ and your World of Warcraft folder.
    2. Writes config.json.
    3. Copies addon\ClaudeSync into <WoW>\<flavour>\Interface\AddOns.
    4. Builds data\wow.sqlite from your installed QuestieDB (if Questie is installed).
    5. Downloads the icon list (file ID -> icon name) from wago.tools; images are fetched on demand later.
    6. Registers a per-user Task Scheduler task that starts the server at log-on, without a window.
    7. Checks http://localhost:<port>/api/health.
  Exit code 0 means everything worked; anything else means a step failed (the message says which).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -WowPath "D:\Games\World of Warcraft" -NoAutostart
#>
[CmdletBinding()]
param(
  [string]$WowPath,
  [string]$Flavour = "_forever_",
  [int]$Port = 8137,
  [string]$TaskName = "ClaudeSyncCompanion",
  [switch]$NoAutostart,
  [switch]$SkipDatabase,
  [switch]$SkipIcons,
  [switch]$NoBrowser
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg) { Write-Host "    OK  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    !!  $msg" -ForegroundColor Yellow }
function Fail($msg, $code = 1) { Write-Host "    XX  $msg" -ForegroundColor Red; exit $code }

# 1. Python ------------------------------------------------------------------
Step "Looking for Python 3.10 or newer"
$python = $null
foreach ($cand in @(@("py", "-3"), @("python"), @("python3"))) {
  $exe = $cand[0]; $pre = @($cand | Select-Object -Skip 1)
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
  try {
    $out = & $exe @pre -c "import sys; print(sys.executable); print(sys.version_info >= (3, 10))" 2>$null
    if ($LASTEXITCODE -eq 0 -and $out.Count -ge 2 -and $out[1] -eq "True") { $python = $out[0].Trim(); break }
  } catch { }
}
if (-not $python) {
  Fail "Python 3.10+ was not found. Install it (for example: winget install Python.Python.3.12), then run this again." 2
}
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }
Ok $python

# 2. World of Warcraft folder -----------------------------------------------
Step "Looking for World of Warcraft ($Flavour)"
$cfgPath = Join-Path $Root "config.json"
if (-not $WowPath -and (Test-Path $cfgPath)) {
  try { $WowPath = (Get-Content $cfgPath -Raw | ConvertFrom-Json).wow_path } catch { }
}
if (-not $WowPath -or -not (Test-Path (Join-Path $WowPath $Flavour))) {
  $WowPath = $null
  $drives = Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Root -match '^[A-Z]:\\$' } | ForEach-Object { $_.Root }
  foreach ($d in $drives) {
    foreach ($rel in @("Program Files (x86)\World of Warcraft", "Program Files\World of Warcraft", "World of Warcraft",
                       "Games\World of Warcraft", "Battle.net\World of Warcraft", "Blizzard\World of Warcraft")) {
      $p = Join-Path $d $rel
      if (Test-Path (Join-Path $p $Flavour)) { $WowPath = $p; break }
    }
    if ($WowPath) { break }
  }
}
if (-not $WowPath) {
  Fail "Could not find a World of Warcraft folder containing '$Flavour'. Run again with -WowPath ""<folder that contains $Flavour>""." 3
}
$game = Join-Path $WowPath $Flavour
$addons = Join-Path $game "Interface\AddOns"
Ok $game

# 3. config.json -------------------------------------------------------------
Step "Writing config.json"
$cfg = [ordered]@{ wow_path = $WowPath; flavour = $Flavour; port = $Port }
[IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
Ok $cfgPath

# 4. Add-on ------------------------------------------------------------------
Step "Installing the ClaudeSync add-on"
try {
  New-Item -ItemType Directory -Force -Path $addons | Out-Null
  $dest = Join-Path $addons "ClaudeSync"
  $isNew = -not (Test-Path $dest)
  New-Item -ItemType Directory -Force -Path $dest | Out-Null
  Copy-Item -Path (Join-Path $Root "addon\ClaudeSync\*") -Destination $dest -Recurse -Force
  Ok $dest
  if ($isNew) { Warn "New add-on: restart the game client completely (a /reload is not enough the first time)." }
} catch {
  Fail "Could not copy the add-on into $addons ($($_.Exception.Message)). Run PowerShell as administrator, or copy addon\ClaudeSync there by hand." 4
}

# 5. Game database -----------------------------------------------------------
if ($SkipDatabase) {
  Step "Skipping the game database (-SkipDatabase)"
} else {
  Step "Building the game database from QuestieDB (about a minute)"
  $toc = Get-ChildItem -Path (Join-Path $addons "QuestieDB") -Filter "QuestieDB_*.toc" -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $toc) {
    Warn "QuestieDB not found. Install the Questie add-on and run this again to get quest givers, targets and coordinates. Everything else works without it."
  } else {
    $dbPath = Join-Path $Root "data\wow.sqlite"
    if ((Test-Path $dbPath) -and ((Get-Item $dbPath).LastWriteTime -gt $toc.LastWriteTime)) {
      Ok "data\wow.sqlite is already up to date"
    } else {
      & $python (Join-Path $Root "companion\build_db.py") --toc $toc.FullName
      if ($LASTEXITCODE -ne 0) { Fail "Building the game database failed (see the output above)." 5 }
      Ok "data\wow.sqlite"
    }
  }
}

# 6. Icons -------------------------------------------------------------------
if ($SkipIcons) {
  Step "Skipping icons (-SkipIcons)"
} else {
  Step "Downloading the icon list from wago.tools (about 10 MB, once a month)"
  $iconMap = Join-Path $Root "data\icons.json"
  if ((Test-Path $iconMap) -and ((Get-Item $iconMap).LastWriteTime -gt (Get-Date).AddDays(-30))) {
    Ok "data\icons.json is recent"
  } else {
    & $python (Join-Path $Root "companion\icons.py")
    if ($LASTEXITCODE -ne 0) { Warn "Could not download the icon list; the dashboard works without icons. Run this again later." }
    else { Ok "data\icons.json" }
  }
}

# 7. Autostart ---------------------------------------------------------------
$server = Join-Path $Root "companion\server.py"
if ($NoAutostart) {
  Step "Skipping autostart (-NoAutostart)"
  Warn "Start the server yourself with: python companion\server.py"
} else {
  Step "Registering Task Scheduler task '$TaskName' (starts at log-on, no window)"
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  }
  $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  if ($busy) {
    Start-Sleep -Seconds 1
    $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($busy) { Fail "Port $Port is already in use by another program (PID $($busy[0].OwningProcess)). Run again with -Port <another port>." 6 }
  }
  $action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$server`" --port $Port" -WorkingDirectory $Root
  $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -StartWhenAvailable
  $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
  Register-ScheduledTask -TaskName $TaskName -Description "ClaudeSync companion server: http://localhost:$Port" `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
  Start-ScheduledTask -TaskName $TaskName
  Ok "task registered and started"

  # 8. Health check ----------------------------------------------------------
  Step "Checking http://localhost:$Port/api/health"
  $health = $null
  for ($i = 0; $i -lt 20 -and -not $health; $i++) {
    Start-Sleep -Milliseconds 500
    try { $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2 } catch { }
  }
  if (-not $health) { Fail "The server did not answer. See server.log in $Root." 7 }
  $dbInfo = if ($health.database) { "$($health.database.quests) quests in the database" } else { "no game database" }
  Ok "server $($health.version) is up: $dbInfo, $($health.icons) icons, $($health.characters) character(s) with data"
}

Write-Host ""
Write-Host "Done. Dashboard: http://localhost:$Port" -ForegroundColor Green
Write-Host "Next: start (or fully restart) the game, enable 'Claude Sync' in the AddOns list, log in and type /reload."
if (-not $NoBrowser -and -not $NoAutostart) { Start-Process "http://localhost:$Port" }
exit 0
