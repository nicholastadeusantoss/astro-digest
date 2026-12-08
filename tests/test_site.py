from pathlib import Path

from astro_digest.cli import main
from astro_digest.parsers import parse_rss
from astro_digest.ranking import Pick
from astro_digest.storage import PaperStore

RSS = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()


def test_site_has_index_day_pages_archive_and_about(tmp_path):
    db = tmp_path / "t.db"
    with PaperStore(db) as store:
        store.save(parse_rss(RSS))
        store.save_selection("2026-12-07", [Pick("2611.09999", 2, 5, "Antigo.", "llm")])
        store.save_selection("2026-12-08", [Pick("2612.00001", 9, 7, "SBI com <flows>.", "llm")])
    out = tmp_path / "site"
    assert main(["--db", str(db), "site", "--out", str(out)]) == 0
    index = (out / "index.html").read_text()
    assert "A Toy Measurement of the Hubble Constant" in index      # dia mais recente
    assert "SBI com &lt;flows&gt;." in index                         # motivo escapado
    assert "dias/2026-12-07.html" in index                           # link para dia anterior
    assert (out / "dias" / "2026-12-07.html").exists()
    assert "Revised Old Paper" in (out / "arquivo.html").read_text()
    assert (out / "sobre.html").exists() and (out / ".nojekyll").exists()


def test_site_empty_db(tmp_path):
    out = tmp_path / "site"
    assert main(["--db", str(tmp_path / "v.db"), "site", "--out", str(out)]) == 0
    assert "Em breve" in (out / "index.html").read_text()
