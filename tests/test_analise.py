import json
from pathlib import Path
from unittest import mock

import pytest

import astro_digest.arxiv_client as ac
from astro_digest.analise import analisar_paper, json_schema
from astro_digest.analise.validacao import trecho_no_texto, _norm
from astro_digest.cli import main
from astro_digest.fulltext import fetch_fulltext, html_to_text
from astro_digest.ranking import Pick
from astro_digest.resumo import FakeProvider
from astro_digest.storage import PaperStore

FIX = Path(__file__).parent / "fixtures"
HTML = (FIX / "arxiv_html_sample.html").read_text()
RSS = (FIX / "rss_sample.xml").read_bytes()
TITULO = "Simulation-based inference of the Hubble constant with a toy CNN"


def analise(**over):
    base = {
        "titulo_pt": "Inferência baseada em simulação da constante de Hubble com uma CNN de brinquedo",
        "tldr": "Usa uma CNN treinada em simulações para inferir H0 de 42 lentes.",
        "problema": "Likelihoods explícitas são caras para grandes amostras de quasares lenteados.",
        "metodo": {"dados": "100000 lentes simuladas; teste com 42.", "tecnicas": "Rede neural convolucional.",
                   "metricas_e_comparacoes": "RMSE no conjunto de validação."},
        "resultados": [
            {"afirmacao": "RMSE de 0.12 na validação.",
             "evidencia": {"local": "Tabela 1", "trecho": "The CNN reaches an RMSE of 0.12 on the validation set."}},
        ],
        "limitacoes_dos_autores": ["Simulações ignoram estruturas na linha de visada."],
        "observacoes_criticas": [
            {"ponto": "Possível viés por estruturas na linha de visada.",
             "evidencia": {"local": "Seção 3", "trecho": "neglect line-of-sight structures, which may bias the inferred value"}},
        ],
        "reprodutibilidade": {"codigo": "Disponível.", "dados": "não mencionado",
                              "links": ["https://github.com/example/toy-sbi"]},
        "relevancia_ciencia_de_dados": "Exemplo de SBI com CNN e separação treino/validação/teste.",
        "termos_tecnicos": [{"termo": "Time-delay cosmography", "explicacao": "Medir a expansão pelo atraso entre imagens."}],
        "tipo_de_estudo": "simulacao",
        "incerteza": {"nivel": "baixa", "motivos": "Texto claro."},
        "panoramica": {"veredito": "mergulho", "motivo": "Bom exemplo de SBI, mas é um estudo de brinquedo.",
                       "dificuldade": "intermediario", "dica_de_leitura": "Comece pela Seção 2 e pule a Introdução."},
        "mergulho": {"debate": "Likelihood explícita versus inferência baseada em simulação.",
                     "pergunta": "Uma CNN treinada em simulações recupera H0?",
                     "metodo": "CNN treinada em 100000 lentes simuladas.",
                     "conclusao": "Recupera H0, com possível viés de linha de visada."},
        "visao_de_rua": [{"local": "Seção 2", "o_que_procurar": "Como separaram treino, validação e teste."},
                         {"local": "Tabela 1", "o_que_procurar": "O RMSE na validação."}],
        "patinho_de_borracha": "Os autores ensinaram um programa a medir a expansão do Universo olhando imagens falsas.",
    }
    base.update(over)
    return base


def test_html_to_text_keeps_sections_math_captions_and_drops_refs():
    t = html_to_text(HTML)
    assert "## 2 Data and methods" in t
    assert "$H_{0}=70.3\\pm 1.2$" in t
    assert "[Table]" in t and "RMSE of 0.12" in t
    assert "References" not in t and "Smith J." not in t and "var x" not in t and "Menu" not in t


def test_fetch_fulltext_html_then_pdf_then_none(monkeypatch):
    class HtmlOk:
        def _get(self, url):
            return HTML.encode()
    texto, origem = fetch_fulltext(HtmlOk(), "2612.00001", 1)
    assert origem == "html" and "Data and methods" in texto

    calls = []

    class HtmlFailsPdfOk:
        def _get(self, url):
            calls.append(url)
            if "/html/" in url:
                raise RuntimeError("404")
            return b"%PDF-fake"
    import astro_digest.fulltext as ft
    monkeypatch.setattr(ft, "pdf_to_text", lambda data: "texto do pdf " * 300)
    texto, origem = fetch_fulltext(HtmlFailsPdfOk(), "2612.00001", 2)
    assert origem == "pdf" and calls == ["https://arxiv.org/html/2612.00001v2", "https://arxiv.org/pdf/2612.00001v2"]

    class Boom:
        def _get(self, url):
            raise RuntimeError("404")
    assert fetch_fulltext(Boom(), "2612.00001", 1) == (None, "")


def test_long_lists_are_trimmed_not_rejected():
    muitos = [{"termo": f"term {i}", "explicacao": "x"} for i in range(12)]
    r = analisar_paper(TITULO, "abs", FakeProvider(json.dumps(analise(termos_tecnicos=muitos))), fulltext=html_to_text(HTML))
    assert len(r.analise.termos_tecnicos) == 6 and r.tentativas == 1


def test_trecho_tolerates_spacing_quotes_and_ellipsis():
    fonte = _norm(html_to_text(HTML))
    assert trecho_no_texto("The CNN  reaches an RMSE of 0.12", fonte)
    assert trecho_no_texto("We generate 100000 mock lenses ... keeping 20 percent for validation", fonte)
    assert not trecho_no_texto("The CNN reaches an RMSE of 0.05 on the validation set", fonte)


