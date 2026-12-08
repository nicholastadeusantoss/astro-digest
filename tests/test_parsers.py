from pathlib import Path

import pytest

from astro_digest.models import split_arxiv_id
from astro_digest.parsers import parse_atom, parse_rss

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("oai:arXiv.org:2412.01234v2", ("2412.01234", 2)),
        ("https://arxiv.org/abs/2412.01234", ("2412.01234", 1)),
        ("http://arxiv.org/abs/astro-ph/0601001v1", ("astro-ph/0601001", 1)),
    ],
)
def test_split_arxiv_id(raw, expected):
    assert split_arxiv_id(raw) == expected


def test_parse_rss_extracts_fields():
    papers = parse_rss((FIXTURES / "rss_sample.xml").read_bytes())
    assert len(papers) == 3
    first = papers[0]
    assert first.arxiv_id == "2612.00001"
    assert first.version == 1
    assert first.announce_type == "new"
    assert first.title == "A Toy Measurement of the Hubble Constant"
    assert first.authors == ["Ana Silva", "Bruno Souza", "Carla Lima"]
    assert first.abstract == "We present a synthetic example abstract spanning two lines."
    assert first.categories == ["astro-ph.CO", "astro-ph.GA"]
    assert first.link == "https://arxiv.org/abs/2612.00001"
    assert [p.announce_type for p in papers] == ["new", "cross", "replace"]
    assert papers[2].authors == ["Eva Martins", "Fábio Costa"]
    assert papers[2].version == 3


def test_parse_atom_extracts_fields():
    papers, total = parse_atom((FIXTURES / "atom_sample.xml").read_bytes())
    assert total == 1
    p = papers[0]
    assert (p.arxiv_id, p.version) == ("2612.00001", 2)
    assert p.title == "A Toy Measurement of the Hubble Constant"
    assert p.abstract == "We present a synthetic example abstract."
    assert p.primary_category == "astro-ph.CO"
    assert p.pdf_url == "http://arxiv.org/pdf/2612.00001v2"
    assert p.authors == ["Ana Silva", "Bruno Souza"]
