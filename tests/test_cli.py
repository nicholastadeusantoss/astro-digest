from pathlib import Path
from unittest import mock

import astro_digest.arxiv_client as ac
from astro_digest.cli import main
from astro_digest.storage import PaperStore

RSS = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()


def test_collect_then_summarize_offline(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    with mock.patch.object(ac.ArxivClient, "_get", return_value=RSS):
        assert main(["--db", db, "collect", "-c", "astro-ph.CO"]) == 0
    assert main(["--db", db, "summarize", "--estimate"]) == 0
    assert main(["--db", db, "summarize", "--offline", "-n", "1"]) == 0
    with PaperStore(db) as store:
        assert len(store.pending_summaries()) == 1  # 2 coletados (new+cross), 1 resumido
    assert main(["--db", db, "show"]) == 0
    assert "PT: Título de exemplo" in capsys.readouterr().out
