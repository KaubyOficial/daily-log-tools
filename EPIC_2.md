# Epic 2 — Integração Obsidian + Estrutura por Setores Fixos

> Salvo em 2026-05-08. **Status: ✅ implementado e validado em 2026-05-09.**
> Pré-requisito: Epic 1 em produção (✅ desde 2026-05-07).
>
> **Smoke tests:**
> - Modo A (Obsidian existe, todos checkboxes vazios) em 2026-05-08 → A+B em 64s, checker aprovou sem mudanças, 6 setores omitidos por estarem vazios, bucket "Outras" populado.
> - Modo B (Obsidian ausente) em 2026-05-09 → A+B em 46s, aviso ⚠️ presente, agrupamento por tema livre.

## Goal
Trazer o vault **`Documents\LOG-FILES\`** (Obsidian dedicado pra log diário) pra dentro do daily log automático,
de forma que o log seja organizado pelos **setores fixos** definidos pelo usuário,
e que cada checkbox `[x]` seja enriquecido com o trace técnico correspondente do Claude Code.

## Por quê
- O JSONL do Claude Code captura **só o que rola no PC com o assistente**.
- O Obsidian captura **tudo** (gravar vídeo, thumbnail, vendas, marketing, financeiro, off-PC).
- Combinando os dois: log de verdade do dia, sem buracos.

---

## Decisões locked (perguntas + respostas — sessão 2026-05-08)

| # | Pergunta | Resposta |
|---|----------|----------|
| 1 | Tarefas Obsidian `[ ]` não concluídas → seção própria ou Pendências? | **Pendências ao fim do dia** |
| 2 | JOURNALING DIURNO (intenção do dia) → Decisões? Cabeçalho próprio? Ignorar? | **Ignorar** |
| 3 | JOURNALING NOTURNO (reflexão) → seção própria? Ignorar? | **Ignorar** |
| 4 | NOTAS section → "## Notas livres" ou injetar sem seção? | **Virar `## Notas livres`** |
| 5 | Quando Obsidian não existe pro dia → 4 seções atuais ou genérica? | **4 seções atuais + aviso "Obsidian não foi preenchido neste dia"** |

**JOURNALING e DIÁRIO DE GRATIDÃO ficam fora do log** (consequência das respostas 2 e 3).

---

## Setores fixos (do `2026-05-08.md` em diante)

Usar **exatamente** esta ordem no log:

1. `GERENCIA E PLANEJAMENTO`
2. `MDA`
3. `CONTEÚDO (REDE F)`
4. `CONTEÚDO (SHORTS)`
5. `OPERAÇÕES`
6. `LEGAL, FISCAL, FINANCEIRA E CONTABIL`

Se o Obsidian de algum dia tiver setor extra (improvável), preserva-lo no fim antes do bucket "Outras atividades técnicas".

---

## Estrutura final do log

### Caso A — Obsidian existe pro dia

```
# YYYY-MM-DD — Log diário

## Atividades concluídas

### GERENCIA E PLANEJAMENTO
- [x] <tarefa Obsidian marcada [x]>
  ↳ via /comando: detalhe técnico do Claude Code (matching semântico)
- [x] <outra tarefa>
  ↳ (sem trace técnico — feito fora do Claude)

### MDA
- [x] ...
  ↳ ...

### CONTEÚDO (REDE F)
### CONTEÚDO (SHORTS)
### OPERAÇÕES
### LEGAL, FISCAL, FINANCEIRA E CONTABIL

### Outras atividades técnicas (não planejadas no Obsidian)
- <atividades Claude que não casaram com nenhum [x]>

## Arquivos/projetos tocados
- ...

## Decisões importantes
- ...

## Pendências ao fim do dia
- [ ] <não concluídas do Obsidian, agrupadas mentalmente por setor>
- <pendências históricas mantidas>

## Notas livres            ← omite a seção inteira se NOTAS estiver vazia
- <conteúdo da NOTAS do Obsidian>
```

### Caso B — Obsidian não existe pro dia

```
# YYYY-MM-DD — Log diário

## Atividades concluídas

> ⚠️ Obsidian não foi preenchido neste dia.

### <Tema/Sessão livre> (igual ao Epic 1)
- ...

## Arquivos/projetos tocados
## Decisões importantes
## Pendências ao fim do dia
```

(Nesse fallback NÃO força os 6 setores fixos — mantém agrupamento por tema livre como Epic 1.)

---

## Stories

### Story 2.1 — Parser do vault LOG-FILES
**Arquivo:** novo módulo dentro de `update_log.py` (ou `obsidian_parser.py` se ficar grande).

**Vault dedicado** (separado do `Minha Mente` — não usar o vault antigo):
```
C:\Users\Administrador\Documents\LOG-FILES\{YYYY}\{M} - *\{YYYY-MM-DD}.md
```
Notas:
- `M` é mês sem zero à esquerda (1, 2, ..., 12).
- **Parser olha só o número do mês** — usa glob `f"{m} - *"` e ignora o nome (MAY, JUNE, JULY, etc.). Tolera mudança de idioma ou typo no nome do mês.
- Formato do arquivo: `YYYY-MM-DD.md` (mesmo nome do daily log canônico — sem fallback).
- Encoding: UTF-8.

**Extrai do arquivo:**
- Por setor (regex `^### (.+)$`):
  - `[x]` → checkbox concluído (texto após o checkbox)
  - `[ ]` → checkbox aberto
