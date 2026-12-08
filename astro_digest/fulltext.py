"""Texto completo de um paper a partir da versão HTML do arXiv (LaTeXML).

https://arxiv.org/html/<id>v<versão> existe para a maioria dos papers recentes enviados em
LaTeX. O parser (só biblioteca padrão) mantém títulos de seção, parágrafos, legendas de figuras
e tabelas e o `alttext` das fórmulas, e descarta referências, notas de rodapé de navegação e
scripts. O resultado é texto simples com marcadores, pronto para o prompt:

    ## 3 Methods
    parágrafo...
    [Figure 2] legenda...
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

import io
import logging

log = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)  # avisos de fontes do pypdf poluem o log


def _sem_surrogates(text: str) -> str:
    """Remove caracteres inválidos em UTF-8 (surrogates soltos que alguns PDFs/HTMLs geram)."""
    return re.sub(r"[\ud800-\udfff]", "", text)

HTML_URL = "https://arxiv.org/html/{arxiv_id}v{version}"
PDF_URL = "https://arxiv.org/pdf/{arxiv_id}v{version}"
MAX_CHARS = 60_000  # ~15 mil tokens; corta o fim (apêndices) se passar

_SKIP_TAGS = {"script", "style", "nav", "header", "footer", "button", "svg"}
_SKIP_CLASSES = ("ltx_bibliography", "ltx_page_footer", "ltx_page_header", "ltx_authors",
                 "ltx_dates", "ltx_role_footnote", "ltx_TOC", "package-alerts", "ltx_note_outer")
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCKS = {"p", "div", "li", "figcaption", "td", "th", "tr", "blockquote", "section", "figure", "table"}


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip_depth = 0          # >0 enquanto estamos dentro de algo descartado
        self._stack: list[tuple[str, bool]] = []  # (tag, abriu um skip?)
        self._heading = False
        self._math_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        skip = tag in _SKIP_TAGS or any(c in cls for c in _SKIP_CLASSES)
        if tag in ("br", "img", "hr", "meta", "link", "input"):
            return  # tags vazias não entram na pilha
        self._stack.append((tag, skip))
        if skip:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "math":
            self._math_depth += 1
            alt = a.get("alttext")
            if alt:
                self.out.append(f" ${alt}$ ")
            return
        if tag in _HEADINGS:
            self._heading = True
            self.out.append("\n\n## ")
        elif tag == "figure":
            kind = "Table" if "ltx_table" in cls else "Figure"
            self.out.append(f"\n[{kind}] ")
        elif tag in _BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        # desempilha até achar a tag (HTML real nem sempre fecha tudo)
        while self._stack:
            t, skip = self._stack.pop()
            if skip:
                self._skip_depth -= 1
            elif t == "math":
                self._math_depth -= 1
            elif t in _HEADINGS:
                self._heading = False
                self.out.append("\n")
            if t == tag:
                break

    def handle_data(self, data):
        if self._skip_depth or self._math_depth:
            return  # o conteúdo MathML já foi trocado pelo alttext
        self.out.append(data)


def html_to_text(html: str, max_chars: int = MAX_CHARS) -> str:
    parser = _Extractor()
    parser.feed(html)
    text = _sem_surrogates("".join(parser.out))
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n", 1)[0] + "\n\n[... texto cortado por tamanho ...]"
    return text


def pdf_to_text(data: bytes, max_chars: int = MAX_CHARS) -> str:
    """Texto do PDF com pypdf; descarta a lista de referências do fim, quando a acha."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # página com fonte/codificação problemática
            continue
    text = _sem_surrogates("\n".join(pages))
    # corta a partir do último cabeçalho "References"/"Bibliography" na metade final do texto
    matches = [m.start() for m in re.finditer(r"\n\s*(References|REFERENCES|Bibliography)\s*\n", text)]
    if matches and matches[-1] > len(text) * 0.5:
        text = text[:matches[-1]]
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n", 1)[0] + "\n\n[... texto cortado por tamanho ...]"
    return text


def fetch_fulltext(client, arxiv_id: str, version: int) -> tuple[str | None, str]:
    """Texto completo do paper: tenta o HTML do arXiv e, se não houver, o PDF.

    Retorna (texto, origem) com origem "html", "pdf" ou "" (nenhum; quem chama usa o abstract).
    """
    try:
        raw = client._get(HTML_URL.format(arxiv_id=arxiv_id, version=version))
        text = html_to_text(raw.decode("utf-8", errors="replace"))
        if len(text) > 2_000:
            return text, "html"
        log.warning("%s: HTML do arXiv curto demais (%d caracteres); tentando o PDF.", arxiv_id, len(text))
    except Exception as exc:
        log.warning("%s: HTML do arXiv indisponível (%s); tentando o PDF.", arxiv_id, exc)
    try:
        text = pdf_to_text(client._get(PDF_URL.format(arxiv_id=arxiv_id, version=version)))
        if len(text) > 2_000:
            return text, "pdf"
        log.warning("%s: PDF sem texto extraível (%d caracteres).", arxiv_id, len(text))
    except Exception as exc:
        log.warning("%s: PDF indisponível (%s).", arxiv_id, exc)
    return None, ""
