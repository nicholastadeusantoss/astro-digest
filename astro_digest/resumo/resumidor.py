"""Ponto de entrada da fase 2: título + abstract -> ResumoPaper validado."""

from __future__ import annotations

from dataclasses import dataclass, field

from .custo import Uso, custo_usd
from .prompt import PROMPT_VERSION, SYSTEM_PROMPT, build_user_message
from .providers import LLMProvider
from .schema import ResumoPaper, json_schema
from .validacao import RelatorioFidelidade, ResumoInvalido, checar_fidelidade, validar_json


@dataclass
class ResultadoResumo:
    resumo: ResumoPaper
    fidelidade: RelatorioFidelidade
    modelo: str
    prompt_version: str
    uso: Uso
    custo_usd: float
    tentativas: int
    erros: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "resumo": self.resumo.model_dump(),
            "fidelidade": {
                "ok": self.fidelidade.ok,
                "avisos": self.fidelidade.avisos,
            },
            "meta": {
                "modelo": self.modelo,
                "prompt_version": self.prompt_version,
                "input_tokens": self.uso.input_tokens,
                "output_tokens": self.uso.output_tokens,
                "custo_usd": round(self.custo_usd, 6),
                "tentativas": self.tentativas,
            },
        }


def resumir_paper(
    titulo: str,
    abstract: str,
    provider: LLMProvider,
    categorias: list[str] | None = None,
    max_tentativas: int = 2,
) -> ResultadoResumo:
    """Gera e valida o resumo. Tenta de novo se o JSON vier inválido.

    Lança ResumoInvalido se todas as tentativas falharem.
    """
    if not abstract.strip():
        raise ValueError("Abstract vazio: não há base para resumir.")

    schema = json_schema()
    user = build_user_message(titulo, abstract, categorias)
    uso_total = Uso(0, 0)
    custo_total = 0.0
    erros: list[str] = []

    for tentativa in range(1, max_tentativas + 1):
        resp = provider.gerar_json(SYSTEM_PROMPT, user, schema)
        uso_total.input_tokens += resp.uso.input_tokens
        uso_total.output_tokens += resp.uso.output_tokens
        try:
            custo_total += custo_usd(provider.modelo, resp.uso)
        except KeyError:
            pass  # modelo sem preço cadastrado: custo fica subestimado
        try:
            resumo = validar_json(resp.texto_json)
        except ResumoInvalido as e:
            erros.append(str(e))
            continue
        return ResultadoResumo(
            resumo=resumo,
            fidelidade=checar_fidelidade(resumo, titulo, abstract),
            modelo=resp.modelo,
            prompt_version=PROMPT_VERSION,
            uso=uso_total,
            custo_usd=custo_total,
            tentativas=tentativa,
            erros=erros,
        )
    raise ResumoInvalido(f"Falhou após {max_tentativas} tentativas:\n" + "\n---\n".join(erros))
