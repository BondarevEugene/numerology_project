from datetime import date
from io import BytesIO

import pytest
from pypdf import PdfReader

from numerology_bot.engine import calculate, parse_birth_date
from numerology_bot.i18n import ui
from numerology_bot.observations import LABELS
from numerology_bot.pdf_report import render_pdf
from numerology_bot.report import details, summary


@pytest.mark.parametrize(("value", "working", "counts", "number"), [
    (date(1992, 9, 14), (35, 8, 33, 6), (2, 1, 3, 1, 1, 1, 0, 1, 3), 8),
    (date(2000, 1, 1), (4, 4, 2, 2), (2, 3, 0, 2, 0, 0, 0, 0, 0), 4),
    (date(2000, 12, 31), (9, 9, 3, 3), (2, 2, 3, 0, 0, 0, 0, 0, 2), 9),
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
def test_pdf_has_two_localized_pages_and_answers_are_separate(lang):
    person = calculate(date(1992, 9, 14))
    raw = render_pdf(person, lang, (4, 2, 3))
    pdf = PdfReader(BytesIO(raw))
    assert len(pdf.pages) == 2
    cover, content = (page.extract_text() for page in pdf.pages)
    assert ui(lang, "portrait").split()[0] in cover
    assert ui(lang, "square") in content
    assert LABELS[lang]["pdf"] in content and "4 / 5" in content
    assert ui(lang, "notice") in cover
    empty = PdfReader(BytesIO(render_pdf(person, lang))).pages[1].extract_text()
    assert "4 / 5" not in empty and LABELS[lang]["none"].split()[0] in empty
    assert ui(lang, "notice") in summary(person, lang) and ui(lang, "practice") in details(person, lang)
