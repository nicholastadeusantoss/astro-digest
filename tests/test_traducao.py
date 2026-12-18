import json
from pathlib import Path
from unittest import mock

import pytest

import astro_digest.arxiv_client as ac
from astro_digest.analise.traducao import chave_origem, exemplo_offline_json, json_schema, traduzir_analise
from astro_digest.cli import _today, main
from astro_digest.ranking import Pick
from astro_digest.resumo import FakeProvider, ResumoInvalido
from astro_digest.storage import PaperStore
from tests.test_analise import analise

RSS = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()
MOTIVO = "Mostra SBI com CNN."


def traducao(**over):
    base = {
        "tldr": "Uses a CNN trained on simulations to infer H0 from 42 lenses.",
        "problem": "Explicit likelihoods are expensive for large samples of lensed quasars.",
        "data": "100000 simulated lenses; test with 42.", "techniques": "Convolutional neural network.",
        "metrics": "RMSE on the validation set.",
        "results": ["RMSE of 0.12 on validation."],
        "author_limitations": ["Simulations ignore line-of-sight structures."],
        "critical_notes": ["Possible bias from line-of-sight structures."],
        "code_availability": "Available.", "data_availability": "not mentioned",
        "data_science_relevance": "Example of SBI with a CNN and a train/validation/test split.",
        "term_explanations": ["Measuring the expansion from the delay between images."],
        "uncertainty_reasons": "Clear text.", "why_read": "Shows SBI with a CNN.",
        "verdict_reason": "Good SBI example, but a toy study.", "reading_tip": "Start with Section 2.",
        "swoop_debate": "Explicit likelihood versus simulation-based inference.",
        "swoop_question": "Does a CNN trained on simulations recover H0?",
        "swoop_method": "CNN trained on 100000 simulated lenses.",
        "swoop_conclusion": "It recovers H0, with possible line-of-sight bias.",
        "street_view": ["How they split training, validation and test.", "The validation RMSE."],
        "rubber_duck": "The authors taught a program to measure the expansion of the Universe from fake images.",
    }
    base.update(over)
    return json.dumps(base)


def test_schema_is_closed():
    s = json_schema()
    assert s["additionalProperties"] is False and "why_read" in s["required"]


def test_translation_keeps_quotes_links_and_terms_from_original():
    pt = analise()
    r = traduzir_analise(pt, MOTIVO, FakeProvider(traducao()))
    en = r.analise_en
    assert en["tldr"].startswith("Uses a CNN") and r.motivo_en == "Shows SBI with a CNN."
    assert en["titulo_pt"] == ""
    # nada disso passa pelo modelo
    assert en["resultados"][0]["evidencia"]["trecho"] == pt["resultados"][0]["evidencia"]["trecho"]
    assert en["resultados"][0]["evidencia"]["local"] == "Table 1"
    assert en["observacoes_criticas"][0]["evidencia"] == {**pt["observacoes_criticas"][0]["evidencia"], "local": "Section 3"}
    assert en["reprodutibilidade"]["links"] == pt["reprodutibilidade"]["links"]
    assert en["termos_tecnicos"][0]["termo"] == "Time-delay cosmography"
    assert en["tipo_de_estudo"] == pt["tipo_de_estudo"] and en["incerteza"]["nivel"] == "baixa"
    assert not r.avisos
    assert pt["tldr"].startswith("Usa uma CNN")  # original intacto
    # três passagens: veredito e dificuldade copiados; textos traduzidos; local do roteiro por regra
    assert en["panoramica"]["veredito"] == "mergulho" and en["panoramica"]["dificuldade"] == "intermediario"
    assert en["mergulho"]["pergunta"].startswith("Does a CNN")
    assert [x["local"] for x in en["visao_de_rua"]] == ["Section 2", "Table 1"]
    assert en["patinho_de_borracha"].startswith("The authors")


def test_old_analysis_without_three_passes_translates_with_empty_fields():
    antiga = {k: v for k, v in analise().items() if k not in ("panoramica", "mergulho", "visao_de_rua", "patinho_de_borracha")}
    vazios = dict(verdict_reason="", reading_tip="", swoop_debate="", swoop_question="", swoop_method="",
                  swoop_conclusion="", street_view=[], rubber_duck="")
    r = traduzir_analise(antiga, MOTIVO, FakeProvider(traducao(**vazios)))
    assert "mergulho" not in r.analise_en and r.analise_en["tldr"].startswith("Uses")
    with pytest.raises(ResumoInvalido, match="rubber_duck"):
        traduzir_analise(antiga, MOTIVO, FakeProvider(traducao(**{**vazios, "rubber_duck": "invented"})))


