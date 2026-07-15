"""Reconstrói/atualiza daily_log/YYYY-MM-DD.md a partir das sessões do Claude Code + vault LOG-FILES.

Pipeline:
  1) Parser determinístico extrai sessões da data (zero LLM)
  2) Parser do vault LOG-FILES (Obsidian) extrai PLANO DIÁRIO + NOTAS
  3) Writer A (Haiku 4.5 via `claude -p`) gera draft markdown
  4) Checker B (Sonnet 4.6 via `claude -p`) valida e corrige inveções
  5) Final salvo em memory/daily_log/YYYY-MM-DD.md

Uso:
  python update_log.py                          # processa ontem (BRT)
  python update_log.py --date 2026-05-05        # data específica
  python update_log.py --date 2026-05-05 --force
  python update_log.py --date 2026-05-05 --out _test.md
  python update_log.py --no-checker             # pula B, salva A
  python update_log.py --no-llm                 # heurística pura
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

# === Constantes (editar se mover paths) ====================================
SESSIONS_DIR = Path.home() / ".claude" / "projects" / "C--Users-Administrador-Documents-CLAUDE-CODE"
LOG_DIR = SESSIONS_DIR / "memory" / "daily_log"
TOOLS_DIR = Path(__file__).parent
RUN_LOG = TOOLS_DIR / "last_run.log"

# Vault Obsidian dedicado pra log diário (Epic 2)
OBSIDIAN_VAULT = Path(r"C:\Users\Administrador\Documents\LOG-FILES")

# Setores fixos do PLANO DIÁRIO (ordem importa — usa essa no log)
FIXED_SECTORS = [
    "GERENCIA E PLANEJAMENTO",
    "MDA",
    "CONTEÚDO (REDE F)",
    "CONTEÚDO (SHORTS)",
    "OPERAÇÕES",
    "LEGAL, FISCAL, FINANCEIRA E CONTABIL",
]

EXAMPLE_LOGS = ["2026-04-20.md", "2026-04-23.md"]  # referência de tom + estrutura completa (incl. Decisões importantes)

# Marcadores que definem o formato canônico (Modo A/B). Se um log existente não os
# tiver, é narrativa escrita à mão fora do pipeline — drift que precisa de atenção.
CANONICAL_MARKERS = ("## Atividades concluídas", "## Pendências ao fim do dia")
EMPTY_SENTINEL = "## Sem atividades registradas"

BRT = timezone(timedelta(hours=-3))

DEFAULT_WRITER = "claude-haiku-4-5-20251001"
DEFAULT_CHECKER = "claude-sonnet-4-6"
LLM_TIMEOUT = 240  # segundos (Sonnet pode demorar em dias com 10+ sessões)

# Resolve caminho do executável claude (PATH ou fallback comum no Windows)
CLAUDE_BIN = shutil.which("claude") or r"C:\Users\Administrador\AppData\Roaming\npm\claude.cmd"

# === Filtros de ruído =======================================================
NOISE_PREFIXES = (
    "<system-reminder>",
    "[Request interrupted",
    "<command-name>",
    "<local-command-",
    "<command-message>",
    "<command-args>",
    "Caveat:",
)

SLASH_RX = re.compile(r"(?<![/\w])/([a-zA-Z][a-zA-Z0-9_-]+)")


def now_log_prefix() -> str:
    return datetime.now(BRT).strftime("[%Y-%m-%d %H:%M:%S]")


def log_line(msg: str) -> None:
    line = f"{now_log_prefix()} {msg}"
    print(line)
    try:
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# === Parser determinístico (Story 1.2) =====================================

def parse_date(s: str):
    return datetime.strptime(s, "%Y-%m-%d").date()


def in_brt_date(ts_str: str, target_date) -> bool:
    if not ts_str:
        return False
    try:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return ts.astimezone(BRT).date() == target_date
    except Exception:
        return False


def extract_user_text(content) -> str:
    """Extrai texto livre de mensagens user, ignorando tool_result/dicts."""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                parts.append(c.get("text", ""))
        text = " ".join(parts)
    else:
        text = ""
    text = text.strip()
    if not text:
        return ""
    if text.startswith(NOISE_PREFIXES):
        return ""
    return text


def extract_session_data(jsonl_path: Path, target_date):
    """Extrai dados de uma sessão pra um dia específico, ou None se não houve atividade."""
    prompts: list[str] = []
    tools: Counter = Counter()
    files: Counter = Counter()
    slash_commands: set[str] = set()
    has_activity = False

    try:
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue

                ts = obj.get("timestamp", "")
                if not in_brt_date(ts, target_date):
                    continue
                has_activity = True

                t = obj.get("type")
                msg = obj.get("message", {}) or {}

                if t == "user":
                    text = extract_user_text(msg.get("content"))
                    if text:
                        prompts.append(text[:300])
                        for cmd in SLASH_RX.findall(text):
                            slash_commands.add(cmd)

                elif t == "assistant":
                    for c in msg.get("content", []) or []:
                        if isinstance(c, dict) and c.get("type") == "tool_use":
                            tname = c.get("name", "")
                            if tname:
                                tools[tname] += 1
                            inp = c.get("input", {}) or {}
                            for key in ("file_path", "path", "notebook_path"):
                                p = inp.get(key)
                                if p and isinstance(p, str):
                                    files[p] += 1
    except FileNotFoundError:
        return None

    if not has_activity:
        return None

    return {
        "session": jsonl_path.stem[:8],
        "prompts": prompts[:30],
        "tools": dict(tools.most_common(15)),
        "files": [p for p, _ in files.most_common(20)],
        "slash_commands": sorted(slash_commands),
    }


def collect_day(target_date) -> list[dict]:
    sessions = []
    for jsonl in SESSIONS_DIR.glob("*.jsonl"):
        data = extract_session_data(jsonl, target_date)
        if data:
            sessions.append(data)
    return sessions


# === Parser do vault LOG-FILES (Epic 2 — Story 2.1) ========================

def _normalize_sector(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().upper()


def find_obsidian_file(target_date) -> Path | None:
    """Resolve LOG-FILES/{year}/{month_num} - */{YYYY-MM-DD}.md (mês por número, nome ignorado)."""
    year_dir = OBSIDIAN_VAULT / str(target_date.year)
    if not year_dir.exists():
        return None
    fname = f"{target_date.isoformat()}.md"
    for d in year_dir.glob(f"{target_date.month} - *"):
        if not d.is_dir():
            continue
        f = d / fname
        if f.exists():
            return f
    return None


def parse_obsidian(target_date) -> dict:
    """Story 2.1 — extrai PLANO DIÁRIO (setores+checkboxes) e NOTAS do arquivo do dia.
    JOURNALING e DIÁRIO DE GRATIDÃO são descartados (decisões 2 e 3 do Epic 2).
    """
    f = find_obsidian_file(target_date)
    if not f:
        return {"exists": False}

    try:
        text = f.read_text(encoding="utf-8")
    except Exception as e:
        log_line(f"[obsidian] erro lendo {f}: {e}")
        return {"exists": False}

    lines = text.split("\n")

    section = None  # plano | notas | journaling | gratidao | other
    sector_norm = None
    sector_map: dict[str, dict] = {}  # normalized_name -> {"name": original, "done": [], "open": []}
    notas_lines: list[str] = []

    for raw_line in lines:
        stripped = raw_line.strip()

        # Detecta cabeçalhos de seção principal
        if stripped.startswith("## PLANO DIÁRIO"):
            section = "plano"; sector_norm = None; continue
        if stripped.startswith("## NOTAS"):
            section = "notas"; sector_norm = None; continue
        if stripped.startswith("## JOURNALING"):
            section = "journaling"; sector_norm = None; continue
        if "**DIÁRIO DE GRATIDÃO**" in stripped:
            section = "gratidao"; sector_norm = None; continue
        if stripped.startswith("## "):
            section = "other"; sector_norm = None; continue

        if section == "plano":
            if stripped.startswith("### "):
                raw_name = stripped[4:].strip()
                norm = _normalize_sector(raw_name)
                sector_norm = norm
                if norm not in sector_map:
                    sector_map[norm] = {"name": raw_name.rstrip(), "done": [], "open": []}
                continue
            if sector_norm:
                m_done = re.match(r"^-\s*\[x\]\s*(.*)$", stripped, re.IGNORECASE)
                m_open = re.match(r"^-\s*\[\s\]\s*(.*)$", stripped)
                if m_done:
                    t = m_done.group(1).strip()
                    if t:
                        sector_map[sector_norm]["done"].append(t)
                elif m_open:
                    t = m_open.group(1).strip()
                    if t:
                        sector_map[sector_norm]["open"].append(t)

        elif section == "notas":
            notas_lines.append(raw_line)

    # Monta lista de setores: fixos primeiro (na ordem), extras depois
    out_sectors: list[dict] = []
    seen: set[str] = set()
    for fixed in FIXED_SECTORS:
        norm = _normalize_sector(fixed)
        if norm in sector_map:
            d = sector_map[norm]
            out_sectors.append({"name": fixed, "done": d["done"], "open": d["open"]})
            seen.add(norm)
    for norm, d in sector_map.items():
        if norm not in seen:
            out_sectors.append({"name": d["name"], "done": d["done"], "open": d["open"]})

    notas = "\n".join(notas_lines).strip()

    has_done = any(s["done"] for s in out_sectors)
    has_open = any(s["open"] for s in out_sectors)
    log_line(f"[obsidian] {f.name}: {len(out_sectors)} setores, [x]={has_done}, [ ]={has_open}, notas={len(notas)} chars")

    return {
        "exists": True,
        "path": str(f),
        "sectors": out_sectors,
        "notas": notas,
    }


# === Helpers LLM via subprocess (Stories 1.3a + 1.3b) ======================

def load_examples() -> str:
    """Carrega 2 logs de referência pra dar contexto de tom ao writer."""
    out = []
    for fname in EXAMPLE_LOGS:
        p = LOG_DIR / fname
        if p.exists():
            out.append(p.read_text(encoding="utf-8"))
    return "\n\n---\n\n".join(out) if out else "(nenhum exemplo disponível)"


def call_claude(model: str, prompt: str, label: str) -> tuple[str, bool]:
    """Invoca `claude -p --model X` com prompt via stdin. Retorna (output, success)."""
    if not CLAUDE_BIN:
        log_line(f"[{label}] erro: claude binary não encontrado")
        return ("", False)

    t0 = time.time()
    try:
        proc = subprocess.run(
            [CLAUDE_BIN, "-p", "--model", model],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=LLM_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        log_line(f"[{label}] timeout após {LLM_TIMEOUT}s")
        return ("", False)
    except Exception as e:
        log_line(f"[{label}] erro de subprocess: {e}")
        return ("", False)

    elapsed = time.time() - t0
    if proc.returncode != 0:
        log_line(f"[{label}] exit={proc.returncode} em {elapsed:.1f}s; stderr: {proc.stderr[:300]}")
        return ("", False)

    output = (proc.stdout or "").strip()
    log_line(f"[{label}] ok em {elapsed:.1f}s; {len(output)} chars")
    return (output, True)


# === Writer A (Story 1.3a) =================================================

WRITER_SYSTEM = """Você é um assistente que escreve daily logs em pt-BR pra um dev solo.

