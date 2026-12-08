"""Persistência em SQLite com deduplicação por ID do arXiv."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from astro_digest.models import Paper

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    arxiv_id         TEXT PRIMARY KEY,      -- sem versão, ex.: 2412.01234
    version          INTEGER NOT NULL,
    title            TEXT NOT NULL,
    authors          TEXT NOT NULL,         -- JSON (lista)
    abstract         TEXT NOT NULL,
    categories       TEXT NOT NULL,         -- JSON (lista)
    primary_category TEXT,
    link             TEXT NOT NULL,
    pdf_url          TEXT,
    published        TEXT,
    updated          TEXT,
    announce_type    TEXT,
    source           TEXT,
    first_seen_at    TEXT NOT NULL,
    last_seen_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_papers_first_seen ON papers(first_seen_at);
CREATE INDEX IF NOT EXISTS idx_papers_primary_cat ON papers(primary_category);

CREATE TABLE IF NOT EXISTS collection_runs (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at    TEXT NOT NULL,
    category  TEXT NOT NULL,
    source    TEXT NOT NULL,
    fetched   INTEGER NOT NULL,
    inserted  INTEGER NOT NULL,
    updated   INTEGER NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PaperStore:
    def __init__(self, db_path: str | Path):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "PaperStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def save(self, papers: list[Paper]) -> tuple[int, int]:
        """Insere papers novos; atualiza só se chegar versão mais nova. Retorna (inseridos, atualizados)."""
        inserted = updated = 0
        now = _now()
        with self.conn:
            for p in papers:
                row = self.conn.execute("SELECT version FROM papers WHERE arxiv_id = ?", (p.arxiv_id,)).fetchone()
                if row is None:
                    self.conn.execute(
                        """INSERT INTO papers (arxiv_id, version, title, authors, abstract, categories,
                               primary_category, link, pdf_url, published, updated, announce_type, source,
                               first_seen_at, last_seen_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (p.arxiv_id, p.version, p.title, json.dumps(p.authors, ensure_ascii=False), p.abstract,
                         json.dumps(p.categories), p.primary_category, p.link, p.pdf_url, p.published, p.updated,
                         p.announce_type, p.source, now, now),
                    )
                    inserted += 1
                elif p.version > row["version"]:
                    self.conn.execute(
                        """UPDATE papers SET version=?, title=?, authors=?, abstract=?, categories=?, pdf_url=?,
                               updated=?, last_seen_at=? WHERE arxiv_id=?""",
                        (p.version, p.title, json.dumps(p.authors, ensure_ascii=False), p.abstract,
                         json.dumps(p.categories), p.pdf_url, p.updated, now, p.arxiv_id),
                    )
                    updated += 1
                else:
                    self.conn.execute("UPDATE papers SET last_seen_at=? WHERE arxiv_id=?", (now, p.arxiv_id))
        return inserted, updated

    def log_run(self, category: str, source: str, fetched: int, inserted: int, updated: int) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO collection_runs (run_at, category, source, fetched, inserted, updated) VALUES (?,?,?,?,?,?)",
                (_now(), category, source, fetched, inserted, updated),
            )

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]

    def latest(self, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM papers ORDER BY first_seen_at DESC, arxiv_id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["authors"] = json.loads(d["authors"])
            d["categories"] = json.loads(d["categories"])
            out.append(d)
        return out
