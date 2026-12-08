# Registers the "ato hub garmin" task: every hour 06:00-22:00, only while you're signed in
# (it uses garmin-givemydata's saved browser sign-in and your Credential Manager entry).
#
#   .\install-task.ps1              install or update
#   .\install-task.ps1 -Uninstall   remove
param(
    [switch]$Uninstall,
    [string]$Python = (Join-Path $HOME 'garmin-givemydata\venv\Scripts\pythonw.exe')
)
$ErrorActionPreference = 'Stop'
$name = 'ato hub garmin'

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    "removed '$name'"
    return
}

$script = Join-Path $PSScriptRoot 'hub_garmin.py'
if (-not (Test-Path $Python)) { throw "python not found at $Python (pass -Python)" }
if (-not (Test-Path $script)) { throw "hub_garmin.py not found next to this script" }

$action = New-ScheduledTaskAction -Execute $Python -Argument "`"$script`"" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Daily -At 06:00
# local time with no offset, so it stays 06:00 through BST / GMT changes
$trigger.StartBoundary = (Get-Date -Hour 6 -Minute 0 -Second 0).ToString('yyyy-MM-ddTHH:mm:ss')
# repeat hourly for 16h05m so the 22:00 run is included
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 06:00 -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Hours 16 -Minutes 5)).Repetition
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description 'ato hub: garmin calendar, runs and readiness -> hub sync Worker (see ato-life/hub/garmin-job/README.md)' -Force | Out-Null
"installed '$name': hourly 06:00-22:00. log: $env:LOCALAPPDATA\ato-hub-garmin\job.log"