Tom: terso, objetivo, sem floreio, sem emojis. Frases curtas.

Você recebe DOIS inputs no payload:
1. **sessions**: atividades capturadas pelo Claude Code (slash commands, prompts, ferramentas, arquivos).
2. **obsidian**: PLANO DIÁRIO do dia do vault dedicado (setores fixos + [x]/[ ] + NOTAS livres). Pode ter `exists: false`.

═══════════════════════════════════════════════════════════════
MODO A — Obsidian existe (obsidian.exists = true)
═══════════════════════════════════════════════════════════════

Estrutura:

# YYYY-MM-DD — Log diário

## Atividades concluídas

### GERENCIA E PLANEJAMENTO
- [x] <texto do checkbox>
  ↳ via /comando ou descrição técnica casada
- [x] <outro>
  ↳ (sem trace técnico — feito fora do Claude)

### MDA
### CONTEÚDO (REDE F)
### CONTEÚDO (SHORTS)
### OPERAÇÕES
### LEGAL, FISCAL, FINANCEIRA E CONTABIL

### Outras atividades técnicas (não planejadas no Obsidian)
- <atividade Claude Code que não casou com nenhum [x]>

## Arquivos/projetos tocados
- caminho: o que mudou

## Decisões importantes
- **Tópico:** decisão tomada.