def test_translation_flags_new_numbers():
    r = traduzir_analise(analise(), MOTIVO, FakeProvider(traducao(tldr="Infers H0 from 7 lenses with 99% accuracy.")))
    assert r.avisos and "7" in r.avisos[0] and "99" in r.avisos[0]


def test_translation_with_wrong_list_sizes_is_rejected():
    with pytest.raises(ResumoInvalido, match="results"):
        traduzir_analise(analise(), MOTIVO, FakeProvider(traducao(results=["a", "b"])))


def test_source_key_changes_with_analysis_or_reason():
    a = analise()
    assert chave_origem(a, "x") == chave_origem(analise(), "x")
    assert chave_origem(a, "x") != chave_origem(a, "y")
    assert chave_origem(a, "x") != chave_origem(analise(tldr="outro"), "x")


def test_offline_example_roundtrip():
    a = analise()
    r = traduzir_analise(a, MOTIVO, FakeProvider(exemplo_offline_json(a, MOTIVO)))
    assert r.analise_en["tldr"].startswith("[EN]") and r.motivo_en.startswith("[EN]")


def _db_with_analysis(tmp_path):
    db = str(tmp_path / "t.db")
    with mock.patch.object(ac.ArxivClient, "_get", return_value=RSS):
        assert main(["--db", db, "collect", "-c", "astro-ph"]) == 0
    with PaperStore(db) as store:
        store.save_selection(_today(), [Pick("2612.00001", 9, 7, "SBI com CNN.", "llm"),
                                        Pick("2612.00002", 2, 5, "Sem tradução.", "llm")])
    return db


def test_cli_translate_is_idempotent_and_site_is_bilingual(tmp_path):
    db = _db_with_analysis(tmp_path)
    assert main(["--db", db, "analyze", "--offline", "--ids", "2612.00001"]) == 0
    assert main(["--db", db, "translate", "--offline"]) == 0
    with PaperStore(db) as store:
        t = store.get_translation("2612.00001", "en")
        assert t and t["analysis"]["tldr"].startswith("[EN]") and t["reason"] == "[EN] SBI com CNN."
        assert store.get_translation("2612.00002", "en") is None   # sem análise, nada a traduzir
        created = t["created_at"]
    assert main(["--db", db, "translate", "--offline"]) == 0          # nada pendente: não refaz
    with PaperStore(db) as store:
        assert store.get_translation("2612.00001", "en")["created_at"] == created
    assert main(["--db", db, "analyze", "--offline", "--ids", "2612.00002"]) == 0  # analisado, ainda sem EN

    site = tmp_path / "site"
    assert main(["--db", db, "site", "--out", str(site)]) == 0
    day = f"dias/{_today()}.html"
    pt, en = (site / day).read_text(), (site / "en" / day).read_text()
    assert '<html lang="pt-BR">' in pt and '<html lang="en">' in en
    # seletor aponta para a mesma página no outro idioma
    assert f"href='../en/{day}'" in pt and f"href='../../{day}'" in en
    assert "Limitações declaradas pelos autores" in pt and "[EN] SBI com CNN." not in pt
    assert "Limitations stated by the authors" in en and "[EN] SBI com CNN." in en
    # paper sem tradução cai no português com aviso
    assert "English version not available yet" in en
    for page in ("index.html", "arquivo.html", "sobre.html"):
        assert (site / "en" / page).exists()
    assert "localStorage" in (site / "index.html").read_text()        # lembra a escolha de idioma
    assert "location.replace" not in (site / "en" / "index.html").read_text()


def test_email_stays_in_portuguese(tmp_path):
    db = _db_with_analysis(tmp_path)
    assert main(["--db", db, "analyze", "--offline", "--ids", "2612.00001"]) == 0
    assert main(["--db", db, "translate", "--offline"]) == 0
    out = tmp_path / "d.html"
    assert main(["--db", db, "digest", "--out", str(out)]) == 0
    email = out.read_text()
    assert "Por que ler" in email and "[EN]" not in email
