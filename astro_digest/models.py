"""Modelo de dados de um paper."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Aceita IDs novos (2412.01234v2) e antigos (astro-ph/0601001v1)
_ID_RE = re.compile(r"(?P<id>(?:[a-z\-]+(?:\.[A-Z]{2})?/\d{7})|(?:\d{4}\.\d{4,5}))(?:v(?P<v>\d+))?")


def split_arxiv_id(raw: str) -> tuple[str, int]:
    """Extrai (id_sem_versao, versao) de um ID, URL ou guid do arXiv.

    >>> split_arxiv_id("oai:arXiv.org:2412.01234v2")
    ('2412.01234', 2)
    """
    match = _ID_RE.search(raw)
    if not match:
        raise ValueError(f"ID do arXiv não reconhecido: {raw!r}")
    return match.group("id"), int(match.group("v") or 1)


def clean_text(text: str | None) -> str:
    """Colapsa quebras de linha e espaços repetidos."""
    return re.sub(r"\s+", " ", text or "").strip()


@dataclass
class Paper:
    arxiv_id: str
    version: int
    title: str
    authors: list[str]
    abstract: str
    categories: list[str]
    primary_category: str
    link: str
    pdf_url: str = ""
    published: str = ""          # ISO 8601 (API) ou data do anúncio (RSS)
    updated: str = ""
    announce_type: str = ""      # new, cross, replace, replace-cross (só no RSS)
    source: str = ""             # "rss" ou "api"
    extra: dict = field(default_factory=dict)
