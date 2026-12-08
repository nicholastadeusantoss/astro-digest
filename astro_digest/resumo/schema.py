"""Formato fixo do resumo (Pydantic) e o JSON Schema enviado ao LLM.

O mesmo modelo serve para duas coisas:
1. gerar o JSON Schema que restringe a saída do LLM (structured outputs);
2. validar a resposta depois (limites de tamanho, campos vazios etc.).
"""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

NivelIncerteza = Literal["baixa", "media", "alta"]
TipoEstudo = Literal[
    "observacional",
    "teorico",
    "simulacao",
    "instrumentacao_metodos",
    "revisao",
    "outro",
]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class TermoTecnico(_Base):
    termo: str = Field(min_length=1, max_length=80, description="Termo como aparece no abstract.")
    explicacao: str = Field(
        min_length=1, max_length=300, description="Explicação curta, em português, para leigo informado."
    )


class Incerteza(_Base):
    nivel: NivelIncerteza = Field(
        description="baixa: abstract claro e completo; media: faltam detalhes; alta: abstract vago ou ambíguo."
    )
    motivos: str = Field(
        min_length=1,
        max_length=400,
        description="O que o abstract não deixa claro (método, números, amostra, significância...).",
    )


class ResumoPaper(_Base):
    titulo_pt: str = Field(min_length=1, max_length=250, description="Título traduzido para o português.")
    o_que_fez: str = Field(min_length=1, max_length=600, description="O que o trabalho fez/encontrou. 1 a 3 frases.")
    como_fez: str = Field(min_length=1, max_length=600, description="Dados, métodos, instrumentos. 1 a 3 frases.")
    por_que_importa: str = Field(
        min_length=1, max_length=600, description="Por que importa, segundo os próprios autores. 1 a 2 frases."
    )
    termos_tecnicos: list[TermoTecnico] = Field(
        max_length=6, description="De 0 a 6 termos técnicos do abstract que um leigo informado não conheceria."
    )
    tipo_de_estudo: TipoEstudo
    incerteza: Incerteza


# ---------------------------------------------------------------------------
# JSON Schema para structured outputs
# ---------------------------------------------------------------------------

# Palavras-chave que o structured outputs pode não aceitar; os limites ficam
# na validação Pydantic, feita depois da resposta.
_CHAVES_REMOVIDAS = {"title", "minLength", "maxLength", "minItems", "maxItems", "default"}


def _inline(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            nome = node["$ref"].split("/")[-1]
            return _inline(copy.deepcopy(defs[nome]), defs)
        out = {k: _inline(v, defs) for k, v in node.items() if k not in _CHAVES_REMOVIDAS and k != "$defs"}
        if out.get("type") == "object":
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}).keys())
        return out
    if isinstance(node, list):
        return [_inline(x, defs) for x in node]
    return node


def json_schema() -> dict[str, Any]:
    """Schema autocontido (sem $ref), com todos os campos obrigatórios."""
    bruto = ResumoPaper.model_json_schema()
    return _inline(bruto, bruto.get("$defs", {}))
