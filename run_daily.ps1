# Wrapper diário: chama update_log.py --backfill + generate_dashboard.py
# Rodado pelo Windows Task Scheduler em 2 triggers: daily 02:00 BRT + AtLogOn (com delay 5min).
# --backfill varre todos os dias faltando entre o último log e ontem (cap: 14 dias),
# então mesmo se a task perder 1+ dias seguidos, ela recupera sozinha no próximo gatilho.
# Output vai pra last_run.log (rotativo, mantém ~200KB).

$ErrorActionPreference = 'Continue'
$ToolsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogFile = Join-Path $ToolsDir 'last_run.log'

# PATH: garante que npm global bin (claude.cmd) está acessível
$env:PATH = "$env:APPDATA\npm;$env:PATH"
# Força stdout do Python pra UTF-8
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

# Rotação: se last_run.log > 200 KB, descarta o anterior
if ((Test-Path $LogFile) -and ((Get-Item $LogFile).Length -gt 200KB)) {
    $archive = Join-Path $ToolsDir 'last_run.archive.log'
    Move-Item -Path $LogFile -Destination $archive -Force
}

function Write-Stamp($msg) {
    $stamp = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    $line = "[$stamp] [wrapper] $msg"
    Write-Host $line
    [System.IO.File]::AppendAllText($LogFile, $line + "`r`n", [System.Text.Encoding]::UTF8)
}

Write-Stamp "=== run_daily.ps1 start ==="

# 1) Atualiza logs faltando (default cap: 14 dias retroativos). Python já escreve seus próprios eventos
# em last_run.log via update_log.log_line() — não duplicamos aqui.
# Sem 2>&1 (corrompe encoding em PS 5.1).
Write-Stamp "[step] update_log.py --backfill"
& python (Join-Path $ToolsDir 'update_log.py') --backfill | Out-Null
$exitUpdate = $LASTEXITCODE
Write-Stamp "[step] update_log exit=$exitUpdate"

# 2) Re-gera dashboard. Esse não escreve em arquivo, mas só imprime "[ok] N dias..."
# Não nos importa duplicar.
Write-Stamp "[step] generate_dashboard.py"
& python (Join-Path $ToolsDir 'generate_dashboard.py') | Out-Null
$exitDash = $LASTEXITCODE
Write-Stamp "[step] generate_dashboard exit=$exitDash"

Write-Stamp "=== run_daily.ps1 end ==="

if ($exitUpdate -ne 0 -or $exitDash -ne 0) { exit 1 } else { exit 0 }
