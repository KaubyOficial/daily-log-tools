"""Gera dashboard.html com heatmap + timeline + conteúdo dos daily logs.

Lê todos os memory/daily_log/YYYY-MM-DD.md, calcula intensidade por contagem
de bullets, e renderiza HTML estático single-file (sem servidor, abre via file://).

Uso:
  python generate_dashboard.py
  python generate_dashboard.py --open    # abre no browser após gerar
"""
from __future__ import annotations

import argparse
import json
import re
import webbrowser
from datetime import date, timedelta
from pathlib import Path

import markdown as md_lib

LOG_DIR = Path.home() / ".claude" / "projects" / "C--Users-Administrador-Documents-CLAUDE-CODE" / "memory" / "daily_log"
TOOLS_DIR = Path(__file__).parent
OUT = TOOLS_DIR / "dashboard.html"

DATE_RX = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
BULLET_RX = re.compile(r"^\s*[-*]\s", re.M)


def intensity_bucket(n: int) -> int:
    if n == 0:
        return 0
    if n <= 5:
        return 1
    if n <= 15:
        return 2
    if n <= 30:
        return 3
    return 4


def collect():
    """Lê todos os daily logs e devolve {date: {html, intensity, bullets}}."""
    days = {}
    if not LOG_DIR.exists():
        return days
    for p in LOG_DIR.glob("*.md"):
        m = DATE_RX.match(p.name)
        if not m:
            continue
        text = p.read_text(encoding="utf-8")
        bullets = len(BULLET_RX.findall(text))
        html = md_lib.markdown(text, extensions=["extra", "tables", "fenced_code"])
        days[m.group(1)] = {"html": html, "bullets": bullets, "intensity": intensity_bucket(bullets)}
    return days


def build_calendar(days):
    """Constrói grid de semanas (segunda→domingo) cobrindo o range dos logs."""
    if not days:
        return []
    dates = sorted(days.keys())
    start = date.fromisoformat(dates[0])
    end = date.fromisoformat(dates[-1])
    # Estende pra começar na segunda-feira e terminar no domingo
    start = start - timedelta(days=start.weekday())
    end = end + timedelta(days=(6 - end.weekday()))

    weeks = []
    cur = start
    while cur <= end:
        week = []
        for _ in range(7):
            iso = cur.isoformat()
            d = days.get(iso)
            week.append({
                "date": iso,
                "intensity": d["intensity"] if d else 0,
                "bullets": d["bullets"] if d else 0,
                "has": iso in days,
                "label": cur.strftime("%a %d/%m"),
            })
            cur += timedelta(days=1)
        weeks.append(week)
    return weeks


