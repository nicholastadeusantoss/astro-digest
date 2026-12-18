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

CREATE TABLE IF NOT EXISTS analyses (
    arxiv_id       TEXT PRIMARY KEY REFERENCES papers(arxiv_id),
    paper_version  INTEGER NOT NULL,
    source         TEXT NOT NULL,          -- fulltext | abstract
    model          TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    analysis_json  TEXT NOT NULL,          -- AnalisePaper (JSON)
    evidence_ok    INTEGER NOT NULL,
    evidence_found INTEGER NOT NULL,       -- trechos citados encontrados no texto
    evidence_total INTEGER NOT NULL,
    warnings       TEXT NOT NULL,          -- JSON (lista)
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    cost_usd       REAL NOT NULL,
    created_at     TEXT NOT NULL
);

-- Versões traduzidas da análise (hoje só "en"), para o site bilíngue.
CREATE TABLE IF NOT EXISTS translations (
    arxiv_id       TEXT NOT NULL REFERENCES papers(arxiv_id),
    lang           TEXT NOT NULL,
    source_key     TEXT NOT NULL,          -- hash da análise + motivo traduzidos (muda => refaz)
    model          TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    analysis_json  TEXT NOT NULL,          -- AnalisePaper com os textos no idioma `lang`
    reason         TEXT NOT NULL,          -- motivo da seleção traduzido
    warnings       TEXT NOT NULL,          -- JSON (lista)
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    cost_usd       REAL NOT NULL,
    created_at     TEXT NOT NULL,
    PRIMARY KEY (arxiv_id, lang)
);

