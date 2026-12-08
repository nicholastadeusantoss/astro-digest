from dataclasses import replace
from pathlib import Path

from astro_digest.parsers import parse_rss
from astro_digest.storage import PaperStore

FIXTURES = Path(__file__).parent / "fixtures"


def _papers():
    return parse_rss((FIXTURES / "rss_sample.xml").read_bytes())


def test_save_is_idempotent(tmp_path):
    with PaperStore(tmp_path / "test.db") as store:
        assert store.save(_papers()) == (3, 0)
        assert store.save(_papers()) == (0, 0)  # rodar de novo não duplica
        assert store.count() == 3


def test_newer_version_updates_row():
    with PaperStore(":memory:") as store:
        original = _papers()[0]
        store.save([original])
        newer = replace(original, version=2, abstract="Revised abstract.")
        assert store.save([newer]) == (0, 1)
        row = store.latest(1)[0]
        assert row["version"] == 2
        assert row["abstract"] == "Revised abstract."
        # versão antiga chegando depois não sobrescreve
        assert store.save([original]) == (0, 0)
        assert store.latest(1)[0]["version"] == 2


def test_authors_roundtrip_as_list():
    with PaperStore(":memory:") as store:
        store.save(_papers())
        row = next(r for r in store.latest(10) if r["arxiv_id"] == "2612.00001")
        assert row["authors"] == ["Ana Silva", "Bruno Souza", "Carla Lima"]


def _fake_result(version_note="v1"):
    return {
        "resumo": {"titulo_pt": "Título", "o_que_fez": "Fez algo.", "incerteza": {"nivel": "baixa", "motivos": ""}},
        "fidelidade": {"ok": False, "avisos": ["número 42 não está no abstract"]},
        "meta": {"modelo": "claude-haiku-5-5", "prompt_version": version_note, "input_tokens": 1500,
                 "output_tokens": 500, "custo_usd": 0.0004, "tentativas": 1},
    }


def test_pending_summaries_and_save():
    with PaperStore(":memory:") as store:
        store.save(_papers())
        assert len(store.pending_summaries(limit=10)) == 3
        store.save_summary("2612.00001", 1, _fake_result())
        pending = {p["arxiv_id"] for p in store.pending_summaries(limit=10)}
        assert "2612.00001" not in pending and len(pending) == 2
        s = store.get_summary("2612.00001")
        assert s["summary"]["titulo_pt"] == "Título"
        assert s["warnings"] == ["número 42 não está no abstract"]
        assert store.total_cost() == 0.0004


def test_new_paper_version_needs_new_summary():
    with PaperStore(":memory:") as store:
        original = _papers()[0]
        store.save([original])
        store.save_summary(original.arxiv_id, 1, _fake_result())
        assert store.pending_summaries() == []
        store.save([replace(original, version=2)])
        assert [p["arxiv_id"] for p in store.pending_summaries()] == [original.arxiv_id]
