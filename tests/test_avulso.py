import json
from unittest import mock

import pytest

from astro_digest import avulso
from astro_digest.cli import main
from astro_digest.storage import PaperStore


def make_pdf(lines, title=None):
    """PDF mínimo com texto (Helvetica), sem dependências."""
    content = "BT /F1 9 Tf 40 800 Td 11 TL " + " ".join(
        "(" + l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    if title:
        objs.append(f"<< /Title ({title}) /Author (Ana Silva, Bruno Souza) >>")
    out, offs = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs))
    info = f" /Info {len(objs)} 0 R" if title else ""
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R{info} >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


TITLE = "A Gentle Introduction to Photometric Redshifts"
LINHAS = [TITLE] + [f"Line {i} about galaxies and machine learning methods for redshift estimation." for i in range(60)]


@pytest.mark.parametrize("texto,esperado", [
    ("Segue o paper: [paper.pdf](https://github.com/user-attachments/files/18470123/paper.pdf)",
     ("pdf", "https://github.com/user-attachments/files/18470123/paper.pdf")),
    ("https://github.com/user-attachments/files/18470123/paper.pdf.", ("pdf", "https://github.com/user-attachments/files/18470123/paper.pdf")),
    ("https://example.org/papers/x.pdf", ("pdf", "https://example.org/papers/x.pdf")),
    ("https://arxiv.org/abs/2412.01234v2", ("arxiv", "2412.01234v2")),
    ("https://arxiv.org/pdf/2412.01234", ("arxiv", "2412.01234")),
    ("### Paper\n\n2412.01234\n", ("arxiv", "2412.01234")),
    ("arXiv:astro-ph/0601001", ("arxiv", "astro-ph/0601001")),
])
def test_achar_fonte(texto, esperado):
    f = avulso.achar_fonte(texto)
    assert (f.tipo, f.valor) == esperado


def test_achar_fonte_sem_nada():
    with pytest.raises(ValueError):
        avulso.achar_fonte("quero analisar um paper, versão 3.12 do python")


def test_paper_de_pdf_usa_metadados_ou_primeira_linha():
    from astro_digest.fulltext import pdf_to_text
    com = make_pdf(LINHAS, TITLE)
    p = avulso.paper_de_pdf(com, "https://x/p.pdf", pdf_to_text(com))
    assert p.title == TITLE and p.authors == ["Ana Silva", "Bruno Souza"] and p.arxiv_id.startswith("pdf-")
    sem = make_pdf(LINHAS)
    assert avulso.paper_de_pdf(sem, "u", pdf_to_text(sem)).title == TITLE
    assert avulso.paper_de_pdf(sem, "u", pdf_to_text(sem), titulo="Outro").title == "Outro"


def test_baixar_tenta_token_em_anexo_do_github():
    ok = mock.Mock(status_code=200, content=b"%PDF-1.4 ...")
    negado = mock.Mock(status_code=404)
    with mock.patch("requests.get", side_effect=[negado, ok]) as get:
        assert avulso.baixar("https://github.com/user-attachments/files/1/p.pdf", token="t").startswith(b"%PDF")
    assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer t"
    with mock.patch("requests.get", return_value=mock.Mock(status_code=200, content=b"<html>")):
        with pytest.raises(ValueError, match="não devolveu um PDF"):
            avulso.baixar("https://example.org/x.pdf")


def test_cli_paper_pdf_offline_site_email_e_fora_da_selecao(tmp_path):
    db = str(tmp_path / "t.db")
    pdf = tmp_path / "p.pdf"
    pdf.write_bytes(make_pdf(LINHAS, TITLE))
    out = tmp_path / "r.json"
    assert main(["--db", db, "paper", "--pdf", str(pdf), "--ref", "https://github.com/o/r/issues/7",
                 "--offline", "--out-json", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["ok"] and r["id"].startswith("pdf-") and r["pagina"].endswith(f"/avulsos/{r['id']}.html")
    assert "Basta o panorama" in r["comentario"] and "Análise completa no site" in r["comentario"]
    with PaperStore(db) as store:
        item = store.on_demand(r["id"])[0]
        assert item["analysis"] and item["translation_en"] and item["request_ref"].endswith("/7")
        assert store.candidates() == []  # avulso não entra na seleção diária
    # rodar de novo não refaz a análise
    assert main(["--db", db, "paper", "--pdf", str(pdf), "--offline"]) == 0

    email = tmp_path / "e.html"
    assert main(["--db", db, "digest", "--paper", r["id"], "--out", str(email)]) == 0
    html = email.read_text()
    assert "Paper avulso que você pediu" in html and "Basta o panorama" in html and "arxiv.org/html" not in html

    site = tmp_path / "site"
    assert main(["--db", db, "site", "--out", str(site)]) == 0
    page = (site / "avulsos" / f"{r['id']}.html").read_text()
    assert TITLE in page and "avulso" in page
    assert (site / "en" / "avulsos" / f"{r['id']}.html").exists()
    assert f"avulsos/{r['id']}.html" in (site / "arquivo.html").read_text()


def test_cli_paper_sem_fonte_falha_com_json(tmp_path):
    out = tmp_path / "r.json"
    corpo = tmp_path / "issue.md"
    corpo.write_text("esqueci de anexar")
    assert main(["--db", str(tmp_path / "t.db"), "paper", "--from-file", str(corpo), "--offline",
                 "--out-json", str(out)]) == 1
    assert json.loads(out.read_text())["ok"] is False


def test_site_tem_pagina_enviar_nos_dois_idiomas(tmp_path):
    db = str(tmp_path / "t.db")
    PaperStore(db).close()
    site = tmp_path / "site"
    assert main(["--db", db, "site", "--out", str(site)]) == 0
    pt = (site / "enviar.html").read_text()
    assert "Arraste o PDF aqui" in pt and "analisar-paper.yml" in pt and '"branch": "entrada"' in pt
    assert "github_pat_" in pt and "ghp_" not in pt  # nenhum token no HTML, só o placeholder
    assert "Drop the PDF here" in (site / "en" / "enviar.html").read_text()
    assert "enviar.html" in (site / "index.html").read_text()  # link no menu
