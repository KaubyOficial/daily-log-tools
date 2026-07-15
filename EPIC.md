# Epic 1 — Automação do Daily Log + Dashboard Visual

> Salvo em 2026-05-07. Status: em execução.

## Goal
Zerar tokens e esforço manual na criação dos daily logs, e prover visualização agregada (heatmap + timeline + conteúdo) de toda a história de logs.

## Background
- Reconstrução manual via subagente custa ~70k tokens / ~18min por catch-up.
- Logs ficam órfãos quando esqueço de pedir.
- 30+ arquivos `.md` sem visão agregada.

## Decisões locked
- **Arquitetura:** heurística determinística + pipeline LLM A→B (writer + checker)
- **Modelos:** A = Haiku 4.5, B = Sonnet 4.6 (B precisa ser ≥ A em capacidade)
- **Auth:** subprocess `claude -p` (assinatura) — zero API key, zero custo extra
- **Trigger:** Windows Task Scheduler 02:00 BRT processa dia anterior
- **Visual:** heatmap + timeline lado a lado, conteúdo inline abaixo

## Architecture
```
C:\Users\Administrador\Documents\CLAUDE CODE\daily-log-tools\
├── EPIC.md                  # este arquivo
├── update_log.py            # parser determinístico + writer A + checker B
├── generate_dashboard.py    # gera dashboard.html
├── run_daily.ps1            # wrapper que chama os 2 (Task Scheduler)
├── install_scheduler.ps1    # one-time setup
├── requirements.txt         # markdown
├── last_run.log             # log da última execução (rotativo)
└── dashboard.html           # output, abre via file://
```

Logs canônicos continuam em `~/.claude/projects/.../memory/daily_log/YYYY-MM-DD.md`.

## Pipeline A→B
```
heuristic_data (JSON, determinístico, free)
        │
        ├─→ A (Haiku 4.5): "escreva o log a partir destes dados"
        │       │
        │       ▼
        │    draft_md
        │       │
        ├──┐    │
        ▼  ▼    ▼
       B (Sonnet 4.6): "valide draft contra os dados, corrija inveções, devolva final"
                │
                ▼
        final_md → daily_log/YYYY-MM-DD.md
```

## Stories

### Story 1.1 — Estrutura base
- ACs: diretório criado; `requirements.txt` com `markdown>=3.5`; `pip install` ok; `claude --version` ok; `python --version` ok.

### Story 1.2 — Parser determinístico
- ACs: `collect_day(date)` retorna `[{prompts, tools, files, slash_commands}]`; filtra `<system-reminder>`, `[Request interrupted...]`, `tool_result`, `<command-name>`; UTC→BRT; truncamento (30 prompts/sessão, 300 chars/prompt, 20 files/sessão).

### Story 1.3a — Writer A
- ACs: `write_draft(date, sessions_data) -> str` via `subprocess.run([CLAUDE_BIN, "-p", "--model", "claude-haiku-4-5-20251001"], ...)`; prompt inclui tom + estrutura + payload + "use SÓ os dados"; timeout 90s; fallback heurístico em falha; loga exit code/stderr.

### Story 1.3b — Checker B
- ACs: `check_and_fix(date, sessions_data, draft_md) -> str` via Sonnet 4.6; prompt explícito "verifique e corrija inveções, devolva markdown final"; sempre retorna markdown pronto; Python loga diff A→B; flag `--no-checker` pula B; timeout 90s.

### Story 1.4 — CLI completa
- ACs: flags `--date`, `--force`, `--out`, `--writer-model`, `--checker-model`, `--no-checker`, `--no-llm`; default = ontem BRT; sem `claude` em PATH → erro claro; dia vazio → "Sem atividades registradas"; A falha → tenta B sozinho; B falha → salva A com warning.

### Story 1.5 — Dashboard generator
- ACs: lê `daily_log/YYYY-MM-DD.md`; intensidade = bullets `^\s*[-*]\s`; buckets 0/1-5/6-15/16-30/31+; range estendido seg→dom; markdown pré-renderizado server-side via `markdown` package.

### Story 1.6 — Layout HTML
- ACs: single file file://; topo heatmap 50% | timeline 50%; embaixo conteúdo full-width; click seleciona; load default = mais recente; paleta GitHub dark; tooltip hover; kbd nav ←/→.

### Story 1.7 — Wrapper PowerShell + Task Scheduler
- ACs: `run_daily.ps1` chama os 2 scripts em sequência; stdout/stderr → `last_run.log` rotativo (7 dias); `install_scheduler.ps1` registra "ClaudeCode-DailyLog"; trigger diário 02:00 BRT; `StartWhenAvailable=true`; `DontStopIfGoingOnBatteries=true`; valida `claude` antes de registrar.

### Story 1.8 — Smoke test
- ACs: `python update_log.py --date 2026-05-05 --out _test.md` roda; diff manual vs canônico cobre 80%+ dos temas; `python generate_dashboard.py` gera HTML; browser confirma 3 critérios visuais.

### Story 1.9 — Lapidação
- ACs: docstrings em cada script; atalho `.lnk` desktop pra dashboard; MEMORY.md atualizado (projeto + feedback de operação); `Get-ScheduledTask -TaskName "ClaudeCode-DailyLog"` retorna; append no `2026-05-07.md` com a atividade.

## Definition of Done
- [ ] 9 stories com ACs verdes
- [ ] Task Scheduler validado
- [ ] Dashboard aberto e navegável
- [ ] MEMORY.md atualizado
- [ ] Quota da assinatura confirmada como única fonte de uso (zero API key)
- [ ] Próxima vez que pedir "log dos últimos dias" → trabalho é zero

## Risks
| Risco | Mitigação |
|---|---|
| Haiku inventa atividade | Prompt explícito "use SÓ dados" + checker B valida |
| `claude` não em PATH no Task Scheduler | `install_scheduler.ps1` valida; full path como fallback |
| PC desligado às 02:00 | `StartWhenAvailable=true` |
| Subprocess trava | Timeout 90s + fallback |
| Dashboard pesa com 100+ dias | `overflow-x: auto` no heatmap |

## Out of Scope (V1)
Sync cloud, edição inline, filtros, mobile, PDF export, SessionEnd hook do Claude Code.
