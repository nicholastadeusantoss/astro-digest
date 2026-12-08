"""Provedores de LLM trocáveis.

Qualquer classe com o método `gerar_json` serve. Hoje há:
- ClaudeProvider: API da Anthropic (padrão).
- FakeProvider: resposta fixa, para testes e para rodar sem chave/custo.

Para trocar de provedor, implemente `LLMProvider` e passe a instância para
`resumir_paper(..., provider=SeuProvider())`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol

from .custo import Uso


@dataclass
class RespostaLLM:
    texto_json: str
    uso: Uso
    modelo: str


class LLMProvider(Protocol):
    modelo: str

    def gerar_json(self, system: str, user: str, schema: dict[str, Any]) -> RespostaLLM: ...


class ErroProvider(Exception):
    """O provedor não devolveu uma resposta utilizável (recusa, truncamento...)."""


class ClaudeProvider:
    """Claude via SDK oficial `anthropic`, com structured outputs (JSON Schema).

    Configuração por variável de ambiente (ou argumentos):
      CLAUDE_MODEL      modelo (padrão claude-opus-5-5)
      CLAUDE_EFFORT     low | medium | high (padrão low: resumo curto não pede raciocínio longo)
      CLAUDE_FALLBACKS  1 liga o fallback automático em caso de recusa (padrão 1)
    Credenciais: `ant auth login` ou ANTHROPIC_API_KEY.
    """

    BETA_FALLBACK = "server-side-fallback-2026-07-01"

    def __init__(
        self,
        modelo: str | None = None,
        effort: str | None = None,
        max_tokens: int = 4000,
        fallbacks: bool | None = None,
    ) -> None:
        import anthropic  # import tardio: FakeProvider funciona sem o SDK

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.modelo = modelo or os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
        self.effort = effort or os.getenv("CLAUDE_EFFORT", "low")
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks if fallbacks is not None else os.getenv("CLAUDE_FALLBACKS", "1") == "1"

    def _kwargs(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        return dict(
            model=self.modelo,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        )

    def gerar_json(self, system: str, user: str, schema: dict[str, Any]) -> RespostaLLM:
        kwargs = self._kwargs(system, user, schema)
        if self.fallbacks:
            resp = self.client.beta.messages.create(
                **kwargs, betas=[self.BETA_FALLBACK], fallbacks="default"
            )
        else:
            resp = self.client.messages.create(**kwargs)

        if resp.stop_reason == "refusal":
            cat = getattr(resp.stop_details, "category", None) if resp.stop_details else None
            raise ErroProvider(f"Modelo recusou o pedido (categoria: {cat}).")
        if resp.stop_reason == "max_tokens":
            raise ErroProvider("Resposta truncada (max_tokens). Aumente max_tokens.")

        texto = next((b.text for b in resp.content if b.type == "text"), None)
        if texto is None:
            raise ErroProvider(f"Resposta sem bloco de texto (stop_reason={resp.stop_reason}).")

        u = resp.usage
        uso = Uso(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_input_tokens=u.cache_read_input_tokens or 0,
            cache_creation_input_tokens=u.cache_creation_input_tokens or 0,
        )
        return RespostaLLM(texto_json=texto, uso=uso, modelo=resp.model)

    def contar_tokens(self, system: str, user: str, schema: dict[str, Any]) -> int:
        """Tokens de entrada exatos, sem gerar resposta (endpoint gratuito)."""
        kw = self._kwargs(system, user, schema)
        kw.pop("max_tokens")
        return self.client.messages.count_tokens(**kw).input_tokens


class FakeProvider:
    """Devolve um JSON fixo. Útil em testes e para checar o pipeline sem gastar."""

    def __init__(self, texto_json: str | None = None, modelo: str = "claude-opus-5-5") -> None:
        self.modelo = modelo
        self.texto_json = texto_json or (
            '{"titulo_pt": "Título de exemplo", "o_que_fez": "Exemplo offline.", '
            '"como_fez": "O abstract não detalha o método.", '
            '"por_que_importa": "O abstract não explicita a relevância.", '
            '"termos_tecnicos": [], "tipo_de_estudo": "outro", '
            '"incerteza": {"nivel": "alta", "motivos": "Resposta fixa do FakeProvider."}}'
        )
        self.ultimo_prompt: tuple[str, str] | None = None

    def gerar_json(self, system: str, user: str, schema: dict[str, Any]) -> RespostaLLM:
        self.ultimo_prompt = (system, user)
        return RespostaLLM(self.texto_json, Uso(input_tokens=1500, output_tokens=500), self.modelo)
