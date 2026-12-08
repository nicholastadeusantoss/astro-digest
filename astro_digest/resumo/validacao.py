"""Validação da resposta do LLM.

Duas camadas:
1. Estrutural (erro): o JSON precisa seguir o schema ResumoPaper (Pydantic).
2. Fidelidade (aviso): heurísticas baratas para pegar alucinação, como números
   no resumo que não aparecem no abstract. Não substituem leitura humana.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from .schema import ResumoPaper


class ResumoInvalido(Exception):
    """A resposta do LLM não é um JSON válido no formato esperado."""


@dataclass
class RelatorioFidelidade:
    numeros_sem_lastro: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.numeros_sem_lastro and not self.avisos


def validar_json(texto: str) -> ResumoPaper:
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as e:
        raise ResumoInvalido(f"JSON malformado: {e}") from e
    try:
        return ResumoPaper.model_validate(dados)
    except ValidationError as e:
        raise ResumoInvalido(f"JSON fora do schema:\n{e}") from e


# números como 0.61, 1,5, 3×10^5, 10^{-3}, 68%, 2.5σ; pega o núcleo numérico
_NUM = re.compile(r"\d+(?:[.,]\d+)?")

# números que você aceita ver no resumo mesmo sem estarem no abstract.
# Começa vazio (mais rígido); adicione se aparecerem falsos positivos.
_IGNORAR: set[str] = set()


def _normalizar(n: str) -> str:
    return n.replace(",", ".").rstrip("0").rstrip(".") if ("," in n or "." in n) else n


def _numeros(texto: str) -> set[str]:
    return {_normalizar(m) for m in _NUM.findall(texto)}


def checar_fidelidade(resumo: ResumoPaper, titulo: str, abstract: str) -> RelatorioFidelidade:
    rel = RelatorioFidelidade()
    fonte = _numeros(f"{titulo} {abstract}")
    gerado = " ".join([resumo.o_que_fez, resumo.como_fez, resumo.por_que_importa, resumo.titulo_pt])
    for n in sorted(_numeros(gerado) - fonte - _IGNORAR):
        rel.numeros_sem_lastro.append(n)
    if rel.numeros_sem_lastro:
        rel.avisos.append(
            "Números no resumo que não aparecem no abstract: "
            + ", ".join(rel.numeros_sem_lastro)
            + ". Revise antes de publicar."
        )

    texto_fonte = f"{titulo} {abstract}".lower()
    for t in resumo.termos_tecnicos:
        # o termo deveria vir do abstract; siglas e variações passam se a 1a palavra aparece
        primeira = t.termo.lower().split()[0].strip("()")
        if primeira not in texto_fonte:
            rel.avisos.append(f"Termo '{t.termo}' não parece estar no título/abstract.")
    return rel
