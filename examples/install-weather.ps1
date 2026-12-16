# Shows the weather on the LED sign, updated every 15 minutes and when you log in.
# It goes in slot 1 and the other slots are emptied, unless you pass -KeepOthers.
#   .\examples\install-weather.ps1 "Toronto"
#   .\examples\install-weather.ps1 "Ottawa, ON" -Slot 3 -KeepOthers -Minutes 30
# Re-running this replaces the task. What it does each time goes in weather.log.
# To remove it:
#   Unregister-ScheduledTask -TaskName "LED Sign weather" -Confirm:$false

param(
    [Parameter(Mandatory = $true)][string]$Place,
    [int]$Slot = 1,
    [switch]$KeepOthers,
    [int]$Minutes = 15,
    [switch]$Fahrenheit
)

$dir = Split-Path $PSScriptRoot -Parent
$pythonw = Join-Path $dir ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Error "No .venv found. Run: python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt"
    exit 1
}

$arguments = "examples\weather.py `"$Place`" --slot $Slot --log weather.log"
if ($KeepOthers) { $arguments += " --keep-others" }
if ($Fahrenheit) { $arguments += " --fahrenheit" }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $dir
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $Minutes)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = "PT1M"   # give the sign's service a minute to start first
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "LED Sign weather" -Action $action -Trigger @($every, $logon) `
    -Settings $settings -Principal $principal -Force `
    -Description "Puts the weather for $Place on the LED sign's slot $Slot every $Minutes minutes" | Out-Null
Start-ScheduledTask -TaskName "LED Sign weather"
Write-Output "Weather for $Place goes to slot $Slot every $Minutes minutes. Log: $dir\weather.log"
