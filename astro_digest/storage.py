"""Persistência em SQLite com deduplicação por ID do arXiv."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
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

CREATE TABLE IF NOT EXISTS summaries (
    arxiv_id       TEXT PRIMARY KEY REFERENCES papers(arxiv_id),
    paper_version  INTEGER NOT NULL,       -- versão do paper que foi resumida
    model          TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    summary_json   TEXT NOT NULL,          -- ResumoPaper (JSON)
    fidelity_ok    INTEGER NOT NULL,       -- 1 se passou na checagem de números/termos
    warnings       TEXT NOT NULL,          -- JSON (lista de avisos de fidelidade)
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    cost_usd       REAL NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS selections (
    arxiv_id    TEXT PRIMARY KEY REFERENCES papers(arxiv_id),
    selected_on TEXT NOT NULL,             -- data (UTC) da seleção, AAAA-MM-DD
    rank        INTEGER NOT NULL,          -- 1 = mais recomendado
    score_ds    REAL NOT NULL,             -- nota de ciência de dados (0-10)
    score_geral REAL NOT NULL,             -- relevância geral (0-10; 0 se escolhido sem LLM)
    reason      TEXT NOT NULL,
    method      TEXT NOT NULL              -- llm | keywords
);
CREATE INDEX IF NOT EXISTS idx_selections_day ON selections(selected_on);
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

    def pending_summaries(self, limit: int = 10, ids: list[str] | None = None) -> list[dict]:
        """Papers sem resumo, ou cujo resumo é de uma versão anterior do paper. Mais recentes primeiro."""
        sql = """SELECT p.* FROM papers p LEFT JOIN summaries s ON s.arxiv_id = p.arxiv_id
                 WHERE (s.arxiv_id IS NULL OR s.paper_version < p.version)"""
        params: list = []
        if ids:
            sql += f" AND p.arxiv_id IN ({','.join('?' * len(ids))})"
            params += ids
        sql += " ORDER BY p.first_seen_at DESC, p.arxiv_id DESC LIMIT ?"
        params.append(limit)
        return [self._paper_row(r) for r in self.conn.execute(sql, params).fetchall()]

    def save_summary(self, arxiv_id: str, paper_version: int, result: dict) -> None:
        """Grava (ou substitui) o resumo. `result` é ResultadoResumo.to_dict()."""
        meta, fid = result["meta"], result["fidelidade"]
        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO summaries (arxiv_id, paper_version, model, prompt_version, summary_json,
                       fidelity_ok, warnings, input_tokens, output_tokens, cost_usd, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (arxiv_id, paper_version, meta["modelo"], meta["prompt_version"],
                 json.dumps(result["resumo"], ensure_ascii=False), int(fid["ok"]),
                 json.dumps(fid["avisos"], ensure_ascii=False), meta["input_tokens"], meta["output_tokens"],
                 meta["custo_usd"], _now()),
            )

    def get_summary(self, arxiv_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM summaries WHERE arxiv_id = ?", (arxiv_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["summary"] = json.loads(d.pop("summary_json"))
        d["warnings"] = json.loads(d["warnings"])
        return d

    def candidates(self, hours: int = 30) -> list[dict]:
        """Papers vistos nas últimas `hours` horas que ainda não foram selecionados em nenhum dia."""
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
        rows = self.conn.execute(
            """SELECT p.* FROM papers p LEFT JOIN selections s ON s.arxiv_id = p.arxiv_id
               WHERE p.first_seen_at >= ? AND s.arxiv_id IS NULL""", (since,)
        ).fetchall()
        return [self._paper_row(r) for r in rows]

    def save_selection(self, day: str, picks: list) -> None:
        with self.conn:
            for rank, p in enumerate(picks, start=1):
                self.conn.execute(
                    """INSERT OR REPLACE INTO selections (arxiv_id, selected_on, rank, score_ds, score_geral, reason, method)
                       VALUES (?,?,?,?,?,?,?)""",
                    (p.arxiv_id, day, rank, p.score_ds, p.score_geral, p.motivo, p.method),
                )

    def selection(self, day: str) -> list[dict]:
        """Papers selecionados no dia, em ordem, com seleção e resumo."""
        rows = self.conn.execute(
            "SELECT p.*, s.rank, s.score_ds, s.score_geral, s.reason, s.method FROM selections s "
            "JOIN papers p ON p.arxiv_id = s.arxiv_id WHERE s.selected_on = ? ORDER BY s.rank", (day,)
        ).fetchall()
        out = []
        for r in rows:
            d = self._paper_row(r)
            d["summary"] = self.get_summary(d["arxiv_id"])
            out.append(d)
        return out

    def latest_selection_day(self) -> str | None:
        row = self.conn.execute("SELECT MAX(selected_on) FROM selections").fetchone()
        return row[0] if row else None

    def total_cost(self) -> float:
        return self.conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM summaries").fetchone()[0]

    @staticmethod
    def _paper_row(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["authors"] = json.loads(d["authors"])
        d["categories"] = json.loads(d["categories"])
        return d

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]

    def latest(self, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM papers ORDER BY first_seen_at DESC, arxiv_id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._paper_row(r) for r in rows]