## Pendências ao fim do dia
- [ ] (SETOR) <checkbox aberto do Obsidian>
- <pendências históricas se inferíveis>

## Notas livres
<conteúdo de obsidian.notas>

REGRAS DURAS — MODO A:
- 6 setores fixos NA ORDEM acima. Se um setor não tem nenhum [x] E não tem atividade técnica casada, OMITA o setor inteiro (não renderize cabeçalho vazio).
- Cada [x] do Obsidian é UM item principal. Atividades do Claude que casam SEMANTICAMENTE viram sub-bullet "  ↳ ...".
  Match válido ex: /roteiro ↔ "Fazer roteiro base" (CONTEÚDO REDE F); /narração ↔ "Gravar narração" (CONTEÚDO REDE F).
- [x] sem match: "  ↳ (sem trace técnico — feito fora do Claude)".
- Atividades Claude que NÃO casaram com nenhum [x] vão pro bucket "### Outras atividades técnicas (não planejadas no Obsidian)". OMITA esse bucket se não tiver nada.
- Setor extra do Obsidian (fora dos 6 fixos) vai depois dos 6, ANTES de "Outras atividades técnicas".
- ## Pendências ao fim do dia: TODOS os [ ] do Obsidian, prefixados com "(SETOR)" + pendências históricas se inferíveis.
- ## Notas livres: SÓ se obsidian.notas tem texto real (não-só-whitespace). Se vazio, OMITA a seção inteira.
- JOURNALING e DIÁRIO DE GRATIDÃO do Obsidian NUNCA aparecem no log.