- Seção `## NOTAS` → texto livre até a próxima `##` ou fim de arquivo
- Seções `## JOURNALING` e `**DIÁRIO DE GRATIDÃO**` → **descartar** (resposta 2/3)
- Seção `## PLANO DIÁRIO` é o container principal dos setores

**Saída (struct passada pro writer):**
```json
{
  "exists": true,
  "sectors": [
    {"name": "GERENCIA E PLANEJAMENTO", "done": ["..."], "open": ["..."]},
    {"name": "MDA", "done": [], "open": ["..."]},
    ...
  ],
  "notas": "<texto livre ou ''>"
}
```

Se path não existe: `{"exists": false}`.

---

### Story 2.2 — Plumbing
Em `collect_day()` (ou função paralela), chamar parser Obsidian e anexar resultado ao payload do writer:

```python
payload = {
    "date": target_date.isoformat(),
    "sessions": sessions,
    "obsidian": parse_obsidian(target_date),  # novo
}
```

---

### Story 2.3 — Writer A com setores fixos + matching semântico

**Modificar `WRITER_SYSTEM`** pra incluir:

1. **Modo A** (obsidian.exists = true): seguir estrutura Caso A acima, com 6 setores fixos na ordem definida.
2. **Modo B** (obsidian.exists = false): manter comportamento atual (Epic 1) + linha de aviso.
3. **Regra de matching semântico** (modo A):
   - Cada `[x]` do Obsidian é um item principal.
   - Atividades do Claude Code (sessions) que **se encaixam semanticamente** num `[x]` viram sub-bullet `↳`.
   - Exemplo de match válido: `/roteiro` ↔ "Fazer roteiro base" (CONTEÚDO REDE F).
   - `[x]` sem match: `↳ (sem trace técnico — feito fora do Claude)`.
   - Atividade Claude sem match: vai pro bucket `### Outras atividades técnicas (não planejadas no Obsidian)`.
4. **Pendências ao fim do dia** recebe:
   - Todos os `[ ]` (não marcados) do Obsidian, agrupados por setor inline (ex: `- [ ] (MDA) reorganizar campanha X`).
   - Pendências históricas continuam sendo deduzidas pelo writer como hoje.
5. **Notas livres**: se `obsidian.notas` não-vazio, criar seção `## Notas livres` no final, copiando conteúdo (com leve normalização de espaços).
   Se vazio: omitir seção.
6. **JOURNALING e GRATIDÃO**: explicitar no system prompt que são lixo — nunca aparecer no log.

---

### Story 2.4 — Checker B com validação de setores

**Modificar `CHECKER_SYSTEM`** pra validar:

1. Estrutura Caso A vs Caso B correta dado `obsidian.exists`.
2. Em Caso A: 6 setores fixos na ordem certa, mesmo que vazios (omitir setor vazio é OK; ordem dos presentes não pode bagunçar).
3. **Matching não inventado**: se draft fala `↳ via /roteiro` num `[x]` "X", verificar que a session realmente tem `/roteiro` E que faz sentido casar com X.
4. `## Notas livres` só existe se `obsidian.notas` não-vazio, e conteúdo é fiel.
5. JOURNALING/GRATIDÃO **nunca** vazaram pro log.
6. `[ ]` do Obsidian estão em Pendências.

---

### Story 2.5 — Fallback graceful (Obsidian ausente)
Já coberto pela bifurcação Caso A/Caso B nos prompts. Story formal pra não esquecer:
- Quando `obsidian.exists = false`: writer adiciona `> ⚠️ Obsidian não foi preenchido neste dia.` logo abaixo de `## Atividades concluídas` e segue com agrupamento por tema livre (Epic 1).
- Checker valida que esse aviso está presente.

---

### Story 2.6 — Smoke test
```powershell
python update_log.py --date 2026-05-08 --out _test_epic2.md --force
```
- Validar visualmente:
  - 6 setores fixos aparecem (mesmo que `08-05-26.md` esteja praticamente vazio hoje).
  - Atividades do Claude de hoje (Epic 2 planning, narração, etc.) caem em "Outras atividades técnicas (não planejadas)".
  - Aviso de Obsidian ausente **não** aparece (porque o arquivo existe).
  - JOURNALING/GRATIDÃO **não** aparecem.
- Se OK: rodar sem `--out` pra promover, ou esperar próximo cron.

---

## Custos
- Writer A: +~2k tokens (payload Obsidian + instruções de setores). Negligível.
- Checker B: +~2k tokens (mesma razão). Negligível.
- Total Epic 2: zero $$$ (continua na assinatura).

## Riscos / pontos de atenção
- **Nome do mês na pasta varia** (MAY/MAIO/typo): parser usa glob `{M} - *` e ignora o nome — só o número conta.
- **Setor inexistente no Obsidian** (vazio): omitir seção no log em vez de listar 6 vazios.
- **Tarefa Obsidian de setor extra** (não previsto): mantê-la em sua seção própria, fora dos 6 fixos, antes de "Outras atividades técnicas".
- **Matching ruim do writer**: checker B revisa. Se virar problema recorrente, mover matching pra heurística (Levenshtein/keyword).

---

## Próximo passo
Quando o usuário disser "implementa Epic 2", seguir as 6 stories em ordem. Smoke test no `2026-05-08` antes de promover.
