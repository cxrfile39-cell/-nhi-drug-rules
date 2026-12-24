# 登錄每天 09:10 的工作排程（電腦當時沒開，開機後會補跑）
$s = Join-Path $PSScriptRoot "update.ps1"
$a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$s`""
$t = New-ScheduledTaskTrigger -Daily -At "09:10"
$o = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "NHI-drug-rules" -Action $a -Trigger $t -Settings $o -Force | Out-Null
Write-Host "已登錄工作排程 NHI-drug-rules（每天 09:10）"
