"""Gera um site estático (GitHub Pages) com os papers escolhidos de cada dia.

site/
  index.html             papers do dia mais recente + links para os anteriores
  dias/AAAA-MM-DD.html   uma página por dia
  arquivo.html           lista de todos os dias
  sobre.html             como o pipeline funciona
"""

from __future__ import annotations

from datetime import date as Date
from html import escape
from pathlib import Path

from astro_digest.digest import clean_latex, render_card
from astro_digest.storage import PaperStore

REPO_URL = "https://github.com/nicholastadeusantoss/astro-digest"

CSS = """
:root{--bg:#f5f6fa;--fg:#1d2033;--muted:#6b7189;--line:#e6e8f0;--card:#fff;--accent:#3b5bdb;--accent-soft:#eef1fd;
--chip:#f1f3f9;--chip-fg:#4a5068;--good:#1e7a3c;--good-soft:#e6f4ea;--warn:#a15c00;--warn-soft:#fff4e5;
--shadow:0 1px 2px rgba(16,24,64,.04),0 4px 16px rgba(16,24,64,.06)}
@media (prefers-color-scheme:dark){:root{--bg:#0d0f17;--fg:#e6e8f2;--muted:#9097b0;--line:#252a3a;--card:#151927;
--accent:#8ea6ff;--accent-soft:#1b2240;--chip:#1e2335;--chip-fg:#b4bad0;--good:#6fd394;--good-soft:#12301d;
--warn:#ffb86b;--warn-soft:#33240f;--shadow:none}}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",
Roboto,"Helvetica Neue",Arial,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.hero{color:#fff;background:#0b1026;background-image:radial-gradient(1px 1px at 12% 30%,#fff8,transparent 60%),
radial-gradient(1px 1px at 72% 18%,#fff9,transparent 60%),radial-gradient(1.5px 1.5px at 40% 70%,#fff7,transparent 60%),
radial-gradient(1px 1px at 88% 62%,#fff8,transparent 60%),radial-gradient(1px 1px at 25% 85%,#fff6,transparent 60%),
radial-gradient(ellipse at 80% 0%,#3b4fb855,transparent 55%),linear-gradient(135deg,#0b1026 0%,#18225a 100%)}
.wrap{max-width:820px;margin:0 auto;padding:0 20px}
.topbar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:18px 0}
.brand{color:#fff;font-weight:700;font-size:18px;letter-spacing:-.01em}.brand:hover{text-decoration:none}
.topbar nav a{color:#c9d2ff;margin-left:18px;font-size:14px}.topbar nav a:hover{color:#fff;text-decoration:none}
.hero-body{padding:26px 0 42px}
.hero h1{font-size:34px;line-height:1.15;margin:0 0 10px;letter-spacing:-.02em}
.hero p{margin:0;max-width:620px;color:#c9d2ff}
.toc{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}
.toc a{display:flex;gap:8px;align-items:baseline;max-width:250px;background:#ffffff14;border:1px solid #ffffff26;
color:#e9edff;border-radius:10px;padding:8px 12px;font-size:13px;line-height:1.35}
.toc a:hover{background:#ffffff26;text-decoration:none}.toc b{color:#fff}
main.wrap{margin-top:-22px;padding-bottom:40px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow);
padding:26px 28px;margin:0 0 22px;scroll-margin-top:16px}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:10px}
.rank{background:var(--accent);color:#fff;font-weight:700;font-size:13px;border-radius:999px;min-width:26px;
height:26px;display:inline-flex;align-items:center;justify-content:center}
.chip{background:var(--chip);color:var(--chip-fg);font-size:12px;border-radius:999px;padding:3px 10px}
.chip-ds{background:var(--good-soft);color:var(--good);font-weight:600}
.title{font-size:22px;line-height:1.3;margin:4px 0 6px;letter-spacing:-.01em}.title a{color:var(--fg)}
.title a:hover{color:var(--accent);text-decoration:none}
.title-pt{font-family:Georgia,"Iowan Old Style",serif;font-style:italic;color:var(--muted);font-size:17px;margin:0 0 6px}
.authors{color:var(--muted);font-size:13px;margin:0 0 16px}
.why{background:var(--accent-soft);border-left:3px solid var(--accent);border-radius:8px;padding:10px 14px;
font-size:14.5px;margin:0 0 16px}
.tldr{font-size:18px;font-weight:600;line-height:1.5;margin:0 0 18px}
.sec{margin:0 0 16px}
.label{text-transform:uppercase;letter-spacing:.07em;font-size:11.5px;font-weight:700;color:var(--muted);margin:0 0 6px}
.sec p{margin:0}
details.sec{border-top:1px solid var(--line);padding-top:12px}
details.sec summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:center}
details.sec summary::-webkit-details-marker{display:none}
details.sec summary::after{content:"+";font-size:18px;font-weight:400;color:var(--muted);letter-spacing:0}
details.sec[open] summary::after{content:"–"}
details.sec[open] summary{margin-bottom:8px}
.list{margin:0;padding-left:22px}.list li{margin:0 0 8px}
.ev{margin:6px 0 2px;padding:6px 12px;border-left:3px solid var(--line);color:var(--muted);font-size:14px;
background:var(--bg);border-radius:0 8px 8px 0}
.ev-loc{display:inline-block;font-size:12px;opacity:.8;margin-left:4px}
.ds{background:var(--good-soft);border-radius:8px;padding:10px 14px!important}
.grid{display:grid;grid-template-columns:max-content 1fr;gap:6px 16px;margin:0}
.grid dt{font-weight:600;font-size:14px;color:var(--muted)}.grid dd{margin:0}
.meta{display:flex;flex-wrap:wrap;gap:6px;margin:18px 0 4px;padding-top:14px;border-top:1px solid var(--line)}
.meta span{background:var(--chip);color:var(--chip-fg);font-size:12px;border-radius:999px;padding:3px 10px}
.meta .good{background:var(--good-soft);color:var(--good)}.meta .warn{background:var(--warn-soft);color:var(--warn)}
.small{font-size:13px;color:var(--muted)}
.alert{background:var(--warn-soft);color:var(--warn);font-size:13px;padding:8px 12px;border-radius:8px}
.links{display:flex;gap:8px;margin-top:16px}
.links a{border:1px solid var(--line);border-radius:8px;padding:5px 12px;font-size:13px;font-weight:600}
.links a:hover{background:var(--accent-soft);text-decoration:none}
h2.section{font-size:20px;margin:34px 0 12px}
.days{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
.days a{display:block;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;
color:var(--fg);height:100%}
.days a:hover{border-color:var(--accent);text-decoration:none}
.days b{display:block;color:var(--accent);font-size:13px;margin-bottom:4px}.days span{font-size:13px;color:var(--muted)}
.prose{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:26px 28px}
.prose h2{font-size:19px;margin:22px 0 8px}.prose li{margin-bottom:6px}
footer{color:var(--muted);font-size:12.5px;padding:8px 0 40px;text-align:center}
@media (max-width:600px){.hero h1{font-size:27px}.card,.prose{padding:20px 18px;border-radius:12px}
.title{font-size:19px}.tldr{font-size:16.5px}.grid{grid-template-columns:1fr}.topbar nav a{margin:0 14px 0 0}}
"""


