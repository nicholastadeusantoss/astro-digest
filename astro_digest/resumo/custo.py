"""Estimativa de custo por paper.

Preços em US$ por milhão de tokens, tabela da Anthropic de nov/2026.
Confira em https://platform.claude.com/docs/en/about-claude/pricing antes de
confiar nos valores: preços mudam.
"""

from __future__ import annotations

from dataclasses import dataclass

# modelo: (entrada, saída) em US$ / 1M tokens
PRECOS_USD_POR_MTOK: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),  # prompts até 100K tokens
}

DESCONTO_BATCH = 0.5  # Message Batches API cobra 50%


@dataclass
class Uso:
    input_tokens: int
    output_tokens: int  # inclui tokens de raciocínio (thinking), que são cobrados como saída
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


def custo_usd(modelo: str, uso: Uso, batch: bool = False) -> float:
    if modelo not in PRECOS_USD_POR_MTOK:
        raise KeyError(f"Sem preço cadastrado para {modelo!r}. Adicione em PRECOS_USD_POR_MTOK.")
    p_in, p_out = PRECOS_USD_POR_MTOK[modelo]
    custo = (
        uso.input_tokens * p_in
        + uso.cache_creation_input_tokens * p_in * 1.25  # escrita no cache (TTL 5 min)
        + uso.cache_read_input_tokens * p_in * 0.10  # leitura do cache
        + uso.output_tokens * p_out
    ) / 1_000_000
    return custo * (DESCONTO_BATCH if batch else 1.0)


def estimar_tokens_entrada(texto: str) -> int:
    """Estimativa offline grosseira (~3,5 caracteres por token em texto misto PT/EN).

    Para um número exato use ClaudeProvider.contar_tokens (endpoint count_tokens, gratuito).
    """
    return max(1, round(len(texto) / 3.5))


def tabela_projecao(input_tokens: int, output_tokens: int, papers_por_dia: int = 30) -> str:
    """Projeção de custo por paper, por dia e por mês (30 dias) para cada modelo."""
    linhas = [
        f"Premissas: {input_tokens} tokens de entrada e {output_tokens} de saída por paper, "
        f"{papers_por_dia} papers/dia.",
        f"{'modelo':<20}{'US$/paper':>12}{'US$/dia':>10}{'US$/mês':>10}{'mês (batch)':>13}",
    ]
    uso = Uso(input_tokens, output_tokens)
    for modelo in PRECOS_USD_POR_MTOK:
        c = custo_usd(modelo, uso)
        linhas.append(
            f"{modelo:<20}{c:>12.4f}{c * papers_por_dia:>10.2f}{c * papers_por_dia * 30:>10.2f}"
            f"{c * papers_por_dia * 30 * DESCONTO_BATCH:>13.2f}"
        )
    return "\n".join(linhas)
