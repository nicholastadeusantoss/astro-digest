"""Gera e valida a análise de investigador de um paper."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from pydantic import ValidationError

from astro_digest.resumo.custo import Uso, custo_usd
from astro_digest.resumo.validacao import ResumoInvalido

from .prompt import PROMPT_VERSION, SYSTEM_PROMPT, build_user_message
from .schema import AnalisePaper, json_schema
from .validacao import RelatorioEvidencias, checar_evidencias


# Limites "macios": listas longas demais são cortadas (o modelo costuma exagerar em termos),
# em vez de jogar fora uma análise boa. Strings têm folga no schema.
_MAX_LISTAS = {"resultados": 5, "limitacoes_dos_autores": 5, "observacoes_criticas": 4, "termos_tecnicos": 6,
               "visao_de_rua": 4}


def sanear(dados: dict) -> dict:
    if isinstance(dados, dict):
        for campo, n in _MAX_LISTAS.items():
            if isinstance(dados.get(campo), list):
                dados[campo] = dados[campo][:n]
        rep = dados.get("reprodutibilidade")
        if isinstance(rep, dict) and isinstance(rep.get("links"), list):
            rep["links"] = rep["links"][:5]
    return dados


@dataclass
class ResultadoAnalise:
    analise: AnalisePaper
    evidencias: RelatorioEvidencias
    fonte: str  # "fulltext" | "abstract"
    modelo: str
    uso: Uso
    custo_usd: float
    tentativas: int
    erros: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "analise": self.analise.model_dump(),
            "evidencias": {"ok": self.evidencias.ok, "total": self.evidencias.total,
                           "encontrados": self.evidencias.encontrados, "avisos": self.evidencias.avisos},
            "meta": {"fonte": self.fonte, "modelo": self.modelo, "prompt_version": PROMPT_VERSION,
                     "input_tokens": self.uso.input_tokens, "output_tokens": self.uso.output_tokens,
                     "custo_usd": round(self.custo_usd, 6), "tentativas": self.tentativas},
        }


def analisar_paper(titulo: str, abstract: str, provider, fulltext: str | None = None,
                   categorias: list[str] | None = None, max_tentativas: int = 2) -> ResultadoAnalise:
    if not (fulltext or abstract).strip():
        raise ValueError("Sem texto para analisar.")
    fonte = "fulltext" if fulltext else "abstract"
    texto = fulltext or f"Abstract\n{abstract}"
    user = build_user_message(titulo, texto, fonte, categorias)
    schema = json_schema()
    uso, custo, erros = Uso(0, 0), 0.0, []
    for tentativa in range(1, max_tentativas + 1):
        resp = provider.gerar_json(SYSTEM_PROMPT, user, schema)
        uso.input_tokens += resp.uso.input_tokens
        uso.output_tokens += resp.uso.output_tokens
        try:
            custo += custo_usd(provider.modelo, resp.uso)
        except KeyError:
            pass
        try:
            analise = AnalisePaper.model_validate(sanear(json.loads(resp.texto_json)))
        except (json.JSONDecodeError, ValidationError) as e:
            erros.append(str(e))
            continue
        return ResultadoAnalise(analise, checar_evidencias(analise, titulo, texto), fonte, resp.modelo,
                                uso, custo, tentativa, erros)
    raise ResumoInvalido(f"Análise falhou após {max_tentativas} tentativas:\n" + "\n---\n".join(erros))
