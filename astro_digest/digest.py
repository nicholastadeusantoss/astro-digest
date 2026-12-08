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


def _authors(authors: list[str]) -> str:
    return ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")


SITE_URL = os.getenv("SITE_URL", "https://nicholastadeusantoss.github.io/astro-digest")


def _ev(ev: dict, full: bool) -> str:
    if not full:
        return f" <span style='color:#888;font-size:12px'>({escape(ev['local'])})</span>"
    return (f"<blockquote style='margin:4px 0 8px;padding:4px 10px;border-left:3px solid #c9d3ea;color:#555;"
            f"font-size:13px'>“{escape(ev['trecho'])}” <span style='color:#888'>({escape(ev['local'])})</span></blockquote>")


def _analysis_body(i: dict, full: bool) -> str:
    a = i["analysis"]
    r = a["analysis"]
    fonte = "texto completo" if a["source"] == "fulltext" else "só o abstract"
    found = f"{a['evidence_found']}/{a['evidence_total']}"
    ev_line = (f"<p style='font-size:12px;color:#666'>Lido: {fonte} · evidências citadas conferidas no texto: {found}"
               f" · {escape(TIPO_LABEL.get(r['tipo_de_estudo'], r['tipo_de_estudo']))}"
               f" · incerteza {escape(r['incerteza']['nivel'])}: {escape(r['incerteza']['motivos'])}</p>")
    avisos = (f"<p style='color:#a15c00;font-size:12px'>⚠ Checagem automática: {escape('; '.join(a['warnings']))}</p>"
              if a["warnings"] else "")
    resultados = r["resultados"] if full else r["resultados"][:3]
    res_html = "".join(f"<li>{escape(x['afirmacao'])}{_ev(x['evidencia'], full)}</li>" for x in resultados)
    head = f"""
      <p style="margin:4px 0 8px;font-size:15px;color:#333"><i>{escape(r['titulo_pt'])}</i></p>
      <p><b>TL;DR:</b> {escape(r['tldr'])}</p>
      <p><b>Problema:</b> {escape(r['problema'])}</p>"""
    if not full:
        link = f"{SITE_URL}/dias/{i['selected_on']}.html" if i.get("selected_on") else SITE_URL
        return head + f"""
      <p><b>Resultados-chave:</b></p><ul>{res_html}</ul>
      <p><b>Para ciência de dados:</b> {escape(r['relevancia_ciencia_de_dados'])}</p>
      {ev_line}{avisos}
      <p style="font-size:13px"><a href="{escape(link)}">Análise completa no site →</a></p>"""
    m = r["metodo"]
    lim = "".join(f"<li>{escape(x)}</li>" for x in r["limitacoes_dos_autores"]) or "<li>Não mencionadas.</li>"
    obs = "".join(f"<li>{escape(x['ponto'])}{_ev(x['evidencia'], True)}</li>" for x in r["observacoes_criticas"])
    rep = r["reprodutibilidade"]
    links = " ".join(f"<a href='{escape(u)}'>{escape(u)}</a>" for u in rep["links"])
    termos = "".join(f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>" for t in r["termos_tecnicos"])
    return head + f"""
      <p><b>Método</b></p><ul>
        <li><b>Dados:</b> {escape(m['dados'])}</li>
        <li><b>Técnicas:</b> {escape(m['tecnicas'])}</li>
        <li><b>Métricas e comparações:</b> {escape(m['metricas_e_comparacoes'])}</li></ul>
      <p><b>Resultados-chave</b></p><ul>{res_html}</ul>
      <p><b>Limitações declaradas pelos autores</b></p><ul>{lim}</ul>
      {f"<p><b>Observações críticas (inferência do modelo, com evidência)</b></p><ul>{obs}</ul>" if obs else ""}
      <p><b>Reprodutibilidade:</b> código: {escape(rep['codigo'])}; dados: {escape(rep['dados'])} {links}</p>
      <p><b>Para ciência de dados:</b> {escape(r['relevancia_ciencia_de_dados'])}</p>
      {f'<p><b>Termos</b></p><ul style="font-size:13px;color:#444">{termos}</ul>' if termos else ''}
      {ev_line}{avisos}"""


def render_card(i: dict, full: bool = False) -> str:
    """Bloco HTML de um paper. `full=True` (site) mostra a análise inteira com os trechos citados."""
    title = escape(clean_latex(i["title"]))
    meta = f"{escape(i['arxiv_id'])} · {escape(i['primary_category'])} · {escape(_authors(i['authors']))}"
    badge = "novo" if i["announce_type"] == "new" else "cross-list"
    if "rank" in i:
        badge = f"#{i['rank']} · {badge}"
        if i.get("score_ds", 0) >= 6:
            badge += " · ciência de dados"
    why = (f"<p style='background:#f6f8fc;padding:6px 8px;border-radius:4px;font-size:13px'>"
           f"<b>Por que ler:</b> {escape(i['reason'])}</p>") if i.get("reason") else ""
    s = i["summary"]
    if i.get("analysis"):
        body = _analysis_body(i, full)
    elif s:
        r = s["summary"]
        termos = "".join(
            f"<li><b>{escape(t['termo'])}</b>: {escape(t['explicacao'])}</li>" for t in r.get("termos_tecnicos", [])
        )
        avisos = (
            f"<p style='color:#a15c00;font-size:12px'>⚠ Checagem automática: {escape('; '.join(s['warnings']))}</p>"
            if s["warnings"] else ""
        )
        body = f"""
          <p style="margin:4px 0 8px;font-size:15px;color:#333"><i>{escape(r['titulo_pt'])}</i></p>
          <p><b>O que fez:</b> {escape(r['o_que_fez'])}</p>
          <p><b>Como:</b> {escape(r['como_fez'])}</p>
          <p><b>Por que importa:</b> {escape(r['por_que_importa'])}</p>
          {f'<ul style="font-size:13px;color:#444">{termos}</ul>' if termos else ''}
          <p style="font-size:12px;color:#666">{escape(TIPO_LABEL.get(r['tipo_de_estudo'], r['tipo_de_estudo']))}
             · incerteza {escape(r['incerteza']['nivel'])}: {escape(r['incerteza']['motivos'])}</p>
          {avisos}"""
    else:
        body = "<p style='color:#666'><i>Resumo ainda não gerado.</i></p>"
    return f"""
      <div style="border-top:1px solid #ddd;padding:14px 0">
        <span style="font-size:11px;background:#eef;padding:2px 6px;border-radius:4px">{badge}</span>
        <h3 style="margin:6px 0 2px;font-size:17px"><a href="{escape(i['link'])}" style="color:#1a3d7c">{title}</a></h3>
        <div style="font-size:12px;color:#777">{meta}</div>
        {why}
        {body}
      </div>"""


def render_html(items: list[dict], date: str) -> str:
    n_sum = sum(1 for i in items if i["summary"])
    if items and "rank" in items[0]:
        intro = (f"Os {len(items)} papers escolhidos hoje no astro-ph, com prioridade para ciência de dados "
                 "(machine learning, estatística, métodos computacionais).")
    else:
        intro = f"{len(items)} papers no anúncio mais recente, {n_sum} com resumo em português."
    cards = [render_card(i) for i in items]
    return f"""<!DOCTYPE html><html lang="pt-BR"><body style="font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:720px;margin:auto;padding:16px;line-height:1.45">
<h1 style="font-size:22px;margin-bottom:2px">🔭 Digest astro-ph · {escape(date)}</h1>
<p style="color:#555;margin-top:0">{intro}
Resumos gerados por IA a partir do título e do abstract; confira o paper antes de citar.</p>
{''.join(cards)}
<p style="font-size:11px;color:#999;border-top:1px solid #ddd;padding-top:10px">Dados do arXiv. Gerado por
<a href="https://github.com/nicholastadeusantoss/astro-digest">astro-digest</a>.</p>
</body></html>"""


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
