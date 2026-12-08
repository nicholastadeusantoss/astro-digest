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
:root{--bg:#fbfbfd;--fg:#1d1d24;--muted:#6b6b78;--line:#e3e3ea;--accent:#1a3d7c;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--fg:#e8e8ee;--muted:#9a9aa8;--line:#2a2d36;--accent:#8fb0ff;--card:#171a21}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.55 -apple-system,"Segoe UI",Roboto,Arial,sans-serif}
main{max-width:760px;margin:auto;padding:24px 18px 48px}
header{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;
border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:8px}
header a.brand{font-weight:700;font-size:20px;color:var(--fg);text-decoration:none}
nav a{color:var(--muted);margin-left:14px;text-decoration:none;font-size:14px}nav a:hover{color:var(--accent)}
h1{font-size:24px;margin:18px 0 4px}.sub{color:var(--muted);margin:0 0 12px}
a{color:var(--accent)}main div[style]{background:var(--card)}
main div[style] p,main div[style] li{color:var(--fg)!important}
ul.days{list-style:none;padding:0;columns:2}ul.days li{margin:4px 0}
footer{color:var(--muted);font-size:12px;border-top:1px solid var(--line);margin-top:28px;padding-top:12px}
"""


def _fmt(day: str) -> str:
    d = Date.fromisoformat(day)
    return d.strftime("%d/%m/%Y")


def _page(title: str, body: str, root: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="Três papers do arXiv astro-ph por dia, com prioridade para ciência de dados, resumidos em português.">
<style>{CSS}</style></head>
<body><main>
<header><a class="brand" href="{root}index.html">🔭 astro-digest</a>
<nav><a href="{root}index.html">Hoje</a><a href="{root}arquivo.html">Arquivo</a><a href="{root}sobre.html">Sobre</a>
<a href="{REPO_URL}">GitHub</a></nav></header>
{body}
<footer>Dados do <a href="https://arxiv.org">arXiv</a>. Resumos gerados por IA (Claude) a partir do título e do abstract,
com checagem automática de números e termos; confira o paper antes de citar.
Código em <a href="{REPO_URL}">{REPO_URL.removeprefix('https://')}</a>.</footer>
</main></body></html>"""


def _day_body(day: str, items: list[dict], heading: str) -> str:
    cards = "".join(render_card(i, full=True) for i in items)
    return (f"<h1>{escape(heading)}</h1><p class='sub'>Papers anunciados no arXiv e escolhidos em {_fmt(day)}, "
            f"com prioridade para ciência de dados.</p>{cards}")


def build_site(store: PaperStore, outdir: str | Path, recent: int = 10) -> int:
    """Gera o site. Retorna o número de dias publicados."""
    out = Path(outdir)
    (out / "dias").mkdir(parents=True, exist_ok=True)
    days = [r[0] for r in store.conn.execute(
        "SELECT DISTINCT selected_on FROM selections ORDER BY selected_on DESC").fetchall()]

    for day in days:
        items = store.selection(day)
        (out / "dias" / f"{day}.html").write_text(
            _page(f"astro-digest · {_fmt(day)}", _day_body(day, items, f"Digest de {_fmt(day)}"), root="../"),
            encoding="utf-8")

    if days:
        latest = days[0]
        others = "".join(f"<li><a href='dias/{d}.html'>{_fmt(d)}</a></li>" for d in days[1:recent + 1])
        body = _day_body(latest, store.selection(latest), "Os papers de hoje")
        if others:
            body += f"<h2>Dias anteriores</h2><ul class='days'>{others}</ul><p><a href='arquivo.html'>Ver tudo →</a></p>"
    else:
        body = "<h1>Em breve</h1><p class='sub'>Ainda não há papers selecionados.</p>"
    (out / "index.html").write_text(_page("astro-digest · papers de astrofísica em português", body), encoding="utf-8")

    rows = []
    for day in days:
        titles = "".join(f"<li>{escape(clean_latex(i['title']))}</li>" for i in store.selection(day))
        rows.append(f"<h3><a href='dias/{day}.html'>{_fmt(day)}</a></h3><ul>{titles}</ul>")
    (out / "arquivo.html").write_text(
        _page("astro-digest · arquivo", "<h1>Arquivo</h1>" + ("".join(rows) or "<p>Vazio por enquanto.</p>")),
        encoding="utf-8")

    n_papers = store.count()
    sobre = f"""<h1>Sobre</h1>
<p>Todo dia útil, um pipeline em Python coleta os papers novos do <b>arXiv astro-ph</b>
({n_papers} no banco até agora), escolhe os três mais relevantes para quem trabalha com
<b>ciência de dados aplicada à astrofísica</b> e resume cada um em português: o que o trabalho fez,
como fez, por que importa e os termos técnicos.</p>
<h2>Como funciona</h2>
<ol>
<li><b>Coleta</b>: feed RSS diário do arXiv, salvo em SQLite sem duplicatas.</li>
<li><b>Seleção</b>: pontuação por palavras-chave (machine learning, inferência bayesiana, emuladores,
software...) e uma reordenação feita pelo Claude, que dá notas de ciência de dados e de relevância geral.</li>
<li><b>Resumo</b>: Claude com saída JSON validada, usando só título e abstract; números e termos que não
aparecem no abstract geram aviso.</li>
<li><b>Entrega</b>: e-mail às 7h e este site, publicados pelo GitHub Actions.</li>
</ol>
<p>Código, testes e decisões de projeto: <a href="{REPO_URL}">{REPO_URL}</a>.</p>"""
    (out / "sobre.html").write_text(_page("astro-digest · sobre", sobre), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return len(days)
