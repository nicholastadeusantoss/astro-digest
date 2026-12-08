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
