"""Provedores de LLM trocáveis.

Qualquer classe com o método `gerar_json` serve. Hoje há:
- ClaudeProvider: API da Anthropic (padrão).
- ClaudeCodeProvider: Claude Code (`claude -p`) com a sua assinatura, sem chave de API.
- FakeProvider: resposta fixa, para testes e para rodar sem chave/custo.

Para trocar de provedor, implemente `LLMProvider` e passe a instância para
`resumir_paper(..., provider=SeuProvider())`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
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


class ClaudeCodeProvider:
    """Claude via Claude Code em modo não interativo (`claude -p`), usando a sua assinatura.

    Não precisa de chave de API: usa o login do Claude Code na máquina (rode `claude` uma vez e
    faça login). Conta nos limites de uso da assinatura e é mais lento que a API, porque cada
    chamada inicia um processo. A saída estruturada vem de `--json-schema` (campo
    `structured_output`), e as ferramentas ficam desligadas (`--tools ""`).

    Configuração:
      CLAUDE_CODE_MODEL  alias ou ID do modelo (ex.: haiku, sonnet, opus); vazio = padrão do Claude Code
      CLAUDE_CODE_BIN    caminho do executável (padrão: `claude` no PATH)
    """

    def __init__(self, modelo: str | None = None, binario: str | None = None, timeout: float = 300.0,
                 runner=subprocess.run) -> None:
        self.binario = binario or os.getenv("CLAUDE_CODE_BIN", "claude")
        self.modelo_cli = modelo if modelo is not None else os.getenv("CLAUDE_CODE_MODEL", "")
        # Nome fora da tabela de preços de propósito: na assinatura não há custo por token.
        self.modelo = f"claude-code/{self.modelo_cli or 'padrao'}"
        self.timeout = timeout
        self._run = runner
        if runner is subprocess.run and shutil.which(self.binario) is None:
            raise ErroProvider(
                f"Executável {self.binario!r} não encontrado. Instale o Claude Code e faça login, "
                "ou use LLM_PROVIDER=api."
            )

    def _cmd(self, system: str, schema: dict[str, Any]) -> list[str]:
        cmd = [
            self.binario, "-p",
            "--output-format", "json",
            "--json-schema", json.dumps(schema, ensure_ascii=False),
            "--system-prompt", system,
            "--tools", "",
            "--no-session-persistence",
        ]
        if self.modelo_cli:
            cmd += ["--model", self.modelo_cli]
        return cmd

    def gerar_json(self, system: str, user: str, schema: dict[str, Any]) -> RespostaLLM:
        # Pasta vazia como cwd: o Claude Code não carrega CLAUDE.md nem configurações do projeto.
        with tempfile.TemporaryDirectory(prefix="astro-digest-") as cwd:
            try:
                proc = self._run(self._cmd(system, schema), input=user, capture_output=True, text=True,
                                 timeout=self.timeout, cwd=cwd)
            except subprocess.TimeoutExpired as e:
                raise ErroProvider(f"Claude Code não respondeu em {self.timeout:.0f}s.") from e

        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            detalhe = (proc.stderr or proc.stdout or "").strip()[:300]
            raise ErroProvider(f"Saída inesperada do Claude Code (código {proc.returncode}): {detalhe}") from e

        if data.get("is_error") or proc.returncode != 0:
            raise ErroProvider(f"Claude Code falhou: {str(data.get('result', ''))[:300]}")
        if "structured_output" not in data:
            raise ErroProvider("Claude Code terminou sem saída estruturada (possível recusa).")

        u = data.get("usage") or {}
        uso = Uso(
            input_tokens=u.get("input_tokens", 0),
            output_tokens=u.get("output_tokens", 0),
            cache_read_input_tokens=u.get("cache_read_input_tokens", 0),
            cache_creation_input_tokens=u.get("cache_creation_input_tokens", 0),
        )
        return RespostaLLM(texto_json=json.dumps(data["structured_output"], ensure_ascii=False), uso=uso,
                           modelo=self.modelo)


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