TEMPLATE = r"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Daily Log Dashboard</title>
<style>
  :root {
    --bg: #0d1117;
    --panel: #161b22;
    --border: #21262d;
    --fg: #c9d1d9;
    --muted: #8b949e;
    --accent: #58a6ff;
    --accent-bg: #1f6feb33;
    --i0: #161b22; --i0b: #21262d;
    --i1: #0e4429;
    --i2: #006d32;
    --i3: #26a641;
    --i4: #39d353;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--fg); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; font-size: 14px; }
  body { padding: 20px; max-width: 1400px; margin: 0 auto; }
  h1 { font-size: 20px; margin: 0 0 4px; font-weight: 600; }
  .sub { color: var(--muted); font-size: 12px; margin-bottom: 20px; }
  .top { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 16px; }
  .panel-title { font-size: 12px; color: var(--muted); margin-bottom: 12px; text-transform: uppercase; letter-spacing: 0.5px; }
  .heatmap-wrap { overflow-x: auto; padding-bottom: 4px; }
  .heatmap { display: flex; gap: 3px; }
  .week { display: flex; flex-direction: column; gap: 3px; }
  .day { width: 14px; height: 14px; border-radius: 3px; cursor: pointer; transition: transform 0.05s; }
  .day:hover { transform: scale(1.3); }
  .day.empty { cursor: default; }
  .day.empty:hover { transform: none; }
  .day[data-i="0"] { background: var(--i0); border: 1px solid var(--i0b); }
  .day[data-i="1"] { background: var(--i1); }
  .day[data-i="2"] { background: var(--i2); }
  .day[data-i="3"] { background: var(--i3); }
  .day[data-i="4"] { background: var(--i4); }
  .day.selected { outline: 2px solid var(--accent); outline-offset: 1px; }
  .legend { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--muted); margin-top: 12px; }
  .legend .day { width: 11px; height: 11px; cursor: default; }
  .legend .day:hover { transform: none; }

  .timeline { max-height: 260px; overflow-y: auto; }
  .timeline-item { padding: 6px 10px; cursor: pointer; border-radius: 4px; display: flex; justify-content: space-between; align-items: center; font-variant-numeric: tabular-nums; }
  .timeline-item:hover { background: var(--border); }
  .timeline-item.selected { background: var(--accent-bg); color: var(--accent); }
  .timeline-item .count { color: var(--muted); font-size: 11px; }
  .timeline-item.selected .count { color: var(--accent); }

  .content { padding: 24px 28px; }
  .content h1 { font-size: 22px; margin-top: 0; border-bottom: 1px solid var(--border); padding-bottom: 8px; }
  .content h2 { font-size: 17px; margin-top: 24px; border-bottom: 1px solid var(--border); padding-bottom: 4px; color: var(--fg); }
  .content h3 { font-size: 14px; margin-top: 18px; color: var(--accent); }
  .content ul { padding-left: 22px; line-height: 1.6; }
  .content li { margin-bottom: 3px; }
  .content code { background: var(--bg); padding: 2px 5px; border-radius: 3px; font-size: 12px; }
  .content pre { background: var(--bg); padding: 12px; border-radius: 4px; overflow-x: auto; }
  .content pre code { padding: 0; }
  .content table { border-collapse: collapse; margin: 12px 0; }
  .content th, .content td { border: 1px solid var(--border); padding: 6px 12px; }
  .content a { color: var(--accent); }

  .empty-content { color: var(--muted); padding: 40px; text-align: center; }
  .nav-hint { color: var(--muted); font-size: 11px; margin-left: 8px; }

  @media (max-width: 900px) {
    .top { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<h1>📅 Daily Log Dashboard <span class="nav-hint">use ← → para navegar</span></h1>
<div class="sub" id="meta"></div>

<div class="top">
  <div class="panel">
    <div class="panel-title">Heatmap (intensidade por bullets)</div>
    <div class="heatmap-wrap"><div class="heatmap" id="heatmap"></div></div>
    <div class="legend">
      menos
      <div class="day" data-i="0"></div>
      <div class="day" data-i="1"></div>
      <div class="day" data-i="2"></div>
      <div class="day" data-i="3"></div>
      <div class="day" data-i="4"></div>
      mais
    </div>
  </div>
  <div class="panel">
    <div class="panel-title">Timeline (mais recente primeiro)</div>
    <div class="timeline" id="timeline"></div>
  </div>
</div>

<div class="content panel" id="content">
  <div class="empty-content">Selecione um dia.</div>
</div>

<script>
const WEEKS = __WEEKS__;
const DAYS = __DAYS__;
const TIMELINE = __TIMELINE__;
const TOTAL_DAYS = TIMELINE.length;
let currentIndex = 0;

function renderHeatmap() {
  const root = document.getElementById('heatmap');
  WEEKS.forEach(week => {
    const w = document.createElement('div');
    w.className = 'week';
    week.forEach(day => {
      const d = document.createElement('div');
      d.className = 'day' + (day.has ? '' : ' empty');
      d.dataset.i = day.intensity;
      d.dataset.date = day.date;
      d.title = day.has ? `${day.date} — ${day.bullets} bullets` : `${day.date} (sem log)`;
      if (day.has) d.addEventListener('click', () => selectByDate(day.date));
      w.appendChild(d);
    });
    root.appendChild(w);
  });
}

function renderTimeline() {
  const root = document.getElementById('timeline');
  TIMELINE.forEach((entry, i) => {
    const item = document.createElement('div');
    item.className = 'timeline-item';
    item.dataset.date = entry.date;
    item.innerHTML = `<span>${entry.date}</span><span class="count">${entry.bullets}</span>`;
    item.addEventListener('click', () => selectByIndex(i));
    root.appendChild(item);
  });
}

function selectByDate(date) {
  const i = TIMELINE.findIndex(e => e.date === date);
  if (i >= 0) selectByIndex(i);
}

function selectByIndex(i) {
  if (i < 0 || i >= TOTAL_DAYS) return;
  currentIndex = i;
  const entry = TIMELINE[i];
  document.querySelectorAll('.selected').forEach(e => e.classList.remove('selected'));
  document.querySelectorAll(`[data-date="${entry.date}"]`).forEach(e => e.classList.add('selected'));
  document.getElementById('content').innerHTML = DAYS[entry.date] || '<div class="empty-content">(vazio)</div>';
  document.getElementById('meta').textContent = `${TOTAL_DAYS} dias logados • mostrando ${entry.date}`;
  // scroll timeline item into view
  const tlItem = document.querySelector(`.timeline-item[data-date="${entry.date}"]`);
  if (tlItem) tlItem.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

document.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft')  { e.preventDefault(); selectByIndex(Math.min(currentIndex + 1, TOTAL_DAYS - 1)); }
  if (e.key === 'ArrowRight') { e.preventDefault(); selectByIndex(Math.max(currentIndex - 1, 0)); }
});

renderHeatmap();
renderTimeline();
if (TOTAL_DAYS) selectByIndex(0);
else document.getElementById('meta').textContent = 'Nenhum log encontrado em ' + '__LOG_DIR__';
</script>
</body>
</html>
"""


def render(days):
    weeks = build_calendar(days)
    timeline = [
        {"date": d, "bullets": days[d]["bullets"]}
        for d in sorted(days.keys(), reverse=True)
    ]
    days_html = {d: days[d]["html"] for d in days}

    html = TEMPLATE
    html = html.replace("__WEEKS__", json.dumps(weeks))
    html = html.replace("__DAYS__", json.dumps(days_html))
    html = html.replace("__TIMELINE__", json.dumps(timeline))
    html = html.replace("__LOG_DIR__", str(LOG_DIR).replace("\\", "/"))
    return html


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--open", action="store_true", help="abre dashboard.html no browser após gerar")
    args = ap.parse_args()

    days = collect()
    OUT.write_text(render(days), encoding="utf-8")
    print(f"[ok] {len(days)} dias renderizados em {OUT}")

    if args.open:
        webbrowser.open(OUT.as_uri())


if __name__ == "__main__":
    main()
