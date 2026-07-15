# Registra a tarefa "ClaudeCode-DailyLog" no Windows Task Scheduler.
# Rodar UMA VEZ. Pra desinstalar: Unregister-ScheduledTask -TaskName "ClaudeCode-DailyLog" -Confirm:$false

$ErrorActionPreference = 'Stop'
$ToolsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RunScript = Join-Path $ToolsDir 'run_daily.ps1'
$TaskName = 'ClaudeCode-DailyLog'

# 1) Validações
if (-not (Test-Path $RunScript)) {
    throw "run_daily.ps1 não encontrado em $ToolsDir"
}

$claude = Get-Command claude -ErrorAction SilentlyContinue
if (-not $claude) {
    Write-Warning "claude não encontrado no PATH atual. A tarefa pode falhar se o Task Scheduler tampouco herdar o PATH. run_daily.ps1 já adiciona %APPDATA%\npm — se for outro caminho, ajuste manualmente."
} else {
    Write-Host "claude OK em: $($claude.Source)"
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { throw "python não encontrado no PATH" }
Write-Host "python OK em: $($python.Source)"

# 2) Remove versão anterior se existir
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Tarefa existente encontrada — removendo antes de re-registrar..."
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

# 3) Define ação, trigger, settings
$Action = New-ScheduledTaskAction `
    -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$RunScript`"" `
    -WorkingDirectory $ToolsDir

# 2 triggers: diário às 02:00 + AtLogOn (delay 5min pra não pesar no boot).
# O AtLogOn cobre o caso da máquina estar suspensa/desligada às 02:00:
# assim que o usuário loga, a task dispara e o --backfill recupera tudo que ficou pra trás.
$TriggerDaily = New-ScheduledTaskTrigger -Daily -At '02:00'
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$TriggerLogon.Delay = 'PT5M'

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopIfGoingOnBatteries `
    -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

$Principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Description 'Atualiza daily logs faltando (--backfill) + regenera dashboard.html' `
    -Action $Action `
    -Trigger @($TriggerDaily, $TriggerLogon) `
    -Settings $Settings `
    -Principal $Principal | Out-Null

Write-Host ""
Write-Host "✅ Tarefa '$TaskName' registrada."
Write-Host "   Triggers: diário 02:00 + AtLogOn (delay 5min)"
Write-Host "   Modo:     --backfill (varre tudo entre último log e ontem, cap 14 dias)"
Write-Host "   Script:   $RunScript"
Write-Host ""
Write-Host "Pra rodar agora (teste): Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Pra desinstalar:         Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"