def _fmt(day: str) -> str:
    return Date.fromisoformat(day).strftime("%d/%m/%Y")


def _page(title: str, hero: str, body: str, root: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="Três papers do arXiv astro-ph por dia, com prioridade para ciência de dados, analisados em português.">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🔭</text></svg>">
<style>{CSS}</style></head>
<body>
<div class="hero"><div class="wrap">
<div class="topbar"><a class="brand" href="{root}index.html">🔭 astro-digest</a>
<nav><a href="{root}index.html">Hoje</a><a href="{root}arquivo.html">Arquivo</a><a href="{root}sobre.html">Sobre</a>
<a href="{REPO_URL}">GitHub</a></nav></div>
<div class="hero-body">{hero}</div>
</div></div>
<main class="wrap">
{body}
</main>
<footer class="wrap">Dados do <a href="https://arxiv.org">arXiv</a>. Análises geradas por IA (Claude) a partir do texto
completo, com os trechos citados conferidos automaticamente; confira o paper antes de citar.<br>
Código em <a href="{REPO_URL}">{REPO_URL.removeprefix('https://')}</a>.</footer>
</body></html>"""


def _day_hero(day: str, items: list[dict], heading: str) -> str:
    toc = "".join(f"<a href='#{escape(i['arxiv_id'])}'><b>{int(i.get('rank', n + 1))}</b>"
                  f"<span>{escape(_short(clean_latex(i['title'])))}</span></a>" for n, i in enumerate(items))
    return (f"<h1>{escape(heading)}</h1><p>{len(items)} papers anunciados no arXiv astro-ph e escolhidos em "
            f"{_fmt(day)}, com prioridade para ciência de dados na astrofísica.</p><div class='toc'>{toc}</div>")


def _short(text: str, n: int = 70) -> str:
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _day_cards(items: list[dict]) -> str:
    return "".join(render_card(i, collapsible=True) for i in items)


def _day_link(store: PaperStore, day: str) -> str:
    titles = [_short(clean_latex(i["title"]), 60) for i in store.selection(day)]
    return f"<li><a href='dias/{day}.html'><b>{_fmt(day)}</b><span>{escape(' · '.join(titles))}</span></a></li>"


def build_site(store: PaperStore, outdir: str | Path, recent: int = 10) -> int:
    """Gera o site. Retorna o número de dias publicados."""
    out = Path(outdir)
    (out / "dias").mkdir(parents=True, exist_ok=True)
    days = [r[0] for r in store.conn.execute(
        "SELECT DISTINCT selected_on FROM selections ORDER BY selected_on DESC").fetchall()]

    for day in days:
        items = store.selection(day)
        (out / "dias" / f"{day}.html").write_text(
            _page(f"astro-digest · {_fmt(day)}", _day_hero(day, items, f"Digest de {_fmt(day)}"),
                  _day_cards(items), root="../"),
            encoding="utf-8")

    if days:
        latest = days[0]
        items = store.selection(latest)
        hero = _day_hero(latest, items, "Os papers de hoje")
        body = _day_cards(items)
        others = "".join(_day_link(store, d) for d in days[1:recent + 1])
        if others:
            body += (f"<h2 class='section'>Dias anteriores</h2><ul class='days'>{others}</ul>"
                     "<p><a href='arquivo.html'>Ver o arquivo completo →</a></p>")
    else:
        hero = "<h1>Em breve</h1><p>Ainda não há papers selecionados.</p>"
        body = ""
    (out / "index.html").write_text(
        _page("astro-digest · papers de astrofísica em português", hero, body), encoding="utf-8")

    archive = "".join(_day_link(store, d) for d in days)
    (out / "arquivo.html").write_text(
        _page("astro-digest · arquivo",
              f"<h1>Arquivo</h1><p>{len(days)} dias publicados.</p>",
              f"<ul class='days'>{archive}</ul>" if archive else "<div class='prose'>Vazio por enquanto.</div>"),
        encoding="utf-8")

    n_papers = store.count()
    sobre = f"""<div class="prose">
<p>Todo dia útil, um pipeline em Python coleta os papers novos do <b>arXiv astro-ph</b>
({n_papers} no banco até agora), escolhe os três mais relevantes para quem trabalha com
<b>ciência de dados aplicada à astrofísica</b> e faz uma análise em português de cada um, lendo o texto completo.</p>
<h2>Como funciona</h2>
<ol>
<li><b>Coleta</b>: feed RSS diário do arXiv, salvo em SQLite sem duplicatas.</li>
<li><b>Seleção</b>: pontuação por palavras-chave (machine learning, inferência bayesiana, emuladores,
software...) e uma reordenação feita pelo Claude, que dá notas de ciência de dados e de relevância geral.</li>
<li><b>Análise</b>: o Claude lê o texto completo (HTML do arXiv, com o PDF como alternativa) e devolve um JSON
validado com problema, método, resultados, limitações e reprodutibilidade. Cada resultado cita um trecho
literal do paper, e o pipeline confere se o trecho, os números e os links existem mesmo no texto.</li>
<li><b>Entrega</b>: e-mail às 7h e este site, publicados pelo GitHub Actions.</li>
</ol>
<p>Código, testes e decisões de projeto: <a href="{REPO_URL}">{REPO_URL}</a>.</p></div>"""
    (out / "sobre.html").write_text(
        _page("astro-digest · sobre", "<h1>Sobre</h1><p>Papers de astrofísica em português, todo dia útil.</p>", sobre),
        encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return len(days)
