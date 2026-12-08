import json
from pathlib import Path
from unittest import mock

import astro_digest.arxiv_client as ac
from astro_digest.cli import main
from astro_digest.ranking import DS_MIN, choose, keyword_score
from astro_digest.resumo import FakeProvider
from astro_digest.storage import PaperStore

RSS = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()


def paper(aid, title, abstract="", cats=("astro-ph.CO",), kind="new"):
    return {"arxiv_id": aid, "title": title, "abstract": abstract, "categories": list(cats), "announce_type": kind}


ML = paper("1", "Simulation-based inference of cosmological parameters with normalizing flows",
           "We train a neural network emulator ...", cats=("astro-ph.CO", "cs.LG"))
STATS = paper("2", "A Bayesian hierarchical model for supernova light curves", "We use MCMC ...")
PLAIN1 = paper("3", "Dust in nearby galaxies", "We observe dust.")
PLAIN2 = paper("4", "Magnetic fields in the intracluster medium", "We study fields.", kind="cross")


def test_keyword_score_prefers_data_science():
    assert keyword_score(ML) >= DS_MIN
    assert keyword_score(ML) > keyword_score(STATS) > keyword_score(PLAIN1) == 0


def test_choose_without_llm_uses_keywords_and_fills_to_top():
    picks = choose([PLAIN1, STATS, PLAIN2, ML], provider=None, top=3)
    assert [p.arxiv_id for p in picks] == ["1", "2", "3"]  # ML, stats, depois 'new' antes de cross
    assert all(p.method == "keywords" for p in picks)


def test_choose_with_llm_orders_ds_first_then_general_and_ignores_unknown_ids():
    resposta = json.dumps({"escolhidos": [
        {"arxiv_id": "3", "nota_ciencia_de_dados": 0, "nota_relevancia_geral": 9, "motivo": "Resultado forte."},
        {"arxiv_id": "999", "nota_ciencia_de_dados": 10, "nota_relevancia_geral": 10, "motivo": "inventado"},
        {"arxiv_id": "1", "nota_ciencia_de_dados": 9, "nota_relevancia_geral": 6, "motivo": "SBI com flows."},
        {"arxiv_id": "4", "nota_ciencia_de_dados": 1, "nota_relevancia_geral": 4, "motivo": "Ok."},
    ]})
    picks = choose([ML, STATS, PLAIN1, PLAIN2], provider=FakeProvider(resposta), top=3)
    assert [p.arxiv_id for p in picks] == ["1", "3", "4"]
    assert picks[0].motivo == "SBI com flows." and picks[0].method == "llm"


def test_choose_falls_back_when_llm_returns_garbage():
    picks = choose([ML, PLAIN1], provider=FakeProvider("não é json"), top=2)
    assert [p.method for p in picks] == ["keywords", "keywords"]


def test_select_summarize_digest_flow(tmp_path):
    db = str(tmp_path / "t.db")
    with mock.patch.object(ac.ArxivClient, "_get", return_value=RSS):
        assert main(["--db", db, "collect", "-c", "astro-ph"]) == 0
    assert main(["--db", db, "select", "--top", "1", "--no-llm"]) == 0
    assert main(["--db", db, "summarize", "--selected", "--offline"]) == 0
    with PaperStore(db) as store:
        day = store.latest_selection_day()
        sel = store.selection(day)
        assert len(sel) == 1 and sel[0]["summary"] is not None
        assert len(store.candidates()) == 1  # o outro paper continua candidato; o escolhido não volta
    out = tmp_path / "d.html"
    assert main(["--db", db, "digest", "--out", str(out)]) == 0
    html = out.read_text()
    assert "#1" in html and "Por que ler" in html and html.count("<h3") == 1


def test_select_is_idempotent_per_day_unless_forced(tmp_path):
    db = str(tmp_path / "t.db")
    with mock.patch.object(ac.ArxivClient, "_get", return_value=RSS):
        main(["--db", db, "collect", "-c", "astro-ph"])
    assert main(["--db", db, "select", "--top", "1", "--no-llm"]) == 0
    assert main(["--db", db, "select", "--top", "1", "--no-llm"]) == 0  # 2ª vez no mesmo dia: nada muda
    with PaperStore(db) as store:
        assert len(store.selection(store.latest_selection_day())) == 1
    assert main(["--db", db, "select", "--top", "1", "--no-llm", "--force"]) == 0
    with PaperStore(db) as store:
        assert len(store.selection(store.latest_selection_day())) == 1
