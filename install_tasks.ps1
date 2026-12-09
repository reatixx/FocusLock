# Creates Task Scheduler tasks for FocusLock from the schedule in config.json.
# Re-run after any schedule change: existing FocusLock tasks are removed and recreated.
$cfg = Get-Content "$PSScriptRoot\config.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$py = (Get-Command pythonw.exe -ErrorAction Stop).Source  # pythonw from PATH

Get-ScheduledTask -TaskName "FocusLock *" -ErrorAction SilentlyContinue | Unregister-ScheduledTask -Confirm:$false

foreach ($p in $cfg.slots.PSObject.Properties) {
    $name = "FocusLock $($p.Name)"
    $triggers = @()
    $desc = @()
    foreach ($s in $p.Value.schedule) {
        if ($s.days -contains "daily") {
            $triggers += New-ScheduledTaskTrigger -Daily -At $s.time
            $desc += "daily $($s.time)"
        } else {
            $triggers += New-ScheduledTaskTrigger -Weekly -DaysOfWeek $s.days -At $s.time
            $desc += "$($s.days -join ', ') $($s.time)"
        }
    }
    $a = New-ScheduledTaskAction -Execute $py -Argument "-X utf8 `"$PSScriptRoot\focus.py`" run $($p.Name)" -WorkingDirectory $PSScriptRoot
    $st = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 12) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $name -Action $a -Trigger $triggers -Settings $st -Description $p.Value.title | Out-Null
    "$name ($($p.Value.minutes) min, $($p.Value.title)): $($desc -join '; ')"
}

# Catch-up: a slot whose time passed while the PC was asleep is skipped by the scheduler.
# After wake-up (Power-Troubleshooter event 1) and at logon catchup.py starts it if at most 2 h late.
$evClass = Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace Root/Microsoft/Windows/TaskScheduler
$wake = New-CimInstance -CimClass $evClass -ClientOnly
$wake.Enabled = $true
$wake.Delay = "PT1M"
$wake.Subscription = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and EventID=1]]</Select></Query></QueryList>'
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = "PT1M"
$a = New-ScheduledTaskAction -Execute $py -Argument "-X utf8 `"$PSScriptRoot\catchup.py`"" -WorkingDirectory $PSScriptRoot
$st = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "FocusLock catchup" -Action $a -Trigger @($wake, $logon) -Settings $st -Description "Start slots missed while the PC was asleep (up to 2 h late)" | Out-Null
"FocusLock catchup: after wake-up and at logon"
