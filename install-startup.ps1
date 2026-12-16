# Runs the LED sign web service now and every time you log in to Windows.
# Re-running this replaces the task. To remove it:
#   Unregister-ScheduledTask -TaskName "LED Sign" -Confirm:$false

$dir = $PSScriptRoot
$pythonw = Join-Path $dir ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Error "No .venv found. Run: python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt"
    exit 1
}

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "server.py" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "LED Sign" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Web service for the LED scrolling sign: http://127.0.0.1:8765" -Force | Out-Null
Start-ScheduledTask -TaskName "LED Sign"
Write-Output "LED Sign service installed and started: http://127.0.0.1:8765"
