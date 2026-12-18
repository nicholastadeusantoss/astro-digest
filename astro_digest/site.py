"""Gera um site estático (GitHub Pages), em português e inglês, com os papers escolhidos de cada dia.

site/
  index.html             papers do dia mais recente + links para os anteriores
  dias/AAAA-MM-DD.html   uma página por dia
  arquivo.html           lista de todos os dias
  sobre.html             como o pipeline funciona
  en/...                 as mesmas páginas, em inglês (mesmos nomes de arquivo, para o seletor PT/EN
                         trocar de idioma na mesma página)
"""

from __future__ import annotations

from datetime import date as Date
from html import escape
from pathlib import Path

from astro_digest.digest import SITE_URL, clean_latex, localize, render_card
from astro_digest.enviar import TEXTOS, pagina as pagina_enviar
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
.right{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.lang{display:inline-flex;border:1px solid #ffffff40;border-radius:999px;padding:2px;font-size:12px;font-weight:700}
.lang a,.lang span{padding:3px 10px;border-radius:999px;color:#c9d2ff;letter-spacing:.04em}
.lang a:hover{color:#fff;text-decoration:none;background:#ffffff1a}.lang span{background:#fff;color:#0b1026}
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
.verdict-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 10px}
.verdict{font-weight:700;font-size:13px;border-radius:999px;padding:4px 12px}
.verdict-ler_a_fundo{background:var(--good-soft);color:var(--good)}
.verdict-mergulho{background:var(--accent-soft);color:var(--accent)}
.verdict-panorama{background:var(--chip);color:var(--chip-fg)}
.sec .tldr{margin:0 0 8px}.verdict-why{margin:0 0 6px!important;font-size:15px}
.duck{background:var(--warn-soft);border-radius:8px;padding:10px 14px!important}
.route li::marker{color:var(--accent);font-weight:700}
.details-label{margin:22px 0 8px}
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
.title{font-size:19px}.tldr{font-size:16.5px}.grid{grid-template-columns:1fr}.topbar nav a{margin:0 14px 0 0}
.right{gap:12px}}
"""


_MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

T = {
    "pt": {
        "html_lang": "pt-BR", "today": "Hoje", "archive": "Arquivo", "about": "Sobre",
        "desc": "Três papers do arXiv astro-ph por dia, com prioridade para ciência de dados, analisados em português.",
        "footer": "Dados do <a href='https://arxiv.org'>arXiv</a>. Análises geradas por IA (Claude) a partir do texto "
                  "completo, com os trechos citados conferidos automaticamente; confira o paper antes de citar.",
        "code": "Código em", "switch": "Idioma",
        "hero_day": "{n} papers anunciados no arXiv astro-ph e escolhidos em {d}, com prioridade para ciência de "
                    "dados na astrofísica.",
        "day_heading": "Digest de {d}", "today_heading": "Os papers de hoje", "prev": "Dias anteriores",
        "full_archive": "Ver o arquivo completo →", "soon": "Em breve", "no_sel": "Ainda não há papers selecionados.",
        "archive_hero": "{n} dias publicados.", "empty": "Vazio por enquanto.",
        "index_title": "astro-digest · papers de astrofísica em português", "archive_title": "astro-digest · arquivo",
        "about_title": "astro-digest · sobre", "about_hero": "Papers de astrofísica em português, todo dia útil.",
        "on_demand_heading": "Papers avulsos",
        "on_demand_hero": "Paper avulso, pedido à mão e analisado no formato do digest.",
    },
    "en": {
        "html_lang": "en", "today": "Today", "archive": "Archive", "about": "About",
        "desc": "Three arXiv astro-ph papers a day, with a focus on data science, analyzed by AI with checked quotes.",
        "footer": "Data from <a href='https://arxiv.org'>arXiv</a>. Analyses generated by AI (Claude) from the full "
                  "text in Portuguese and translated to English; quoted passages are kept verbatim and checked "
                  "automatically. Check the paper before citing.",
        "code": "Code at", "switch": "Language",
        "hero_day": "{n} papers announced on arXiv astro-ph and picked on {d}, with a focus on data science in "
                    "astrophysics.",
        "day_heading": "Digest for {d}", "today_heading": "Today's papers", "prev": "Previous days",
        "full_archive": "See the full archive →", "soon": "Coming soon", "no_sel": "No papers selected yet.",
        "archive_hero": "{n} days published.", "empty": "Empty for now.",
        "index_title": "astro-digest · daily astrophysics papers, explained", "archive_title": "astro-digest · archive",
        "about_title": "astro-digest · about", "about_hero": "Astrophysics papers, analyzed every weekday.",
        "on_demand_heading": "On-demand papers",
        "on_demand_hero": "A paper requested by hand and analyzed in the digest format.",
    },
}

# Na raiz do site: quem já escolheu EN (ou usa o navegador em outro idioma e nunca escolheu) vai para /en/.
_REDIRECT_JS = """<script>try{var l=localStorage.getItem('lang');
if(l==='en'||(!l&&!/^pt/i.test(navigator.language||'pt')))location.replace('en/'+location.hash)}catch(e){}</script>"""


def _fmt(day: str, lang: str = "pt") -> str:
    d = Date.fromisoformat(day)
    return d.strftime("%d/%m/%Y") if lang == "pt" else f"{_MONTHS_EN[d.month - 1]} {d.day}, {d.year}"


def _page(lang: str, path: str, title: str, hero: str, body: str) -> str:
    """`path` é o caminho da página dentro do idioma (ex.: 'dias/2026-12-08.html'); a versão no outro
    idioma tem o mesmo caminho, com ou sem o prefixo 'en/'."""
    t = T[lang]
    root = "../" * path.count("/")                       # raiz do idioma
    site_root = root + ("../" if lang == "en" else "")   # raiz do site
    pt_href, en_href = site_root + path, site_root + "en/" + path
    if lang == "pt":
        switch = f"<span>PT</span><a href='{en_href}' hreflang='en' data-lang='en'>EN</a>"
    else:
        switch = f"<a href='{pt_href}' hreflang='pt-BR' data-lang='pt'>PT</a><span>EN</span>"
    redirect = _REDIRECT_JS if (lang == "pt" and path == "index.html") else ""
    return f"""<!DOCTYPE html>
<html lang="{t['html_lang']}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>{redirect}
<meta name="description" content="{escape(t['desc'])}">
<link rel="alternate" hreflang="pt-BR" href="{pt_href}"><link rel="alternate" hreflang="en" href="{en_href}">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🔭</text></svg>">
<style>{CSS}</style></head>
<body>
<div class="hero"><div class="wrap">
<div class="topbar"><a class="brand" href="{root}index.html">🔭 astro-digest</a>
<div class="right"><nav><a href="{root}index.html">{t['today']}</a><a href="{root}arquivo.html">{t['archive']}</a>
<a href="{root}enviar.html">{TEXTOS[lang]['nav']}</a><a href="{root}sobre.html">{t['about']}</a>
<a href="{REPO_URL}">GitHub</a></nav>
<div class="lang" role="group" aria-label="{t['switch']}">{switch}</div></div></div>
<div class="hero-body">{hero}</div>
</div></div>
<main class="wrap">
{body}
</main>
<footer class="wrap">{t['footer']}<br>
{t['code']} <a href="{REPO_URL}">{REPO_URL.removeprefix('https://')}</a>.</footer>
<script>document.querySelectorAll('.lang a').forEach(function(a){{a.addEventListener('click',function(){{
try{{localStorage.setItem('lang',a.dataset.lang)}}catch(e){{}}
if(location.hash)a.href=a.getAttribute('href')+location.hash}})}})</script>
</body></html>"""


def _short(text: str, n: int = 70) -> str:
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _day_hero(day: str, items: list[dict], heading: str, lang: str) -> str:
    toc = "".join(f"<a href='#{escape(i['arxiv_id'])}'><b>{int(i.get('rank', n + 1))}</b>"
                  f"<span>{escape(_short(clean_latex(i['title'])))}</span></a>" for n, i in enumerate(items))
    intro = T[lang]["hero_day"].format(n=len(items), d=_fmt(day, lang))
    return f"<h1>{escape(heading)}</h1><p>{intro}</p><div class='toc'>{toc}</div>"


def _day_cards(items: list[dict], lang: str) -> str:
    return "".join(render_card(localize(i, lang), collapsible=True, lang=lang) for i in items)


def _day_link(store: PaperStore, day: str, lang: str) -> str:
    titles = [_short(clean_latex(i["title"]), 60) for i in store.selection(day)]
    return (f"<li><a href='dias/{day}.html'><b>{_fmt(day, lang)}</b>"
            f"<span>{escape(' · '.join(titles))}</span></a></li>")


SOBRE = {
    "pt": """<div class="prose">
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
<li><b>Leitura em três passagens</b> (método de David Stuckler): cada análise começa com uma visão panorâmica
(vale ler a fundo?), um mergulho de 3 a 5 minutos (debate, pergunta, método, conclusão), uma explicação sem
jargão e um roteiro de "visão de rua" com as seções que valem a leitura atenta.</li>
<li><b>Versão em inglês</b>: uma segunda chamada traduz a análise já conferida. Os trechos citados, links e
termos técnicos não passam pela tradução, e números novos na versão em inglês viram aviso.</li>
<li><b>Entrega</b>: e-mail às 7h e este site, publicados pelo GitHub Actions.</li>
</ol>
<p>Código, testes e decisões de projeto: <a href="{repo}">{repo}</a>.</p></div>""",
    "en": """<div class="prose">
<p>Every weekday, a Python pipeline collects the new papers from <b>arXiv astro-ph</b>
({n_papers} in the database so far), picks the three most relevant for people working on
<b>data science applied to astrophysics</b>, and writes an analysis of each one from the full text.</p>
<h2>How it works</h2>
<ol>
<li><b>Collection</b>: arXiv's daily RSS feed, stored in SQLite without duplicates.</li>
<li><b>Selection</b>: keyword scoring (machine learning, Bayesian inference, emulators, software...) followed by
a re-ranking by Claude, which scores data-science relevance and general relevance.</li>
<li><b>Analysis</b>: Claude reads the full text (arXiv HTML, with the PDF as a fallback) and returns validated
JSON with the problem, method, results, limitations and reproducibility. Every result quotes a verbatim passage
from the paper, and the pipeline checks that the passage, the numbers and the links really appear in the text.</li>
<li><b>Three-pass reading</b> (David Stuckler's method): each analysis opens with a bird's-eye view (is it
worth a close read?), a 3-to-5-minute swoop (debate, question, method, conclusion), a jargon-free explanation
and a "street view" route through the sections worth reading carefully.</li>
<li><b>English version</b>: the analysis is written in Portuguese (the project's main audience) and a second call
translates the already-checked analysis. Quoted passages, links and technical terms never go through the
translation, and any number that shows up only in the English version is flagged on the page.</li>
<li><b>Delivery</b>: a 7 a.m. e-mail (Brasília time) and this website, published by GitHub Actions.</li>
</ol>
<p>Code, tests and design decisions: <a href="{repo}">{repo}</a>.</p></div>""",
}


def _write(out: Path, lang: str, path: str, html: str) -> None:
    target = out / ("en" if lang == "en" else "") / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")


def build_site(store: PaperStore, outdir: str | Path, recent: int = 10) -> int:
    """Gera o site nos dois idiomas. Retorna o número de dias publicados."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    days = store.selection_days()
    selections = {day: store.selection(day) for day in days}
    avulsos = [i for i in store.on_demand() if i.get("analysis")]
    n_papers = store.count()

    for lang in ("pt", "en"):
        t = T[lang]
        for day in days:
            path = f"dias/{day}.html"
            _write(out, lang, path, _page(
                lang, path, f"astro-digest · {_fmt(day, lang)}",
                _day_hero(day, selections[day], t["day_heading"].format(d=_fmt(day, lang)), lang),
                _day_cards(selections[day], lang)))

        if days:
            latest = days[0]
            hero = _day_hero(latest, selections[latest], t["today_heading"], lang)
            body = _day_cards(selections[latest], lang)
            others = "".join(_day_link(store, d, lang) for d in days[1:recent + 1])
            if others:
                body += (f"<h2 class='section'>{t['prev']}</h2><ul class='days'>{others}</ul>"
                         f"<p><a href='arquivo.html'>{t['full_archive']}</a></p>")
        else:
            hero = f"<h1>{t['soon']}</h1><p>{t['no_sel']}</p>"
            body = ""
        _write(out, lang, "index.html", _page(lang, "index.html", t["index_title"], hero, body))

        for i in avulsos:
            path = f"avulsos/{i['arxiv_id']}.html"
            title = _short(clean_latex(i["title"]), 90)
            hero = f"<h1>{escape(title)}</h1><p>{t['on_demand_hero']}</p>"
            _write(out, lang, path, _page(lang, path, f"astro-digest · {title}", hero, _day_cards([i], lang)))

        archive = "".join(_day_link(store, d, lang) for d in days)
        avulsos_html = "".join(
            f"<li><a href='avulsos/{escape(i['arxiv_id'])}.html'><b>{_fmt(i['requested_at'][:10], lang)}</b>"
            f"<span>{escape(_short(clean_latex(i['title']), 90))}</span></a></li>" for i in avulsos)
        _write(out, lang, "arquivo.html", _page(
            lang, "arquivo.html", t["archive_title"],
            f"<h1>{t['archive']}</h1><p>{t['archive_hero'].format(n=len(days))}</p>",
            (f"<ul class='days'>{archive}</ul>" if archive else f"<div class='prose'>{t['empty']}</div>")
            + (f"<h2 class='section' id='avulsos'>{t['on_demand_heading']}</h2><ul class='days'>{avulsos_html}</ul>"
               if avulsos_html else "")))

        te = TEXTOS[lang]
        _write(out, lang, "enviar.html", _page(
            lang, "enviar.html", te["title"], f"<h1>{te['h1']}</h1><p>{te['hero']}</p>",
            pagina_enviar(lang, REPO_URL.removeprefix("https://github.com/"), SITE_URL)))

        _write(out, lang, "sobre.html", _page(
            lang, "sobre.html", t["about_title"], f"<h1>{t['about']}</h1><p>{t['about_hero']}</p>",
            SOBRE[lang].format(n_papers=n_papers, repo=REPO_URL)))
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return len(days)
