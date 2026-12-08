from pathlib import Path
from unittest import mock

from astro_digest.cli import main
from astro_digest.digest import clean_latex, recent_items, render_html
from astro_digest.parsers import parse_rss
from astro_digest.storage import PaperStore

RSS = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()


def test_clean_latex():
    assert clean_latex(r"3$\times$2-point analysis") == "3×2-point analysis"
    assert clean_latex(r"$w_0w_a$CDM and $\Lambda$CDM") == "w0waCDM and ΛCDM"
    assert clean_latex(r"$H_{0}$ tension") == "H0 tension"
    assert clean_latex(r"stars in \textit{Gaia} DR4") == "stars in Gaia DR4"


def _store_with_summary():
    store = PaperStore(":memory:")
    store.save(parse_rss(RSS))
    store.save_summary("2612.00001", 1, {
        "resumo": {"titulo_pt": "Uma medida <de> brinquedo", "o_que_fez": "Mediu H0.", "como_fez": "Lentes.",
                   "por_que_importa": "Tensão de Hubble.", "termos_tecnicos": [{"termo": "H0", "explicacao": "Taxa de expansão."}],
                   "tipo_de_estudo": "observacional", "incerteza": {"nivel": "baixa", "motivos": "Claro."}},
        "fidelidade": {"ok": True, "avisos": []},
        "meta": {"modelo": "claude-haiku-5-5", "prompt_version": "v2", "input_tokens": 1, "output_tokens": 1,
                 "custo_usd": 0.0, "tentativas": 1},
    })
    return store


def test_render_html_has_summary_new_first_and_escapes():
    with _store_with_summary() as store:
        items = recent_items(store, hours=30)
    assert [i["announce_type"] for i in items][0] == "new"
    html = render_html(items, "08/12/2026")
    assert "Uma medida &lt;de&gt; brinquedo" in html          # HTML escapado
    assert "Resumo ainda não gerado" in html                 # paper sem resumo aparece
    assert "https://arxiv.org/abs/2612.00001" in html


def test_cli_digest_out_and_send(tmp_path, monkeypatch):
    db, out = str(tmp_path / "t.db"), tmp_path / "d.html"
    _ = PaperStore(db); _.save(parse_rss(RSS)); _.close()
    monkeypatch.setenv("SMTP_USER", "eu@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    with mock.patch("smtplib.SMTP_SSL") as smtp:
        assert main(["--db", db, "digest", "--all", "--out", str(out), "--send"]) == 0
    assert out.read_text().startswith("<!DOCTYPE html>")
    sent = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert sent["To"] == "eu@example.com" and "Digest astro-ph" in sent["Subject"]


def test_cli_digest_empty_does_not_send(tmp_path):
    with mock.patch("smtplib.SMTP_SSL") as smtp:
        assert main(["--db", str(tmp_path / "vazio.db"), "digest", "--send"]) == 0
    smtp.assert_not_called()