═══════════════════════════════════════════════════════════════
MODO B — Obsidian não existe (obsidian.exists = false)
═══════════════════════════════════════════════════════════════

Estrutura:

# YYYY-MM-DD — Log diário

## Atividades concluídas

> ⚠️ Obsidian não foi preenchido neste dia.

### <Tema/Sessão livre>
- bullets curtos

## Arquivos/projetos tocados
## Decisões importantes
## Pendências ao fim do dia

REGRAS — MODO B:
- Aviso ⚠️ em blockquote logo abaixo de "## Atividades concluídas".
- Agrupe por TEMA livre (sem setores fixos).
- SEM seção "Notas livres".

═══════════════════════════════════════════════════════════════
REGRAS COMUNS (ambos modos)
═══════════════════════════════════════════════════════════════
- Cite slash commands com /nome.
- Use SÓ informação dos dados. Não invente.
- Decisões sem evidência: "- (sem decisões novas)".
- Pendências sem evidência: "- (sem registro)".
- Dia totalmente vazio (sem sessions E sem Obsidian existindo): apenas "## Sem atividades registradas".

DEFINIÇÃO DE "Decisões importantes":
- Decisões que FICAM valendo: convenções de naming, configs fixadas, padrões arquiteturais, defaults, regras de workflow.
- NÃO é "o que foi feito". NÃO é refactor pontual.
- Exemplos: "**Narração — vozes fixas:** HL=X, IT=Y"; "**Pipeline traduzir:** flag --subfolder-id".
- Sem decisões persistentes: "- (sem decisões novas)".
"""


def write_draft(target_date, sessions: list[dict], obsidian: dict, model: str) -> tuple[str, bool]:
    """Story 1.3a + 2.3 — Writer A gera draft markdown a partir de sessions + obsidian."""
    payload = {
        "date": target_date.isoformat(),
        "sessions": sessions,
        "obsidian": obsidian,
    }
    prompt = (
        f"{WRITER_SYSTEM}\n\n"
        f"### Exemplos de logs anteriores (referência de tom):\n\n"
        f"{load_examples()}\n\n"
        f"---\n\n"
        f"### Dados do dia {target_date.isoformat()} pra escrever:\n\n"
        f"```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```\n\n"
        f"Devolva APENAS o markdown final do log, sem explicação antes ou depois."
    )
    return call_claude(model, prompt, f"writer-{model.split('-')[1]}")


# === Checker B (Story 1.3b) ================================================

CHECKER_SYSTEM = """Você é um revisor de daily logs. Sua única tarefa é verificar se um draft reflete fielmente os dados (sessions + obsidian).

