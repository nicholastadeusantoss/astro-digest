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


_REF_SECAO = re.compile(r"\b(?:se[çc](?:ão|ao|ões|oes)?|section|sec)\.?\s*([A-Z]|\d+(?:\.\d+)*)\b", re.I)
_REF_APENDICE = re.compile(r"\b(?:ap[êe]ndice|appendix)\s+([A-Z]|\d+)\b", re.I)
_REF_TABELA = re.compile(r"\b(?:tabela|table|tab)\.?\s*(\d+)\b", re.I)
_REF_FIGURA = re.compile(r"\b(?:figura|figure|fig)\.?\s*(\d+)\b", re.I)


def local_no_texto(local: str, texto: str) -> bool | None:
    """O local citado no roteiro existe no texto? None quando não há numeração para conferir
    ("Introdução") ou o texto não tem seções (só abstract)."""
    tem_secoes = "\n## " in texto
    refs = []
    for rx in (_REF_SECAO, _REF_APENDICE):
        for n in rx.findall(local):
            if tem_secoes:
                # cabeçalho "## 3.2 Título" ou "## Appendix A Título" / "## A Título"
                refs.append(re.search(rf"\n## (?:appendix\s+)?{re.escape(n)}(?:\.|\s|$)", texto, re.I) is not None)
    for rx, nome in ((_REF_TABELA, "Table"), (_REF_FIGURA, "Figure")):
        for n in rx.findall(local):
            refs.append(re.search(rf"\b(?:{nome}|{nome[:3]}\.)\s*{n}\b", texto, re.I) is not None)
    return all(refs) if refs else None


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
    gerado = " ".join([analise.tldr, analise.problema, *[r.afirmacao for r in analise.resultados],
                       analise.mergulho.pergunta, analise.mergulho.metodo, analise.mergulho.conclusao,
                       analise.patinho_de_borracha])
    sem_lastro = sorted(_numeros(gerado) - fonte_nums)
    if sem_lastro:
        rel.avisos.append("Números que não aparecem no texto: " + ", ".join(sem_lastro))

    for parada in analise.visao_de_rua:
        if local_no_texto(parada.local, texto) is False:
            rel.avisos.append(f"Local do roteiro não encontrado no texto: {parada.local}")

    fonte_low = texto.lower()
    for link in analise.reprodutibilidade.links:
        alvo = re.sub(r"^https?://(www\.)?", "", link.strip().rstrip("/.")).lower()
        if alvo and alvo not in fonte_low:
            rel.avisos.append(f"Link que não aparece no texto: {link}")
    return rel
