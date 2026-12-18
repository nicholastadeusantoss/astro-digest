"""Paper avulso: análise em três passagens de um paper escolhido à mão (PDF ou arXiv).

Entrada aceita (texto livre, como o corpo de uma issue):
- um ID ou link do arXiv: "2412.01234", "https://arxiv.org/abs/2412.01234v2";
- um link para um PDF: "https://github.com/user-attachments/files/123/paper.pdf" (PDF arrastado
  para a issue) ou qualquer URL terminada em .pdf.

O paper vai para a tabela `papers` (PDFs ganham o ID "pdf-<hash>") e é marcado em `on_demand`,
para não entrar na seleção diária e ganhar uma página própria no site (`avulsos/<id>.html`).
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass

from astro_digest.models import Paper, clean_text, split_arxiv_id

log = logging.getLogger(__name__)

_ARXIV_RX = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv:\s*|(?<![\w./]))"
    r"((?:[a-z\-]+(?:\.[A-Z]{2})?/\d{7})|(?:\d{4}\.\d{4,5}))(v\d+)?(?![\d.])", re.I)
_PDF_RX = re.compile(r"https?://[^\s)<>\]\"']+?(?:\.pdf|/user-attachments/files/[^\s)<>\]\"']+)", re.I)


@dataclass
class Fonte:
    tipo: str  # "arxiv" | "pdf"
    valor: str  # ID do arXiv (com versão, se dada) ou URL do PDF


def achar_fonte(texto: str) -> Fonte:
    """Primeiro PDF ou ID/link do arXiv no texto. Link do arXiv tem prioridade sobre um .pdf do arXiv."""
    texto = texto or ""
    m = _ARXIV_RX.search(texto)
    if m:
        return Fonte("arxiv", m.group(1) + (m.group(2) or ""))
    m = _PDF_RX.search(texto)
    if m:
        return Fonte("pdf", m.group(0).rstrip(".,;"))
    raise ValueError("Não achei um PDF nem um ID/link do arXiv no texto.")


def id_pdf(data: bytes) -> str:
    return "pdf-" + hashlib.sha1(data).hexdigest()[:10]


def _titulo_do_texto(texto: str) -> str:
    for linha in texto.splitlines():
        linha = clean_text(linha)
        if len(linha) >= 15 and not re.match(r"^(arxiv|draft|preprint|accepted|submitted|\d)", linha, re.I):
            return linha[:250]
    return "Paper sem título"


def metadados_pdf(data: bytes) -> tuple[str, list[str]]:
    """(título, autores) dos metadados do PDF; vazios se não houver."""
    try:
        from pypdf import PdfReader

        meta = PdfReader(io.BytesIO(data)).metadata or {}
    except Exception:
        return "", []
    titulo = clean_text(str(meta.get("/Title") or ""))
    autores = [clean_text(a) for a in re.split(r"[;,]| and ", str(meta.get("/Author") or "")) if clean_text(a)]
    if len(titulo) < 10 or titulo.lower().endswith((".dvi", ".tex", ".pdf")) or titulo.lower() == "untitled":
        titulo = ""
    return titulo, autores[:30]


def paper_de_pdf(data: bytes, url: str, texto: str, titulo: str | None = None) -> Paper:
    """Paper "fora do arXiv" a partir do PDF. Sem abstract separado: usa o começo do texto."""
    t_meta, autores = metadados_pdf(data)
    titulo = clean_text(titulo or "") or t_meta or _titulo_do_texto(texto)
    resumo = clean_text(texto[:1500])
    return Paper(arxiv_id=id_pdf(data), version=1, title=titulo, authors=autores, abstract=resumo,
                 categories=[], primary_category="PDF", link=url, pdf_url=url, announce_type="avulso",
                 source="avulso-pdf")


def baixar(url: str, token: str | None = None, timeout: float = 60.0, max_bytes: int = 40_000_000) -> bytes:
    """Baixa o PDF. Anexos de issue (github.com/user-attachments) abrem sem login em repositório
    público; se der 401/403/404, tenta de novo com o token do GitHub."""
    import requests

    headers = {"User-Agent": "astro-digest (+https://github.com/nicholastadeusantoss/astro-digest)"}
    resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
    if resp.status_code in (401, 403, 404) and token and "github.com" in url:
        resp = requests.get(url, headers={**headers, "Authorization": f"Bearer {token}"}, timeout=timeout)
    resp.raise_for_status()
    data = resp.content
    if len(data) > max_bytes:
        raise ValueError(f"PDF grande demais ({len(data) / 1e6:.0f} MB).")
    if not data.startswith(b"%PDF"):
        raise ValueError("O link não devolveu um PDF.")
    return data


def paper_do_arxiv(client, arxiv_id: str) -> Paper:
    """Metadados do paper pela API do arXiv (id_list)."""
    from astro_digest.arxiv_client import API_URL
    from astro_digest.parsers import parse_atom

    base, _ = split_arxiv_id(arxiv_id)
    papers, _ = parse_atom(client._get(API_URL, {"id_list": base, "max_results": 1}))
    if not papers:
        raise ValueError(f"arXiv não encontrou {arxiv_id}.")
    p = papers[0]
    p.announce_type = p.announce_type or "avulso"
    return p
