"""Configuração lida do ambiente (.env) com valores padrão seguros."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

VALID_ANNOUNCE_TYPES = {"new", "cross", "replace", "replace-cross"}


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Settings:
    categories: list[str]
    announce_types: list[str]
    db_path: Path
    request_delay: float
    user_agent: str

    @classmethod
    def from_env(cls, env_file: str | None = ".env") -> "Settings":
        if env_file:
            load_dotenv(env_file)
        announce = _csv(os.getenv("ARXIV_ANNOUNCE_TYPES", "new,cross"))
        invalid = set(announce) - VALID_ANNOUNCE_TYPES
        if invalid:
            raise ValueError(f"ARXIV_ANNOUNCE_TYPES inválido: {sorted(invalid)}")
        delay = float(os.getenv("ARXIV_REQUEST_DELAY", "3"))
        return cls(
            categories=_csv(os.getenv("ARXIV_CATEGORIES", "astro-ph.CO")),
            announce_types=announce,
            db_path=Path(os.getenv("DB_PATH", "data/astro_digest.db")),
            request_delay=max(delay, 3.0),  # nunca abaixo do pedido pelo arXiv
            user_agent=os.getenv("USER_AGENT", "astro-digest/0.1"),
        )