-- Papers avulsos (pedidos à mão: PDF ou arXiv). Ficam fora da seleção diária.
CREATE TABLE IF NOT EXISTS on_demand (
    arxiv_id     TEXT PRIMARY KEY REFERENCES papers(arxiv_id),   -- "pdf-<hash>" para PDFs fora do arXiv
    requested_at TEXT NOT NULL,
    request_ref  TEXT NOT NULL DEFAULT ''                         -- ex.: link da issue que pediu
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

    def save_analysis(self, arxiv_id: str, paper_version: int, result: dict) -> None:
        """Grava a análise de investigador. `result` é ResultadoAnalise.to_dict()."""
        meta, ev = result["meta"], result["evidencias"]
        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO analyses (arxiv_id, paper_version, source, model, prompt_version,
                       analysis_json, evidence_ok, evidence_found, evidence_total, warnings, input_tokens,
                       output_tokens, cost_usd, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (arxiv_id, paper_version, meta["fonte"], meta["modelo"], meta["prompt_version"],
                 json.dumps(result["analise"], ensure_ascii=False), int(ev["ok"]), ev["encontrados"],
                 ev["total"], json.dumps(ev["avisos"], ensure_ascii=False), meta["input_tokens"],
                 meta["output_tokens"], meta["custo_usd"], _now()),
            )

    def get_analysis(self, arxiv_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM analyses WHERE arxiv_id = ?", (arxiv_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["analysis"] = json.loads(d.pop("analysis_json"))
        d["warnings"] = json.loads(d["warnings"])
        return d

    def save_translation(self, arxiv_id: str, lang: str, source_key: str, r) -> None:
        """Grava a tradução. `r` é ResultadoTraducao."""
        from astro_digest.analise.traducao import PROMPT_VERSION

        with self.conn:
            self.conn.execute(
                """INSERT OR REPLACE INTO translations (arxiv_id, lang, source_key, model, prompt_version,
                       analysis_json, reason, warnings, input_tokens, output_tokens, cost_usd, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (arxiv_id, lang, source_key, r.modelo, PROMPT_VERSION, json.dumps(r.analise_en, ensure_ascii=False),
                 r.motivo_en, json.dumps(r.avisos, ensure_ascii=False), r.uso.input_tokens, r.uso.output_tokens,
                 round(r.custo_usd, 6), _now()),
            )

    def get_translation(self, arxiv_id: str, lang: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM translations WHERE arxiv_id = ? AND lang = ?",
                                (arxiv_id, lang)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["analysis"] = json.loads(d.pop("analysis_json"))
        d["warnings"] = json.loads(d["warnings"])
        return d

    def selection_days(self) -> list[str]:
        return [r[0] for r in self.conn.execute(
            "SELECT DISTINCT selected_on FROM selections ORDER BY selected_on DESC").fetchall()]

    def pending_analyses(self, ids: list[str]) -> list[dict]:
        if not ids:
            return []
        rows = self.conn.execute(
            f"""SELECT p.* FROM papers p LEFT JOIN analyses a ON a.arxiv_id = p.arxiv_id
                WHERE p.arxiv_id IN ({','.join('?' * len(ids))})
                  AND (a.arxiv_id IS NULL OR a.paper_version < p.version OR a.source = 'abstract')""", ids
        ).fetchall()
        return [self._paper_row(r) for r in rows]

    def candidates(self, hours: int = 30) -> list[dict]:
        """Papers vistos nas últimas `hours` horas que ainda não foram selecionados em nenhum dia."""
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
        rows = self.conn.execute(
            """SELECT p.* FROM papers p LEFT JOIN selections s ON s.arxiv_id = p.arxiv_id
               WHERE p.first_seen_at >= ? AND s.arxiv_id IS NULL
                 AND p.arxiv_id NOT IN (SELECT arxiv_id FROM on_demand)""", (since,)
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

    def clear_selection(self, day: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM selections WHERE selected_on = ?", (day,))

    def selection(self, day: str) -> list[dict]:
        """Papers selecionados no dia, em ordem, com seleção e resumo."""
        rows = self.conn.execute(
            "SELECT p.*, s.selected_on, s.rank, s.score_ds, s.score_geral, s.reason, s.method FROM selections s "
            "JOIN papers p ON p.arxiv_id = s.arxiv_id WHERE s.selected_on = ? ORDER BY s.rank", (day,)
        ).fetchall()
        out = []
        for r in rows:
            d = self._paper_row(r)
            d["summary"] = self.get_summary(d["arxiv_id"])
            d["analysis"] = self.get_analysis(d["arxiv_id"])
            d["translation_en"] = self.get_translation(d["arxiv_id"], "en")
            out.append(d)
        return out

    def save_on_demand(self, arxiv_id: str, request_ref: str = "") -> None:
        with self.conn:
            self.conn.execute(
                """INSERT INTO on_demand (arxiv_id, requested_at, request_ref) VALUES (?,?,?)
                   ON CONFLICT(arxiv_id) DO UPDATE SET requested_at = excluded.requested_at,
                   request_ref = CASE WHEN excluded.request_ref != '' THEN excluded.request_ref ELSE request_ref END""",
                (arxiv_id, _now(), request_ref))

    def on_demand(self, arxiv_id: str | None = None) -> list[dict]:
        """Papers avulsos (mais recentes primeiro), no mesmo formato de `selection`."""
        sql = ("SELECT p.*, o.requested_at, o.request_ref FROM on_demand o JOIN papers p ON p.arxiv_id = o.arxiv_id"
               + (" WHERE o.arxiv_id = ?" if arxiv_id else "") + " ORDER BY o.requested_at DESC")
        out = []
        for r in self.conn.execute(sql, (arxiv_id,) if arxiv_id else ()).fetchall():
            d = self._paper_row(r)
            d["on_demand"] = True
            d["summary"] = None
            d["analysis"] = self.get_analysis(d["arxiv_id"])
            d["translation_en"] = self.get_translation(d["arxiv_id"], "en")
            out.append(d)
        return out

    def latest_selection_day(self) -> str | None:
        row = self.conn.execute("SELECT MAX(selected_on) FROM selections").fetchone()
        return row[0] if row else None

    def total_cost(self) -> float:
        return self.conn.execute(
            "SELECT (SELECT COALESCE(SUM(cost_usd), 0) FROM summaries) + (SELECT COALESCE(SUM(cost_usd), 0) FROM analyses)"
            " + (SELECT COALESCE(SUM(cost_usd), 0) FROM translations)"
        ).fetchone()[0]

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
