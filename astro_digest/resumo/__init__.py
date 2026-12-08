"""Fase 2 do Daily Digest Astrofísica: resumo de papers em PT-BR com saída JSON."""

from .providers import ClaudeCodeProvider, ClaudeProvider, FakeProvider, LLMProvider
from .resumidor import ResultadoResumo, resumir_paper
from .schema import ResumoPaper, json_schema
from .validacao import ResumoInvalido

__all__ = [
    "ClaudeCodeProvider",
    "ClaudeProvider",
    "FakeProvider",
    "LLMProvider",
    "ResultadoResumo",
    "ResumoInvalido",
    "ResumoPaper",
    "json_schema",
    "resumir_paper",
]
