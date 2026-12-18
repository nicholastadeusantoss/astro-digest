"""Monta o digest do dia (HTML e texto) e envia por e-mail via SMTP."""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape

from astro_digest.storage import PaperStore

# Substituições simples de LaTeX comum em títulos/abstracts (e-mail não renderiza MathJax).
_LATEX = {
    r"\times": "×", r"\Lambda": "Λ", r"\lambda": "λ", r"\alpha": "α", r"\beta": "β", r"\gamma": "γ",
    r"\delta": "δ", r"\Delta": "Δ", r"\mu": "μ", r"\nu": "ν", r"\sigma": "σ", r"\Omega": "Ω",
    r"\omega": "ω", r"\pi": "π", r"\rho": "ρ", r"\tau": "τ", r"\phi": "φ", r"\chi": "χ", r"\eta": "η",
    r"\sim": "~", r"\approx": "≈", r"\pm": "±", r"\leq": "≤", r"\geq": "≥", r"\lesssim": "≲",
    r"\gtrsim": "≳", r"\odot": "☉", r"\infty": "∞", r"\rm": "", r"\mathrm": "",
    r"\textit": "", r"\textbf": "", r"\emph": "", r"\textrm": "", r"\it": "", r"\bf": "",
}

TIPO_LABEL = {
    "observacional": "Observacional", "teorico": "Teórico", "simulacao": "Simulação",
    "instrumentacao_metodos": "Instrumentação/métodos", "revisao": "Revisão", "outro": "Outro",
}

# Rótulos fixos do cartão de cada paper, por idioma (o e-mail usa "pt"; o site gera "pt" e "en").
LABELS = {
    "pt": {
        "tipo": TIPO_LABEL, "ds_chip": "ciência de dados", "new": "novo", "cross": "cross-list",
        "and_more": "e mais {n}", "why": "Por que ler:", "problem": "Problema", "results": "Resultados-chave",
        "for_ds": "Para ciência de dados", "method": "Método", "data": "Dados", "techniques": "Técnicas",
        "metrics": "Métricas", "limits": "Limitações declaradas pelos autores", "none_limits": "Não mencionadas.",
        "critical": "Observações críticas (inferência do modelo, com evidência)",
        "repro": "Reprodutibilidade", "code": "Código:", "data_av": "Dados:", "terms": "Termos técnicos",
        "read_full": "Lido: texto completo", "read_abs": "Lido: só o abstract",
        "evidence": "Evidências conferidas", "uncertainty": "Incerteza {x}",
        "levels": {"baixa": "baixa", "media": "média", "média": "média", "alta": "alta"},
        "check": "⚠ Checagem automática:", "no_summary": "Resumo ainda não gerado.",
        "how": "Como", "why_matters": "Por que importa", "fallback": "",
        "pass1": "1ª passagem · Visão panorâmica", "pass2": "2ª passagem · Mergulho (3 a 5 min)",
        "pass3": "3ª passagem · Visão de rua: onde ler a fundo", "duck": "Sem jargão (patinho de borracha)",
        "verdict": {"ler_a_fundo": "Vale ler a fundo", "mergulho": "Vale um mergulho de 5 min",
                    "panorama": "Basta o panorama"},
        "difficulty": {"acessivel": "Leitura acessível", "intermediario": "Leitura intermediária",
                       "avancado": "Leitura avançada"},
        "tip": "Se travar:", "debate": "Debate", "question": "Pergunta", "conclusion": "Conclusão",
        "details": "Detalhes para a leitura atenta", "on_demand": "avulso",
    },
    "en": {
        "tipo": {"observacional": "Observational", "teorico": "Theoretical", "simulacao": "Simulation",
                 "instrumentacao_metodos": "Instrumentation/methods", "revisao": "Review", "outro": "Other"},
        "ds_chip": "data science", "new": "new", "cross": "cross-list",
        "and_more": "and {n} more", "why": "Why read it:", "problem": "Problem", "results": "Key results",
        "for_ds": "For data science", "method": "Method", "data": "Data", "techniques": "Techniques",
        "metrics": "Metrics", "limits": "Limitations stated by the authors", "none_limits": "Not mentioned.",
        "critical": "Critical notes (model's inference, with evidence)",
        "repro": "Reproducibility", "code": "Code:", "data_av": "Data:", "terms": "Technical terms",
        "read_full": "Read: full text", "read_abs": "Read: abstract only",
        "evidence": "Evidence checked", "uncertainty": "Uncertainty: {x}",
        "levels": {"baixa": "low", "media": "medium", "média": "medium", "alta": "high"},
        "check": "⚠ Automatic check:", "no_summary": "Summary not generated yet.",
        "how": "How", "why_matters": "Why it matters",
        "fallback": "English version not available yet for this paper; showing the original Portuguese text.",
        "pass1": "Pass 1 · Bird's-eye view", "pass2": "Pass 2 · Swoop (3 to 5 min)",
        "pass3": "Pass 3 · Street view: where to read closely", "duck": "No jargon (rubber duck)",
        "verdict": {"ler_a_fundo": "Worth a close read", "mergulho": "Worth a 5-minute swoop",
                    "panorama": "The overview is enough"},
        "difficulty": {"acessivel": "Accessible read", "intermediario": "Intermediate read",
                       "avancado": "Advanced read"},
        "tip": "If you get stuck:", "debate": "Debate", "question": "Question", "conclusion": "Conclusion",
        "details": "Details for a careful read", "on_demand": "on demand",
    },
}

