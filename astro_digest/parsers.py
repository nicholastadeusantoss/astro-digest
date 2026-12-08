"""Parsers para o feed RSS diário e para a API Atom do arXiv.

Ambos devolvem listas de `Paper`, então o resto do pipeline não precisa
saber de onde os dados vieram.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from astro_digest.models import Paper, clean_text, split_arxiv_id

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
}

# Ex.: "arXiv:2412.01234v1 Announce Type: new \nAbstract: We study ..."
_RSS_DESC_RE = re.compile(
    r"^\s*arXiv:(?P<id>\S+)\s+Announce Type:\s*(?P<type>\S+)\s*Abstract:\s*(?P<abstract>.*)$",
    re.DOTALL,
)


def _split_authors(raw: str) -> list[str]:
    """dc:creator do RSS vem como 'A. Silva, B. Souza, C. Lima' (às vezes com 'and')."""
    raw = clean_text(raw)
    if not raw:
        return []
    parts = re.split(r",\s*|\s+and\s+", raw)
    return [p.strip() for p in parts if p.strip()]


def parse_rss(xml_text: str | bytes) -> list[Paper]:
    """Lê o feed https://rss.arxiv.org/rss/<categoria> (um anúncio diário)."""
    root = ET.fromstring(xml_text)
    papers: list[Paper] = []
    for item in root.iter("item"):
        title = clean_text(item.findtext("title"))
        link = clean_text(item.findtext("link"))
        guid = clean_text(item.findtext("guid")) or link
        description = item.findtext("description") or ""
        announce = clean_text(item.findtext("arxiv:announce_type", namespaces={"arxiv": "http://arxiv.org/schemas/atom"}))

        match = _RSS_DESC_RE.match(description)
        abstract = clean_text(match.group("abstract") if match else description)
        if not announce and match:
            announce = match.group("type")

        arxiv_id, version = split_arxiv_id(guid)
        categories = [clean_text(c.text) for c in item.findall("category") if c.text]

        pub_raw = item.findtext("pubDate")
        published = ""
        if pub_raw:
            try:
                published = parsedate_to_datetime(pub_raw).isoformat()
            except (TypeError, ValueError):
                published = clean_text(pub_raw)

        papers.append(
            Paper(
                arxiv_id=arxiv_id,
                version=version,
                title=title,
                authors=_split_authors(item.findtext("dc:creator", namespaces=NS) or ""),
                abstract=abstract,
                categories=categories,
                primary_category=categories[0] if categories else "",
                link=f"https://arxiv.org/abs/{arxiv_id}",
                pdf_url=f"https://arxiv.org/pdf/{arxiv_id}v{version}",
                published=published,
                updated=published,
                announce_type=announce,
                source="rss",
            )
        )
    return papers


def parse_atom(xml_text: str | bytes) -> tuple[list[Paper], int]:
    """Lê a resposta da API (export.arxiv.org/api/query). Retorna (papers, total_results)."""
    root = ET.fromstring(xml_text)
    total = int(root.findtext("opensearch:totalResults", default="0", namespaces=NS))
    papers: list[Paper] = []
    for entry in root.findall("atom:entry", NS):
        entry_id = entry.findtext("atom:id", default="", namespaces=NS)
        if "/abs/" not in entry_id:  # a API devolve uma entrada "Error" em consultas inválidas
            raise ValueError(f"Resposta inesperada da API: {clean_text(entry.findtext('atom:summary', namespaces=NS))}")
        arxiv_id, version = split_arxiv_id(entry_id.split("/abs/", 1)[1])

        pdf_url = ""
        for link in entry.findall("atom:link", NS):
            if link.get("title") == "pdf":
                pdf_url = link.get("href", "")

        primary = entry.find("arxiv:primary_category", NS)
        categories = [c.get("term", "") for c in entry.findall("atom:category", NS) if c.get("term")]
        primary_cat = primary.get("term", "") if primary is not None else (categories[0] if categories else "")

        papers.append(
            Paper(
                arxiv_id=arxiv_id,
                version=version,
                title=clean_text(entry.findtext("atom:title", namespaces=NS)),
                authors=[clean_text(a.findtext("atom:name", namespaces=NS)) for a in entry.findall("atom:author", NS)],
                abstract=clean_text(entry.findtext("atom:summary", namespaces=NS)),
                categories=categories,
                primary_category=primary_cat,
                link=f"https://arxiv.org/abs/{arxiv_id}",
                pdf_url=pdf_url or f"https://arxiv.org/pdf/{arxiv_id}v{version}",
                published=entry.findtext("atom:published", default="", namespaces=NS),
                updated=entry.findtext("atom:updated", default="", namespaces=NS),
                announce_type="",
                source="api",
            )
        )
    return papers, total