def test_schema_is_closed_and_complete():
    s = json_schema()
    assert s["additionalProperties"] is False and "resultados" in s["required"]
    assert "$ref" not in json.dumps(s)


def test_analisar_ok_and_evidence_checked():
    texto = html_to_text(HTML)
    r = analisar_paper(TITULO, "abs", FakeProvider(json.dumps(analise())), fulltext=texto)
    assert r.fonte == "fulltext"
    assert (r.evidencias.encontrados, r.evidencias.total) == (2, 2) and r.evidencias.ok


def test_analisar_flags_invented_quote_number_and_link():
    ruim = analise(
        tldr="Infere H0 com 7 lentes.",
        resultados=[{"afirmacao": "Erro de 0.01.",
                     "evidencia": {"local": "Tabela 9", "trecho": "We achieve state of the art accuracy."}}],
        reprodutibilidade={"codigo": "Disponível.", "dados": "x", "links": ["https://zenodo.org/inventado"]},
    )
    r = analisar_paper(TITULO, "abs", FakeProvider(json.dumps(ruim)), fulltext=html_to_text(HTML))
    avisos = " | ".join(r.evidencias.avisos)
    assert "Trecho citado não encontrado" in avisos
    assert "Números que não aparecem" in avisos and "0.01" in avisos
    assert "zenodo.org/inventado" in avisos


def test_street_view_locations_are_checked_against_sections():
    from astro_digest.analise.validacao import local_no_texto
    texto = html_to_text(HTML)
    assert local_no_texto("Seção 2", texto) and local_no_texto("Tabela 1", texto)
    assert local_no_texto("Seção 5.1", texto) is False and local_no_texto("Figura 4", texto) is False
    assert local_no_texto("Introdução", texto) is None
    assert local_no_texto("Seção 2", "Abstract\nsó o abstract") is None
    ruim = analise(visao_de_rua=[{"local": "Seção 5.1", "o_que_procurar": "x"}],
                   patinho_de_borracha="Funciona em 97% dos casos.")
    r = analisar_paper(TITULO, "abs", FakeProvider(json.dumps(ruim)), fulltext=texto)
    avisos = " | ".join(r.evidencias.avisos)
    assert "Local do roteiro não encontrado no texto: Seção 5.1" in avisos and "97" in avisos


def test_three_pass_card_and_old_analyses_still_render():
    from astro_digest.digest import render_card
    item = {"arxiv_id": "2612.00001", "title": TITULO, "link": "https://arxiv.org/abs/2612.00001",
            "authors": ["A"], "announce_type": "new", "primary_category": "astro-ph.CO",
            "analysis": {"analysis": analise(), "source": "fulltext", "evidence_found": 2,
                         "evidence_total": 2, "warnings": []}}
    html = render_card(item, collapsible=True)
    for txt in ("Vale um mergulho de 5 min", "Leitura intermediária", "2ª passagem", "patinho de borracha",
                "Visão de rua", "<b>Seção 2</b>", "Como separaram treino"):
        assert txt in html
    assert html.index("1ª passagem") < html.index("2ª passagem") < html.index("3ª passagem") < html.index("Resultados-chave")
    antiga = {k: v for k, v in analise().items() if k not in ("panoramica", "mergulho", "visao_de_rua", "patinho_de_borracha")}
    html_antigo = render_card({**item, "analysis": {**item["analysis"], "analysis": antiga}}, collapsible=True)
    assert "Resultados-chave" in html_antigo and "passagem" not in html_antigo


def test_analisar_without_fulltext_uses_abstract():
    r = analisar_paper(TITULO, "We infer H0.", FakeProvider(json.dumps(analise())))
    assert r.fonte == "abstract"


def test_cli_analyze_offline_then_email_and_site(tmp_path):
    db = str(tmp_path / "t.db")
    with mock.patch.object(ac.ArxivClient, "_get", return_value=RSS):
        assert main(["--db", db, "collect", "-c", "astro-ph"]) == 0
    from astro_digest.cli import _today
    with PaperStore(db) as store:
        store.save_selection(_today(), [Pick("2612.00001", 9, 7, "SBI.", "llm")])
    assert main(["--db", db, "analyze", "--offline"]) == 0
    with PaperStore(db) as store:
        a = store.get_analysis("2612.00001")
        assert a["source"] == "abstract" and a["analysis"]["tldr"].startswith("Exemplo")
        # análise feita só com abstract fica pendente para tentar o texto completo de novo
        assert len(store.pending_analyses(["2612.00001"])) == 1
    out = tmp_path / "d.html"
    assert main(["--db", db, "digest", "--out", str(out)]) == 0
    email = out.read_text()
    # e-mail = mesmo conteúdo da página do dia (análise inteira), com estilos inline e sem <details>
    assert "Limitações declaradas pelos autores" in email and "Ver no site" in email
    assert "Basta o panorama" in email and "Visão de rua" in email
    assert "class=" not in email and "<details" not in email
    site = tmp_path / "site"
    assert main(["--db", db, "site", "--out", str(site)]) == 0
    index = (site / "index.html").read_text()
    assert "Limitações declaradas pelos autores" in index and "<details" in index


def test_surrogates_are_removed():
    t = html_to_text("<p>" + "a" * 10 + "\ud835 ok</p>")
    t.encode("utf-8")  # não pode levantar
    assert "ok" in t