_WARN_EN = [
    (re.compile(r"^Trecho citado não encontrado no texto \((.*?)\): (.*)$", re.S), r"Quoted passage not found in the text (\1): \2"),
    (re.compile(r"^Números que não aparecem no texto: (.*)$", re.S), r"Numbers that do not appear in the text: \1"),
    (re.compile(r"^Link que não aparece no texto: (.*)$", re.S), r"Link that does not appear in the text: \1"),
    (re.compile(r"^Local do roteiro não encontrado no texto: (.*)$", re.S), r"Reading-route location not found in the text: \1"),
]


def _warnings(ws: list[str], lang: str) -> list[str]:
    """Avisos das checagens são gravados em PT; no site em inglês, os padrões conhecidos são traduzidos."""
    if lang != "en":
        return ws
    out = []
    for w in ws:
        for rx, rep in _WARN_EN:
            if rx.match(w):
                w = rx.sub(rep, w)
                break
        out.append(w)
    return out


def clean_latex(text: str) -> str:
    """'$w_0w_a$CDM' -> 'w0waCDM', '3$\\times$2' -> '3×2'. Melhor esforço, só para leitura."""
    for cmd, rep in sorted(_LATEX.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(re.escape(cmd) + r"(?![A-Za-z])", rep, text)
    text = re.sub(r"[_^]\{([^}]*)\}", r"\1", text)
    text = re.sub(r"[_^](\w)", r"\1", text)
    text = text.replace("$", "").replace("{", "").replace("}", "").replace("\\", "")
    return re.sub(r"\s+", " ", text).strip()


def recent_items(store: PaperStore, hours: int = 30) -> list[dict]:
    """Papers vistos pela primeira vez nas últimas `hours` horas, com resumo (se houver)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    rows = store.conn.execute(
        "SELECT arxiv_id FROM papers WHERE first_seen_at >= ? "
        "ORDER BY CASE announce_type WHEN 'new' THEN 0 ELSE 1 END, arxiv_id DESC",
        (since,),
    ).fetchall()
    items = []
    for (arxiv_id,) in rows:
        paper = store.conn.execute("SELECT * FROM papers WHERE arxiv_id = ?", (arxiv_id,)).fetchone()
        p = PaperStore._paper_row(paper)
        p["summary"] = store.get_summary(arxiv_id)
        items.append(p)
    return items


SITE_URL = os.getenv("SITE_URL", "https://nicholastadeusantoss.github.io/astro-digest")


def _authors_full(authors: list[str], lang: str = "pt") -> str:
    if len(authors) <= 7:
        return ", ".join(authors)
    return ", ".join(authors[:6]) + " " + LABELS[lang]["and_more"].format(n=len(authors) - 6)


def _ev(ev: dict) -> str:
    return (f"<blockquote class='ev'>“{escape(ev['trecho'])}”"
            f" <span class='ev-loc'>{escape(ev['local'])}</span></blockquote>")


def _section(title: str, inner: str, collapsible: bool, open_: bool = False) -> str:
    if not inner:
        return ""
    if collapsible:
        return (f"<details class='sec'{' open' if open_ else ''}><summary class='label'>{escape(title)}</summary>"
                f"{inner}</details>")
    return f"<div class='sec'><div class='label'>{escape(title)}</div>{inner}</div>"


def _chips(i: dict, L: dict) -> str:
    chips = []
    if "rank" in i:
        chips.append(f"<span class='rank'>{int(i['rank'])}</span>")
    if i.get("score_ds", 0) >= 6:
        chips.append(f"<span class='chip chip-ds'>{L['ds_chip']}</span>")
    if i.get("on_demand"):
        chips.append(f"<span class='chip'>{L['on_demand']}</span>")
    else:
        chips.append(f"<span class='chip'>{L['new'] if i['announce_type'] == 'new' else L['cross']}</span>")
    chips.append(f"<span class='chip'>{escape(i['primary_category'])}</span>")
    return f"<div class='chips'>{''.join(chips)}</div>"


def _analysis_body(i: dict, collapsible: bool, L: dict, lang: str) -> str:
    a = i["analysis"]
    r = a["analysis"]
    m = r["metodo"]
    rep = r["reprodutibilidade"]

    res = "".join(f"<li>{escape(x['afirmacao'])}{_ev(x['evidencia'])}</li>" for x in r["resultados"])
    metodo = (f"<dl class='grid'><dt>{L['data']}</dt><dd>{escape(m['dados'])}</dd>"
              f"<dt>{L['techniques']}</dt><dd>{escape(m['tecnicas'])}</dd>"
              f"<dt>{L['metrics']}</dt><dd>{escape(m['metricas_e_comparacoes'])}</dd></dl>")
    lim = "".join(f"<li>{escape(x)}</li>" for x in r["limitacoes_dos_autores"]) or f"<li>{L['none_limits']}</li>"
    obs = "".join(f"<li>{escape(x['ponto'])}{_ev(x['evidencia'])}</li>" for x in r["observacoes_criticas"])
    links = " ".join(f"<a href='{escape(u)}'>{escape(u)}</a>" for u in rep["links"])
    repro = (f"<p><b>{L['code']}</b> {escape(rep['codigo'])}<br><b>{L['data_av']}</b> {escape(rep['dados'])}"
             f"{'<br>' + links if links else ''}</p>")
    termos = "".join(f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>" for t in r["termos_tecnicos"])

    fonte = L["read_full"] if a["source"] == "fulltext" else L["read_abs"]
    ok = a["evidence_total"] and a["evidence_found"] == a["evidence_total"]
    nivel = L["levels"].get(r["incerteza"]["nivel"], r["incerteza"]["nivel"])
    meta = (f"<div class='meta'><span class='m'>{fonte}</span>"
            f"<span class='m {'good' if ok else 'warn'}'>{L['evidence']}: {a['evidence_found']}/{a['evidence_total']}</span>"
            f"<span class='m'>{escape(L['tipo'].get(r['tipo_de_estudo'], r['tipo_de_estudo']))}</span>"
            f"<span class='m'>{escape(L['uncertainty'].format(x=nivel))}</span></div>"
            f"<p class='small'>{escape(r['incerteza']['motivos'])}</p>")
    ws = _warnings(a["warnings"], lang) + list(i.get("extra_warnings", []))
    avisos = f"<p class='alert'>{L['check']} {escape('; '.join(ws))}</p>" if ws else ""
    if "mergulho" in r:
        return _three_pass_body(r, collapsible, L, res, metodo, lim, obs, repro, termos) + meta + avisos
    return (
        f"<p class='tldr'>{escape(r['tldr'])}</p>"
        + _section(L["problem"], f"<p>{escape(r['problema'])}</p>", False)
        + _section(L["results"], f"<ol class='list'>{res}</ol>", False)
        + _section(L["for_ds"], f"<p class='ds'>{escape(r['relevancia_ciencia_de_dados'])}</p>", False)
        + _section(L["method"], metodo, collapsible)
        + _section(L["limits"], f"<ul class='list'>{lim}</ul>", collapsible)
        + _section(L["critical"], f"<ul class='list'>{obs}</ul>" if obs else "", collapsible)
        + _section(L["repro"], repro, collapsible)
        + _section(L["terms"], f"<ul class='list small'>{termos}</ul>" if termos else "", collapsible)
        + meta + avisos
    )


def _three_pass_body(r: dict, collapsible: bool, L: dict, res: str, metodo: str, lim: str, obs: str,
                     repro: str, termos: str) -> str:
    """Leitura em três passagens (análises inv-v3 em diante): panorâmica, mergulho, visão de rua."""
    pan, mer = r["panoramica"], r["mergulho"]
    v = pan["veredito"]
    pass1 = (f"<div class='verdict-row'><span class='verdict verdict-{escape(v)}'>{escape(L['verdict'].get(v, v))}</span>"
             f"<span class='chip'>{escape(L['difficulty'].get(pan['dificuldade'], pan['dificuldade']))}</span></div>"
             f"<p class='tldr'>{escape(r['tldr'])}</p>"
             f"<p class='verdict-why'>{escape(pan['motivo'])}</p>"
             f"<p class='small'><b>{L['tip']}</b> {escape(pan['dica_de_leitura'])}</p>")
    pass2 = (f"<dl class='grid'><dt>{L['debate']}</dt><dd>{escape(mer['debate'])}</dd>"
             f"<dt>{L['question']}</dt><dd>{escape(mer['pergunta'])}</dd>"
             f"<dt>{L['method']}</dt><dd>{escape(mer['metodo'])}</dd>"
             f"<dt>{L['conclusion']}</dt><dd>{escape(mer['conclusao'])}</dd></dl>")
    rua = "".join(f"<li><b>{escape(x['local'])}</b>: {escape(x['o_que_procurar'])}</li>" for x in r["visao_de_rua"])
    return (
        _section(L["pass1"], pass1, False)
        + _section(L["pass2"], pass2, False)
        + _section(L["duck"], f"<p class='duck'>{escape(r['patinho_de_borracha'])}</p>", False)
        + _section(L["for_ds"], f"<p class='ds'>{escape(r['relevancia_ciencia_de_dados'])}</p>", False)
        + _section(L["pass3"], f"<ol class='list route'>{rua}</ol>", False)
        + (f"<div class='label details-label'>{L['details']}</div>" if collapsible else "")
        + _section(L["results"], f"<ol class='list'>{res}</ol>", collapsible)
        + _section(L["problem"], f"<p>{escape(r['problema'])}</p>", collapsible)
        + _section(L["method"], metodo, collapsible)
        + _section(L["limits"], f"<ul class='list'>{lim}</ul>", collapsible)
        + _section(L["critical"], f"<ul class='list'>{obs}</ul>" if obs else "", collapsible)
        + _section(L["repro"], repro, collapsible)
        + _section(L["terms"], f"<ul class='list small'>{termos}</ul>" if termos else "", collapsible)
    )


def _summary_body(s: dict, L: dict, lang: str) -> str:
    r = s["summary"]
    termos = "".join(f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>"
                     for t in r.get("termos_tecnicos", []))
    ws = _warnings(s["warnings"], lang)
    avisos = f"<p class='alert'>{L['check']} {escape('; '.join(ws))}</p>" if ws else ""
    nivel = L["levels"].get(r["incerteza"]["nivel"], r["incerteza"]["nivel"])
    return (
        f"<p class='tldr'>{escape(r['o_que_fez'])}</p>"
        + _section(L["how"], f"<p>{escape(r['como_fez'])}</p>", False)
        + _section(L["why_matters"], f"<p>{escape(r['por_que_importa'])}</p>", False)
        + _section(L["terms"], f"<ul class='list small'>{termos}</ul>" if termos else "", False)
        + f"<div class='meta'><span>{escape(L['tipo'].get(r['tipo_de_estudo'], r['tipo_de_estudo']))}</span>"
        f"<span>{escape(L['uncertainty'].format(x=nivel))}</span></div>{avisos}"
    )


def localize(i: dict, lang: str) -> dict:
    """Item pronto para o idioma pedido. Em "en", usa a tradução gravada; sem tradução, cai no
    original em português com um aviso (`fallback`)."""
    if lang == "pt":
        return i
    t = i.get("translation_en")
    if not (t and i.get("analysis")):
        return {**i, "fallback": True}
    analysis = {**i["analysis"], "analysis": t["analysis"]}
    return {**i, "analysis": analysis, "reason": t["reason"] or i.get("reason"),
            "extra_warnings": t["warnings"], "summary": None}


def render_card(i: dict, collapsible: bool = False, lang: str = "pt") -> str:
    """Bloco HTML (com classes) de um paper. `collapsible=True` (site) recolhe as seções longas.
    `lang="en"` espera um item já passado por `localize`."""
    L = LABELS[lang]
    body_lang = "pt" if i.get("fallback") else lang
    title = escape(clean_latex(i["title"]))
    paper_link = escape(i["link"]) if i.get("link") else "#"
    titulo_pt = ""
    if i.get("analysis"):
        titulo_pt = i["analysis"]["analysis"]["titulo_pt"]
        body = _analysis_body(i, collapsible, LABELS[body_lang], body_lang)
    elif i.get("summary"):
        titulo_pt = i["summary"]["summary"]["titulo_pt"]
        body = _summary_body(i["summary"], LABELS[body_lang], body_lang)
    else:
        body = f"<p class='small'><i>{L['no_summary']}</i></p>"
    note = f"<p class='alert' lang='en'>{L['fallback']}</p>" if i.get("fallback") and L["fallback"] else ""
    why = f"<div class='why'><b>{L['why']}</b> {escape(i['reason'])}</div>" if i.get("reason") else ""
    if i.get("fallback") and body_lang != lang:
        body = f"<div lang='pt-BR'>{body}</div>"
    aid = escape(i["arxiv_id"])
    if aid.startswith("pdf-"):  # PDF avulso, fora do arXiv
        links = f"<div class='links'><a href='{escape(i['link'])}'>PDF</a></div>" if i.get("link") else ""
    else:
        links = (f"<div class='links'><a href='{escape(i['link'])}'>arXiv</a>"
                 f"<a href='https://arxiv.org/pdf/{aid}'>PDF</a><a href='https://arxiv.org/html/{aid}'>HTML</a></div>")
    return (
        f"<article class='card' id='{aid}'>{_chips(i, L)}"
        f"<h2 class='title'><a href='{paper_link}'>{title}</a></h2>"
        + (f"<p class='title-pt'>{escape(titulo_pt)}</p>" if titulo_pt else "")
        + f"<p class='authors'>{escape(_authors_full(i['authors'], lang) or '—')}"
        + (f" · {aid}" if not aid.startswith("pdf-") else "") + "</p>"
        f"{note}{why}{body}{links}</article>"
    )


# ----- e-mail: o mesmo HTML do site, com estilos inline (clientes de e-mail ignoram <style>/variáveis) -----

ACCENT = "#3b5bdb"
EMAIL_STYLES = {
    "card": "background:#ffffff;border:1px solid #e6e8f0;border-radius:12px;padding:20px 22px;margin:0 0 18px",
    "chips": "margin:0 0 8px",
    "rank": f"display:inline-block;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;"
            "border-radius:10px;padding:2px 8px;margin-right:6px",
    "chip": "display:inline-block;background:#f1f3f9;color:#4a5068;font-size:11px;border-radius:10px;"
            "padding:2px 8px;margin-right:4px",
    "chip-ds": "background:#e6f4ea;color:#1e7a3c",
    "title": "font-size:19px;line-height:1.3;margin:4px 0 4px",
    "title-pt": "font-style:italic;color:#4a5068;margin:0 0 4px;font-size:15px",
    "authors": "color:#80869c;font-size:12px;margin:0 0 12px",
    "why": "background:#f3f5fd;border-left:3px solid " + ACCENT + ";padding:8px 12px;border-radius:6px;"
           "font-size:14px;margin:0 0 12px",
    "tldr": "font-size:16px;font-weight:600;margin:0 0 12px;color:#1d2033",
    "sec": "margin:0 0 12px",
    "label": "text-transform:uppercase;letter-spacing:.06em;font-size:11px;font-weight:700;color:#80869c;"
             "margin:0 0 4px",
    "list": "margin:4px 0;padding-left:20px",
    "ev": "margin:4px 0 8px;padding:4px 10px;border-left:3px solid #d5daea;color:#5a6075;font-size:13px",
    "ev-loc": "color:#9aa0b4;font-size:12px",
    "ds": "margin:0",
    "grid": "margin:0",
    "meta": "font-size:12px;color:#5a6075;margin:12px 0 2px",
    "good": "color:#1e7a3c",
    "warn": "color:#a15c00",
    "small": "font-size:12px;color:#80869c;margin:2px 0",
    "alert": "background:#fff4e5;color:#8a4b00;font-size:12px;padding:6px 10px;border-radius:6px",
    "links": "margin-top:12px;font-size:13px",
    "verdict-row": "margin:0 0 8px",
    "verdict": "display:inline-block;font-weight:700;font-size:13px;border-radius:10px;padding:3px 10px;margin-right:6px",
    "verdict-ler_a_fundo": "background:#e6f4ea;color:#1e7a3c",
    "verdict-mergulho": "background:#e8edff;color:#3b5bdb",
    "verdict-panorama": "background:#f1f3f9;color:#4a5068",
    "verdict-why": "margin:0 0 6px;font-size:14px",
    "duck": "margin:0;background:#fff8e1;border-radius:6px;padding:8px 12px",
    "route": "margin:4px 0;padding-left:20px",
    "details-label": "",
    "m": "margin-right:12px",
}


def inline_styles(html: str) -> str:
    """Troca class='a b' por style='...' (estilos de EMAIL_STYLES), para o HTML funcionar no Gmail/Outlook."""
    def repl(m: re.Match) -> str:
        styles = ";".join(EMAIL_STYLES[c] for c in m.group(2).split() if c in EMAIL_STYLES)
        return f"style=\"{styles}\"" if styles else ""
    html = re.sub(r"class=(['\"])([^'\"]*)\1", repl, html)
    html = html.replace("<dt>", "<dt style='font-weight:600;font-size:13px;color:#4a5068'>")
    html = html.replace("<dd>", "<dd style='margin:0 0 6px'>").replace("<p>", "<p style='margin:0'>")
    html = html.replace("<a href=", f"<a style='color:{ACCENT}' href=")
    return html.replace("</a><a ", "</a> · <a ")


def render_html(items: list[dict], date: str) -> str:
    """E-mail do dia: o mesmo conteúdo da página do site, em HTML compatível com clientes de e-mail."""
    if items and items[0].get("on_demand"):
        intro = ("Paper avulso que você pediu, analisado no formato do digest. Análise gerada por IA (Claude) "
                 "a partir do texto completo, com os trechos citados conferidos automaticamente. "
                 "Confira o paper antes de citar.")
        site_link = f"{SITE_URL}/avulsos/{items[0]['arxiv_id']}.html"
    elif items and "rank" in items[0]:
        intro = (f"Os {len(items)} papers escolhidos hoje no astro-ph, com prioridade para ciência de dados. "
                 "Análises geradas por IA (Claude) a partir do texto completo, com os trechos citados conferidos "
                 "automaticamente. Confira o paper antes de citar.")
        day = items[0].get("selected_on")
        site_link = f"{SITE_URL}/dias/{day}.html" if day else SITE_URL
    else:
        n_sum = sum(1 for i in items if i.get("summary"))
        intro = f"{len(items)} papers no anúncio mais recente, {n_sum} com resumo em português."
        site_link = SITE_URL
    cards = inline_styles("".join(render_card(i) for i in items))
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;background:#f5f6fa;font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif;color:#1d2033;line-height:1.55">
<div style="max-width:700px;margin:auto;padding:0 12px 24px">
<div style="background:#0b1026;background-image:linear-gradient(135deg,#0b1026,#1b2a6b);color:#fff;border-radius:0 0 14px 14px;padding:22px 24px;margin-bottom:18px">
<div style="font-size:13px;opacity:.75">🔭 astro-digest</div>
<div style="font-size:24px;font-weight:700;margin:2px 0 6px">Digest astro-ph · {escape(date)}</div>
<div style="font-size:14px;opacity:.85">{intro}</div>
<div style="margin-top:10px"><a href="{escape(site_link)}" style="color:#b9c8ff;font-size:13px">Ver no site →</a></div>
</div>
{cards}
<p style="font-size:11px;color:#9aa0b4;text-align:center">Dados do arXiv. Gerado por
<a href="https://github.com/nicholastadeusantoss/astro-digest" style="color:#9aa0b4">astro-digest</a>.</p>
</div></body></html>"""


def render_text(items: list[dict], date: str) -> str:
    lines = [f"Digest astro-ph · {date} · {len(items)} papers", ""]
    for i in items:
        lines.append(f"* {clean_latex(i['title'])}\n  {i['link']}")
        if i.get("reason"):
            lines.append(f"  Por que ler: {i['reason']}")
        if i.get("analysis"):
            r = i["analysis"]["analysis"]
            if "panoramica" in r:
                v = LABELS["pt"]["verdict"].get(r["panoramica"]["veredito"], "")
                lines.append(f"  {v}: {r['panoramica']['motivo']}")
            lines.append(f"  TL;DR: {r['tldr']}")
            if "patinho_de_borracha" in r:
                lines.append(f"  Sem jargão: {r['patinho_de_borracha']}")
            for x in r.get("visao_de_rua", []):
                lines.append(f"  Ler a fundo, {x['local']}: {x['o_que_procurar']}")
        elif i["summary"]:
            r = i["summary"]["summary"]
            lines.append(f"  {r['titulo_pt']}\n  O que fez: {r['o_que_fez']}")
        lines.append("")
    return "\n".join(lines)


def render_markdown(i: dict, pagina: str = "") -> str:
    """Resumo em Markdown (comentário na issue que pediu o paper avulso): as três passagens."""
    lines = [f"### {clean_latex(i['title'])}"]
    a = i.get("analysis")
    if not a:
        return "\n".join(lines + ["", "Análise ainda não gerada."])
    r = a["analysis"]
    L = LABELS["pt"]
    if r.get("titulo_pt"):
        lines.append(f"_{r['titulo_pt']}_")
    lines.append("")
    if "panoramica" in r:
        pan, mer = r["panoramica"], r["mergulho"]
        lines += [f"**{L['verdict'].get(pan['veredito'], pan['veredito'])}** · "
                  f"{L['difficulty'].get(pan['dificuldade'], pan['dificuldade'])}", "",
                  f"**{r['tldr']}**", "", pan["motivo"], "", f"_{L['tip']}_ {pan['dica_de_leitura']}", "",
                  f"#### {L['pass2']}",
                  f"- **{L['debate']}:** {mer['debate']}", f"- **{L['question']}:** {mer['pergunta']}",
                  f"- **{L['method']}:** {mer['metodo']}", f"- **{L['conclusion']}:** {mer['conclusao']}", "",
                  f"#### {L['duck']}", r["patinho_de_borracha"], "",
                  f"#### {L['for_ds']}", r["relevancia_ciencia_de_dados"], "",
                  f"#### {L['pass3']}"]
        lines += [f"{n}. **{x['local']}**: {x['o_que_procurar']}" for n, x in enumerate(r["visao_de_rua"], 1)]
    else:
        lines += [f"**{r['tldr']}**"]
    fonte = L["read_full"] if a["source"] == "fulltext" else L["read_abs"]
    lines += ["", f"<sub>{fonte} · {L['evidence']}: {a['evidence_found']}/{a['evidence_total']}</sub>"]
    if a["warnings"]:
        lines += ["", f"> {L['check']} " + "; ".join(a["warnings"])]
    if pagina:
        lines += ["", f"**[Análise completa no site, com evidências →]({pagina})**",
                  "<sub>A página fica no ar em alguns minutos, depois do deploy do site.</sub>"]
    return "\n".join(lines)


def send_email(subject: str, html: str, text: str) -> None:
    """Envia via SMTP com SSL. Gmail: SMTP_USER = seu e-mail, SMTP_PASSWORD = senha de app."""
    user = os.environ["SMTP_USER"]
    to = os.getenv("EMAIL_TO") or user
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.getenv("EMAIL_FROM") or user
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=60) as smtp:
        smtp.login(user, os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
