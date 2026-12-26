# Schedules the daily tender run on this PC (Windows Task Scheduler), for the current user, without a window.
#   .\scripts\schedule_daily.ps1               every day at 09:00; the portal opens at 07:30
#   .\scripts\schedule_daily.ps1 -At 10:30     another time
#   .\scripts\schedule_daily.ps1 -Remove
# Needs you to be logged in (Docker Desktop does too). If the PC was off or asleep at that time, it runs as soon as it can.
param([string]$At = "09:00", [switch]$Remove)
$ErrorActionPreference = "Stop"
$name = "Knowledge graph - daily tenders"
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; "Removed: $name"; return }

$folder = Split-Path $PSScriptRoot -Parent
$python = Join-Path $folder ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { throw "Not found: $python. Run 'uv sync' in $folder first." }
$action = New-ScheduledTaskAction -Execute $python -Argument "-m tenders.daily" -WorkingDirectory $folder
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 20)
$who = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $who -Force `
    -Description "Collects new tenders, reads them and refreshes the knowledge graph. Logs: $folder\logs" | Out-Null
Get-ScheduledTask -TaskName $name | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
