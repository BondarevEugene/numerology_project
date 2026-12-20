from datetime import date
from io import BytesIO

import pytest
from pypdf import PdfReader

from numerology_bot import cta
from numerology_bot.engine import calculate, parse_birth_date
from numerology_bot.i18n import ui
from numerology_bot.observations import LABELS
from numerology_bot.pdf_report import render_pdf
from numerology_bot.report import details, summary


@pytest.mark.parametrize(("value", "working", "counts", "number"), [
    (date(1992, 9, 14), (35, 8, 33, 6), (2, 1, 3, 1, 1, 1, 0, 1, 3), 5),
    (date(2000, 1, 1), (4, 4, 2, 2), (2, 3, 0, 2, 0, 0, 0, 0, 0), 1),
    (date(2000, 12, 31), (9, 9, 3, 3), (2, 2, 3, 0, 0, 0, 0, 0, 2), 4),
])
def test_workspace_formula_parity(value, working, counts, number):
    profile = calculate(value)
    assert profile.working_numbers == working
    assert profile.counts == counts
    assert profile.archetype == number
    assert profile.line(1, 4, 7) == sum(counts[n] for n in [0, 3, 6])


@pytest.mark.parametrize("value", ["29.02.1900", "31.04.2000", "2000-04-30", "1.1.1899", "1.1.2027", "garbage"])
def test_rejects_invalid_and_future_dates(value):
    with pytest.raises(ValueError):
        parse_birth_date(value, today=date(2026, 12, 19))


def test_valid_leap_date():
    assert parse_birth_date(" 29/2/2000 ", today=date(2026, 12, 19)) == date(2000, 2, 29)


@pytest.mark.parametrize("lang", ["uk", "ru", "en"])
def test_pdf_has_four_localized_pages_and_answers_are_separate(lang):
    person = calculate(date(1992, 9, 14))
    url = "https://portal.example/route?campaign=pilot"
    raw = render_pdf(person, lang, (4, 2, 3), portal_url=url)
    pdf = PdfReader(BytesIO(raw))
    assert len(pdf.pages) == 4
    cover, reflection, _cycle_page, content = (page.extract_text() for page in pdf.pages)
    assert ui(lang, "planning") in reflection and ui(lang, "expression") in reflection
    assert "14 → 1 + 4 = 5" in cover
    [annotation] = pdf.pages[-1]["/Annots"]
    assert annotation.get_object()["/A"]["/URI"] == url
    assert cta.BUTTON[lang] in content
    assert ui(lang, "portrait").split()[0] in cover
    assert ui(lang, "square").upper() in content
    assert LABELS[lang]["pdf"] in content and "4 / 5" in content
    assert ui(lang, "notice") in cover
    empty = PdfReader(BytesIO(render_pdf(person, lang))).pages[-1].extract_text()
    assert "4 / 5" not in empty and LABELS[lang]["none"].split()[0] in empty
    assert ui(lang, "notice") in summary(person, lang) and ui(lang, "practice") in details(person, lang)

@pytest.mark.parametrize("url", [None, "http://portal.example", "javascript:alert(1)", "https://me@portal.example"])
def test_unconfigured_or_unsafe_portal_has_no_link_annotation(url):
    pdf = PdfReader(BytesIO(render_pdf(calculate(date(1992, 9, 14)), "ru", portal_url=url)))
    assert "/Annots" not in pdf.pages[-1]
    assert cta.OFFLINE["ru"].split()[0] in pdf.pages[-1].extract_text()



def test_archetype_depends_only_on_day_even_when_matrix_differs():
    first, second = map(calculate, (date(2001, 2, 17), date(1970, 8, 17)))
    assert first.archetype == second.archetype == 8
    assert first.working_numbers != second.working_numbers
    assert calculate(date(2000, 2, 29)).archetype == 2