Modos:
- MODO A: obsidian.exists=true → estrutura com 6 setores fixos.
- MODO B: obsidian.exists=false → estrutura agrupada por tema livre + aviso ⚠️.

Estrutura esperada (MODO A):
1. ## Atividades concluídas (setores fixos NA ORDEM: GERENCIA E PLANEJAMENTO, MDA, CONTEÚDO (REDE F), CONTEÚDO (SHORTS), OPERAÇÕES, LEGAL FISCAL FINANCEIRA E CONTABIL; setor sem [x] E sem atividade casada deve ser omitido; bucket "Outras atividades técnicas (não planejadas no Obsidian)" no fim quando aplicável)
2. ## Arquivos/projetos tocados
3. ## Decisões importantes
4. ## Pendências ao fim do dia
5. ## Notas livres (SÓ se obsidian.notas não-vazio)

Estrutura esperada (MODO B):
1. ## Atividades concluídas (com aviso ⚠️ em blockquote no topo + agrupamento por tema)
2. ## Arquivos/projetos tocados
3. ## Decisões importantes
4. ## Pendências ao fim do dia

Procure por (e CORRIJA):
- Inveções: atividades, arquivos, ferramentas, slash commands não presentes nos dados
- (MODO A) Setores fora da ordem fixa
- (MODO A) Cabeçalho de setor renderizado vazio (sem [x] e sem atividade) → omitir
- (MODO A) [x] do Obsidian que sumiu do log → adicionar
- (MODO A) [ ] do Obsidian que não foi pra Pendências → mover
- (MODO A) Matching errado: sub-bullet "↳ via /X" num [x] que não tem nada a ver → remover ou substituir por "(sem trace técnico — feito fora do Claude)"
- (MODO A) JOURNALING ou DIÁRIO DE GRATIDÃO vazaram → SEMPRE remover
- (MODO A) "## Notas livres" presente apesar de obsidian.notas vazio → remover seção
- (MODO B) Falta o aviso ⚠️ "Obsidian não foi preenchido neste dia" → adicionar
- "Decisões importantes" confundindo com "Atividades": só decisões que FICAM valendo. Sem decisões: "- (sem decisões novas)".

Se o draft está fiel: devolva o MARKDOWN IDÊNTICO ao draft, sem nenhuma alteração.
Se há problemas: devolva o markdown CORRIGIDO.

