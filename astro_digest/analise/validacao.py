"""Checagens da análise contra o texto-fonte (avisos, não erros)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from astro_digest.resumo.validacao import _numeros

from .schema import AnalisePaper


@dataclass
class RelatorioEvidencias:
    total: int = 0
    encontrados: int = 0
    avisos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.avisos


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("$", "").replace("\\", "")
    s = re.sub(r"[‘’“”\"'`]", "", s)
    s = re.sub(r"[^\w%.,:;()+\-=<>/ ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def trecho_no_texto(trecho: str, fonte_norm: str) -> bool:
    """Trecho literal? Aceita reticências do modelo (cada pedaço precisa existir) e pequenas
    diferenças de espaço/aspas/LaTeX."""
    partes = [p for p in re.split(r"\.\.\.|…", trecho) if len(_norm(p)) >= 12]
    if not partes:
        return _norm(trecho) in fonte_norm
    return all(_norm(p) in fonte_norm for p in partes)


def checar_evidencias(analise: AnalisePaper, titulo: str, texto: str) -> RelatorioEvidencias:
    rel = RelatorioEvidencias()
    fonte_norm = _norm(f"{titulo} {texto}")
    evidencias = [(r.afirmacao, r.evidencia) for r in analise.resultados]
    evidencias += [(o.ponto, o.evidencia) for o in analise.observacoes_criticas]
    for afirmacao, ev in evidencias:
        rel.total += 1
        if trecho_no_texto(ev.trecho, fonte_norm):
            rel.encontrados += 1
        else:
            rel.avisos.append(f"Trecho citado não encontrado no texto ({ev.local}): \"{ev.trecho[:80]}\"")

    fonte_nums = _numeros(f"{titulo} {texto}")
    gerado = " ".join([analise.tldr, analise.problema, *[r.afirmacao for r in analise.resultados]])
    sem_lastro = sorted(_numeros(gerado) - fonte_nums)
    if sem_lastro:
        rel.avisos.append("Números que não aparecem no texto: " + ", ".join(sem_lastro))

    fonte_low = texto.lower()
    for link in analise.reprodutibilidade.links:
        alvo = re.sub(r"^https?://(www\.)?", "", link.strip().rstrip("/.")).lower()
        if alvo and alvo not in fonte_low:
            rel.avisos.append(f"Link que não aparece no texto: {link}")
    return rel
