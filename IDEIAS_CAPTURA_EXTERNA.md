# Captura de atividade fora do Claude Code — opções

> Salvo em 2026-05-07. Discussão preliminar; nenhuma implementação ainda.

## 📂 Onde estão os logs antigos (consulta direta)

**Caminho:**
```
C:\Users\Administrador\.claude\projects\C--Users-Administrador-Documents-CLAUDE-CODE\memory\daily_log\
```

São arquivos `.md` regulares — abrem em qualquer editor (VS Code, Obsidian, Notepad++) ou no Explorer com preview de markdown. Pode marcar a pasta como favorita ou criar atalho no Desktop.

Também dá pra navegar tudo pelo `dashboard.html` (atalho "Daily Log Dashboard" no Desktop) — clica num dia no heatmap ou timeline e o markdown renderiza inline.

---

## 🎯 7 abordagens pra capturar atividade fora do Claude Code

### 1. ActivityWatch (passive window tracking)
**O que é:** app open-source que roda em background e registra qual janela/app está em foco a cada momento. Tudo local, sem cloud.

**Captura:** "2h em Chrome → YouTube Studio", "45min em Premiere Pro F162", "20min em Elementor".

**Como integra:** script Python lê o SQLite do AW e soma horas por categoria → injeta seção "Tempo gasto" no daily log.

- ✅ Zero esforço diário. Roda sozinho. Privacidade total (local).
- ✅ Maduro, gratuito, leve.
- ❌ Diz **onde** você passou tempo, não **o que** fez. Título "YouTube" não vira "pesquisei concorrente X".
- ❌ Setup inicial: instalar AW + classificar regras de categorização.

---

### 2. Quick-log inbox (você anota durante o dia)
**O que é:** arquivo `inbox/YYYY-MM-DD.txt` onde você joga 1 linha sempre que terminar algo ("subi LP italiano", "gravei intro F162"). Pode ter hotkey global tipo `Ctrl+Shift+L` que abre prompt rápido. No final do dia, `update_log.py` lê o inbox e dá merge no log do A→B.

- ✅ Captura **intenção e resultado** com precisão (você decide o que importa).
- ✅ Funciona pra qualquer tipo de trabalho.
- ❌ **Requer disciplina** — se esquecer, perde.
- ⚠️ Pode virar atrito mental se for muito.

---

### 3. File system watcher
**O que é:** Python observa pastas-chave (`REDE F/`, `.vsl-analysis/`, `kaubymedia/`) e registra arquivos criados/editados/renomeados durante o dia.

**Captura:** "5 arquivos novos em `REDE F/F162/`, 12 edits em `.vsl-analysis/`".

- ✅ Automático. Captura output real (arquivos = trabalho feito).
- ✅ Zero dependência externa.
- ❌ Perde trabalho que **não vira arquivo** (browser, calls, pesquisa).
- ❌ Ruído de autosaves/temp/exports — precisa whitelist/blacklist.

---

### 4. Browser history scraper
**O que é:** lê o SQLite do Chrome/Edge e extrai URLs visitadas no dia, agrupa por domínio.

**Captura:** "30 visitas a youtube.com/studio, 12 a ads.facebook.com, 8 a chatgpt.com".

- ✅ Captura pesquisa/research/admin online.
- ✅ Automático.
- ❌ **Privacidade sensível** — qualquer URL pessoal/sensível vai parar no log.
- ❌ Ruidoso — precisa filtros agressivos pra não virar spam.
- ❌ Browser pode lockar o DB se estiver aberto.

---

### 5. Git commit aggregator
**O que é:** pra cada repo Git ativo, puxa commits do dia (`git log --since="yesterday"`) e adiciona ao log.

**Captura:** "PontoFácil: 3 commits — fix calendar bug, add export feature".

- ✅ Mensagens de commit são ricas em intenção.
- ✅ Trivial de implementar (~30 linhas Python).
- ❌ Só pega o que está em Git. Você usa pouco Git pelo que vejo (REDE F, kaubymedia, narração não estão).

---

### 6. Voice memo diário (1-2min) + Whisper
**O que é:** no fim do dia, você grava 1 áudio rápido falando o que fez. Whisper transcreve, alimenta o log.

- ✅ Fricção mínima (falar é mais rápido que digitar).
- ✅ Captura intenção, contexto, sentimento.
- ❌ Requer hábito diário.
- ❌ Setup: hotkey de gravação + pipeline Whisper.

---

### 7. Calendar/time tracker (Toggl, Google Calendar)
**O que é:** se você usar um tracker estruturado, puxa eventos do dia via API.

- ✅ Dados estruturados, intenção clara.
- ❌ **Requer você usar o tracker o dia todo** — alta fricção. Você não usa hoje, não vejo evidência disso.

---

## 🎯 Recomendação

A melhor cobertura é uma **combo de 2-3**, não uma só:

| Camada | Tecnologia | Cobre |
|---|---|---|
| 🤖 Passive base | **ActivityWatch** | Onde foi o tempo |
| ✍️ Intent capture | **Quick-log inbox** (hotkey) | O que você quis registrar |
| 📁 Output evidence | **File watcher** das 3 pastas-chave | Arquivos produzidos |

Isso dá: **tempo + intenção + output**. O writer A passa a receber 4 fontes (Claude Code JSONL + AW + inbox + files), o checker B continua filtrando inveções.

**Não recomendo agora:**
- Browser scraper → privacidade
- Voice memo → atrito alto
- Calendar → você não usa

---

## ❓ Decisões pendentes

1. **Quais camadas adicionar?** (multi-select)
   - [ ] ActivityWatch (passivo, tempo por app)
   - [ ] Quick-log inbox (manual, hotkey)
   - [ ] File watcher (3 pastas)
   - [ ] Git commits

2. **Quando implementar?**
   - [ ] Agora, em sequência (Epic 2 completo)
   - [ ] Só salvar plano (Epic 2.md), executar depois
   - [ ] Próxima vez que sentir falta