Devolva APENAS o markdown final pronto pra salvar. Sem explicação, sem JSON, sem tags.
"""


def check_and_fix(target_date, sessions: list[dict], obsidian: dict, draft_md: str, model: str) -> tuple[str, bool]:
    """Story 1.3b + 2.4 — Checker B valida draft contra sessions + obsidian, retorna markdown final."""
    payload = {
        "date": target_date.isoformat(),
        "sessions": sessions,
        "obsidian": obsidian,
    }
    prompt = (
        f"{CHECKER_SYSTEM}\n\n"
        f"### Dados originais (verdade):\n\n"
        f"```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```\n\n"
        f"### Draft a revisar:\n\n"
        f"```markdown\n{draft_md}\n```\n\n"
        f"Devolva o markdown final."
    )
    return call_claude(model, prompt, f"checker-{model.split('-')[1]}")


# === Renderer heurístico (fallback) ========================================

def render_heuristic(target_date, sessions: list[dict]) -> str:
    """Fallback sem LLM: lista bruta dos dados extraídos."""
    if not sessions:
        return f"# {target_date.isoformat()} — Log diário\n\n## Sem atividades registradas\n"

    out = [f"# {target_date.isoformat()} — Log diário\n", "## Atividades concluídas\n"]
    for i, s in enumerate(sessions, 1):
        out.append(f"### Sessão {s['session']} ({len(s['prompts'])} prompts)")
        for p in s["prompts"][:8]:
            p_clean = re.sub(r"\s+", " ", p).strip()
            out.append(f"- {p_clean[:200]}")
        if s["slash_commands"]:
            out.append(f"- slash commands: {', '.join('/' + c for c in s['slash_commands'])}")
        out.append("")

    out.append("## Arquivos/projetos tocados")
    all_files: Counter = Counter()
    for s in sessions:
        for f in s["files"]:
            all_files[f] += 1
    for path, _ in all_files.most_common(15):
        out.append(f"- {path}")

    out.append("\n## Decisões importantes")
    out.append("- (sem registro — gerado heuristicamente)")

    out.append("\n## Pendências ao fim do dia")
    out.append("- (gerado heuristicamente — revisar manualmente)")
    return "\n".join(out) + "\n"


def diff_summary(a: str, b: str) -> str:
    """Resumo curto de quantas linhas mudaram entre A e B."""
    a_lines = a.splitlines()
    b_lines = b.splitlines()
    if a_lines == b_lines:
        return "approved (no changes)"
    diff = list(difflib.unified_diff(a_lines, b_lines, lineterm=""))
    added = sum(1 for l in diff if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff if l.startswith("-") and not l.startswith("---"))
    return f"rewrote (+{added}/-{removed} lines)"


# === Conformance (anti-drift) ==============================================

def is_conforming(text: str) -> bool:
    """True se o log segue o formato canônico (Modo A/B) ou é o sentinela de dia vazio.

    Logs escritos à mão em sessão (narrativa livre, ## Projeto — tópico) não têm os
    marcadores canônicos e retornam False — sinalizando que precisam ser reformatados.
    """
    if not text or not text.strip():
        return False
    if EMPTY_SENTINEL in text:
        return True
    return all(m in text for m in CANONICAL_MARKERS)


def scan_nonconforming(window_days: int) -> list:
    """Lista datas de logs existentes (na janela) que NÃO estão no formato canônico."""
    yesterday = datetime.now(BRT).date() - timedelta(days=1)
    cutoff = yesterday - timedelta(days=window_days - 1)
    out = []
    for p in LOG_DIR.glob("*.md"):
        try:
            d = datetime.strptime(p.stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if not (cutoff <= d <= yesterday):
            continue
        try:
            if not is_conforming(p.read_text(encoding="utf-8")):
                out.append(d)
        except Exception:
            continue
    return sorted(out)


# === Backfill ==============================================================

def find_missing_dates(today: "datetime.date | None" = None, max_days: int = 14) -> list:
    """Datas faltando entre o último log existente e ontem (BRT), inclusive.

    - Se LOG_DIR não tem nenhum log: retorna só [ontem].
    - Cap em `max_days` retroativos pra evitar varredura gigante após pausas longas.
    """
    yesterday = (datetime.now(BRT).date() - timedelta(days=1)) if today is None else (today - timedelta(days=1))
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    existing = []
    for p in LOG_DIR.glob("*.md"):
        try:
            existing.append(datetime.strptime(p.stem, "%Y-%m-%d").date())
        except ValueError:
            continue
    if not existing:
        return [yesterday]
    last = max(existing)
    start = max(last + timedelta(days=1), yesterday - timedelta(days=max_days - 1))
    if start > yesterday:
        return []
    out = []
    d = start
    while d <= yesterday:
        out.append(d)
        d += timedelta(days=1)
    return out


def run_backfill(args) -> int:
    """Processa cada dia faltando entre o último log e ontem (BRT).

    Além dos dias FALTANDO, escaneia logs existentes na janela que não estão no
    formato canônico (narrativa escrita à mão). Com --reformat, regenera esses dias;
    sem ele, apenas alerta (não sobrescreve, pra não perder detalhe hand-written).
    """
    missing = find_missing_dates(max_days=args.backfill_max)
    nonconf = scan_nonconforming(args.backfill_max)
    if nonconf:
        if args.reformat:
            log_line(f"[backfill] {len(nonconf)} log(s) não-canônico(s) p/ reformatar: "
                     f"{', '.join(d.isoformat() for d in nonconf)}")
        else:
            log_line(f"[warn] {len(nonconf)} log(s) existente(s) fora do formato canônico "
                     f"(provável escrita à mão): {', '.join(d.isoformat() for d in nonconf)}. "
                     f"Rode com --reformat pra regenerar.")

    targets = sorted(set(missing) | (set(nonconf) if args.reformat else set()))
    if not targets:
        log_line("[backfill] nada a fazer (logs em dia)")
        return 0
    log_line(f"[backfill] {len(targets)} dia(s) a processar: {targets[0].isoformat()}..{targets[-1].isoformat()}")
    failures = 0
    for d in targets:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--date", d.isoformat()]
        if args.reformat:
            cmd.append("--reformat")
        if args.no_checker:
            cmd.append("--no-checker")
        if args.no_llm:
            cmd.append("--no-llm")
        if args.writer_model != DEFAULT_WRITER:
            cmd.extend(["--writer-model", args.writer_model])
        if args.checker_model != DEFAULT_CHECKER:
            cmd.extend(["--checker-model", args.checker_model])
        log_line(f"[backfill] -> {d.isoformat()}")
        try:
            rc = subprocess.call(cmd)
        except Exception as e:  # pragma: no cover
            log_line(f"[backfill] erro ao rodar {d.isoformat()}: {e}")
            rc = 1
        if rc != 0:
            failures += 1
            log_line(f"[backfill] {d.isoformat()} falhou (rc={rc})")
    log_line(f"[backfill] concluído: {len(targets) - failures}/{len(targets)} ok")
    return 0 if failures == 0 else 1


# === CLI (Story 1.4) =======================================================

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", help="YYYY-MM-DD (default: ontem BRT)")
    ap.add_argument("--force", action="store_true", help="sobrescreve log existente (qualquer formato)")
    ap.add_argument("--reformat", action="store_true", help="regenera SÓ logs existentes fora do formato canônico (preserva os conformes)")
    ap.add_argument("--out", help="path alternativo (não toca o canônico)")
    ap.add_argument("--writer-model", default=DEFAULT_WRITER, help=f"model A (default: {DEFAULT_WRITER})")
    ap.add_argument("--checker-model", default=DEFAULT_CHECKER, help=f"model B (default: {DEFAULT_CHECKER})")
    ap.add_argument("--no-checker", action="store_true", help="pula B, salva A direto")
    ap.add_argument("--no-llm", action="store_true", help="pula A E B, gera só heurística")
    ap.add_argument("--backfill", action="store_true", help="processa todos os dias faltando entre o último log existente e ontem (cap: 14 dias)")
    ap.add_argument("--backfill-max", type=int, default=14, help="limite de dias retroativos pro --backfill (default: 14)")
    args = ap.parse_args()

    if args.backfill:
        return run_backfill(args)

    target = parse_date(args.date) if args.date else (datetime.now(BRT).date() - timedelta(days=1))

    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = TOOLS_DIR / out_path
    else:
        out_path = LOG_DIR / f"{target.isoformat()}.md"

    log_line(f"=== run target={target.isoformat()} out={out_path.name} ===")

    if out_path.exists() and not args.force and not args.out:
        try:
            existing = out_path.read_text(encoding="utf-8")
        except Exception:
            existing = ""
        if is_conforming(existing):
            log_line(f"[skip] {out_path.name} já existe (conforme; use --force pra sobrescrever)")
            return 0
        if args.reformat:
            log_line(f"[reformat] {out_path.name} existe mas NÃO é canônico — regenerando")
            # cai pro fluxo normal de geração (sobrescreve abaixo)
        else:
            log_line(f"[warn] {out_path.name} existe mas NÃO está no formato canônico "
                     f"(provável log escrito à mão em sessão). Rode com --reformat pra regenerar "
                     f"ou corrija à mão. NÃO sobrescrito pra não perder detalhe.")
            return 0

    log_line(f"[scan] coletando sessões de {target.isoformat()}...")
    sessions = collect_day(target)
    log_line(f"[scan] {len(sessions)} sessões com atividade")

    log_line(f"[scan] verificando vault Obsidian em {OBSIDIAN_VAULT}...")
    obsidian = parse_obsidian(target)
    if not obsidian.get("exists"):
        log_line("[obsidian] arquivo não encontrado — modo B (fallback)")

    # Dia totalmente vazio: sem sessions E sem Obsidian
    if not sessions and not obsidian.get("exists"):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(f"# {target.isoformat()} — Log diário\n\n## Sem atividades registradas\n", encoding="utf-8")
        log_line(f"[ok] {out_path.name} (vazio)")
        return 0

    # Path heurístico puro
    if args.no_llm:
        text = render_heuristic(target, sessions)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        log_line(f"[ok] {out_path.name} (heurística pura)")
        return 0

    # Validação claude binary
    if not CLAUDE_BIN or not Path(CLAUDE_BIN).exists():
        log_line(f"[erro] claude binary não encontrado em {CLAUDE_BIN}. Caindo pra --no-llm.")
        text = render_heuristic(target, sessions)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        return 1

    # Writer A
    log_line(f"[writer] chamando A={args.writer_model}...")
    draft, ok_a = write_draft(target, sessions, obsidian, args.writer_model)

    if not ok_a or not draft:
        log_line("[writer] falhou. Tentando checker como fallback (sem draft)...")
        if not args.no_checker:
            # Checker recebe sessions+obsidian sozinhos e gera do zero
            empty_draft = f"# {target.isoformat()} — Log diário\n\n(draft vazio — gere do zero a partir dos dados)\n"
            final, ok_b = check_and_fix(target, sessions, obsidian, empty_draft, args.checker_model)
            if ok_b and final:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(final, encoding="utf-8")
                log_line(f"[ok] {out_path.name} (B sozinho)")
                return 0
        log_line("[fallback] heurística pura")
        text = render_heuristic(target, sessions)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        return 1

    # Pula checker se pedido
    if args.no_checker:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(draft, encoding="utf-8")
        log_line(f"[ok] {out_path.name} (A só, --no-checker)")
        return 0

    # Checker B
    log_line(f"[checker] chamando B={args.checker_model}...")
    final, ok_b = check_and_fix(target, sessions, obsidian, draft, args.checker_model)

    if not ok_b or not final:
        log_line("[checker] falhou. Salvando draft do A direto.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(draft, encoding="utf-8")
        return 1

    log_line(f"[checker] {diff_summary(draft, final)}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(final, encoding="utf-8")
    log_line(f"[ok] {out_path.name} (A + B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
