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


def _authors_full(authors: list[str]) -> str:
    if len(authors) <= 7:
        return ", ".join(authors)
    return ", ".join(authors[:6]) + f" e mais {len(authors) - 6}"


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


def _chips(i: dict) -> str:
    chips = []
    if "rank" in i:
        chips.append(f"<span class='rank'>{int(i['rank'])}</span>")
    if i.get("score_ds", 0) >= 6:
        chips.append("<span class='chip chip-ds'>ciência de dados</span>")
    chips.append(f"<span class='chip'>{'novo' if i['announce_type'] == 'new' else 'cross-list'}</span>")
    chips.append(f"<span class='chip'>{escape(i['primary_category'])}</span>")
    return f"<div class='chips'>{''.join(chips)}</div>"


def _analysis_body(i: dict, collapsible: bool) -> str:
    a = i["analysis"]
    r = a["analysis"]
    m = r["metodo"]
    rep = r["reprodutibilidade"]

    res = "".join(f"<li>{escape(x['afirmacao'])}{_ev(x['evidencia'])}</li>" for x in r["resultados"])
    metodo = (f"<dl class='grid'><dt>Dados</dt><dd>{escape(m['dados'])}</dd>"
              f"<dt>Técnicas</dt><dd>{escape(m['tecnicas'])}</dd>"
              f"<dt>Métricas</dt><dd>{escape(m['metricas_e_comparacoes'])}</dd></dl>")
    lim = "".join(f"<li>{escape(x)}</li>" for x in r["limitacoes_dos_autores"]) or "<li>Não mencionadas.</li>"
    obs = "".join(f"<li>{escape(x['ponto'])}{_ev(x['evidencia'])}</li>" for x in r["observacoes_criticas"])
    links = " ".join(f"<a href='{escape(u)}'>{escape(u)}</a>" for u in rep["links"])
    repro = (f"<p><b>Código:</b> {escape(rep['codigo'])}<br><b>Dados:</b> {escape(rep['dados'])}"
             f"{'<br>' + links if links else ''}</p>")
    termos = "".join(f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>" for t in r["termos_tecnicos"])

    fonte = "texto completo" if a["source"] == "fulltext" else "só o abstract"
    ok = a["evidence_total"] and a["evidence_found"] == a["evidence_total"]
    meta = (f"<div class='meta'><span>Lido: {fonte}</span>"
            f"<span class='{'good' if ok else 'warn'}'>Evidências conferidas: {a['evidence_found']}/{a['evidence_total']}</span>"
            f"<span>{escape(TIPO_LABEL.get(r['tipo_de_estudo'], r['tipo_de_estudo']))}</span>"
            f"<span>Incerteza {escape(r['incerteza']['nivel'])}</span></div>"
            f"<p class='small'>{escape(r['incerteza']['motivos'])}</p>")
    avisos = (f"<p class='alert'>⚠ Checagem automática: {escape('; '.join(a['warnings']))}</p>"
              if a["warnings"] else "")
    return (
        f"<p class='tldr'>{escape(r['tldr'])}</p>"
        + _section("Problema", f"<p>{escape(r['problema'])}</p>", False)
        + _section("Resultados-chave", f"<ol class='list'>{res}</ol>", False)
        + _section("Para ciência de dados", f"<p class='ds'>{escape(r['relevancia_ciencia_de_dados'])}</p>", False)
        + _section("Método", metodo, collapsible)
        + _section("Limitações declaradas pelos autores", f"<ul class='list'>{lim}</ul>", collapsible)
        + _section("Observações críticas (inferência do modelo, com evidência)",
                   f"<ul class='list'>{obs}</ul>" if obs else "", collapsible)
        + _section("Reprodutibilidade", repro, collapsible)
        + _section("Termos técnicos", f"<ul class='list small'>{termos}</ul>" if termos else "", collapsible)
        + meta + avisos
    )


def _summary_body(s: dict) -> str:
    r = s["summary"]
    termos = "".join(f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>"
                     for t in r.get("termos_tecnicos", []))
    avisos = (f"<p class='alert'>⚠ Checagem automática: {escape('; '.join(s['warnings']))}</p>"
              if s["warnings"] else "")
    return (
        f"<p class='tldr'>{escape(r['o_que_fez'])}</p>"
        + _section("Como", f"<p>{escape(r['como_fez'])}</p>", False)
        + _section("Por que importa", f"<p>{escape(r['por_que_importa'])}</p>", False)
        + _section("Termos técnicos", f"<ul class='list small'>{termos}</ul>" if termos else "", False)
        + f"<div class='meta'><span>{escape(TIPO_LABEL.get(r['tipo_de_estudo'], r['tipo_de_estudo']))}</span>"
        f"<span>Incerteza {escape(r['incerteza']['nivel'])}</span></div>{avisos}"
    )


def render_card(i: dict, collapsible: bool = False) -> str:
    """Bloco HTML (com classes) de um paper. `collapsible=True` (site) recolhe as seções longas."""
    title = escape(clean_latex(i["title"]))
    titulo_pt = ""
    if i.get("analysis"):
        titulo_pt = i["analysis"]["analysis"]["titulo_pt"]
        body = _analysis_body(i, collapsible)
    elif i.get("summary"):
        titulo_pt = i["summary"]["summary"]["titulo_pt"]
        body = _summary_body(i["summary"])
    else:
        body = "<p class='small'><i>Resumo ainda não gerado.</i></p>"
    why = f"<div class='why'><b>Por que ler:</b> {escape(i['reason'])}</div>" if i.get("reason") else ""
    aid = escape(i["arxiv_id"])
    links = (f"<div class='links'><a href='{escape(i['link'])}'>arXiv</a>"
             f"<a href='https://arxiv.org/pdf/{aid}'>PDF</a><a href='https://arxiv.org/html/{aid}'>HTML</a></div>")
    return (
        f"<article class='card' id='{aid}'>{_chips(i)}"
        f"<h2 class='title'><a href='{escape(i['link'])}'>{title}</a></h2>"
        + (f"<p class='title-pt'>{escape(titulo_pt)}</p>" if titulo_pt else "")
        + f"<p class='authors'>{escape(_authors_full(i['authors']))} · {aid}</p>"
        f"{why}{body}{links}</article>"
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
    if items and "rank" in items[0]:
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
            lines.append(f"  TL;DR: {i['analysis']['analysis']['tldr']}")
        elif i["summary"]:
            r = i["summary"]["summary"]
            lines.append(f"  {r['titulo_pt']}\n  O que fez: {r['o_que_fez']}")
        lines.append("")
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
