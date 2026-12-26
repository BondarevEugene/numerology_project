"""Data fidelity and graphics across three private PDF editions."""
from datetime import date
from io import BytesIO

import pytest
from development_book import (
    THEMES,
    _checkin_calendar,
    _checkin_trends,
    _compatible_pair,
    _domain_wheel,
    _wheel_snapshot,
    render_book,
)
from numerology_bot.extended_pdf import _fonts
from pypdf import PdfReader
from reportlab.graphics.shapes import Circle, Polygon, String

START, END = date(2026,12,1), date(2026,12,24)
HISTORY=[
    {"completed":"2026-12-02","locale":"ru","version":"v1","score":[25,30,35,10,50]},
    {"completed":"2026-12-12","locale":"en","version":"v1","score":[50]*5},
    {"completed":"2026-12-15","locale":"ru","version":"v0","score":[10]*5},
    {"completed":"2026-12-24","locale":"ru","version":"v1","score":[30,31,34,12,45]},
]
ROWS=[
    {"day":"2026-12-02","domain":"relationships","value":9},
    {"day":"2026-12-24","domain":"clarity","value":8},
    {"day":"2026-12-24","domain":"rest","value":0},
]


def extract(pdf):
    assert pdf.startswith(b"%PDF")
    pages=PdfReader(BytesIO(pdf)).pages
    return len(pages),"\n".join(page.extract_text() for page in pages)


def test_radar_comparison_and_missing_spokes_geometry():
    _fonts()
    last,previous=_compatible_pair(HISTORY)
    assert last==HISTORY[-1] and previous==HISTORY[0]
    assert _compatible_pair(HISTORY[1:])[1] is None
    day,values=_wheel_snapshot(ROWS)
    assert day=="2026-12-24"
    assert values=={"clarity":8,"rest":0}
    pal=THEMES["folio"]
    wheel=_domain_wheel(values,pal)
    circles=[shape for shape in wheel.contents if isinstance(shape,Circle)]
    assert len(circles)==2
    assert any((point.cx,point.cy)==(119,126) for point in circles)
    assert not any(isinstance(shape,Polygon) and shape.fillColor==pal.RADAR_FILL for shape in wheel.contents)
    heatmap=_checkin_calendar(ROWS,START,day,pal)
    assert sum(isinstance(shape,String) and shape.text=="0" for shape in heatmap.contents)==1
    trends=_checkin_trends(ROWS,START,END,pal)
    assert sum(isinstance(shape,Circle) for shape in trends.contents)==len(ROWS)


@pytest.mark.parametrize("theme", list(THEMES))
def test_all_editions_keep_actual_values_and_sections(theme):
    data={
        "profile":(HISTORY,None),
        "checkins":ROWS,
        "experiments":[{"domain":"rest","planned_day":"2026-12-20","step":"Пауза перед решением",
                        "status":"tried","observation":"Моё наблюдение"}],
        "decisions":[{"day":"2026-12-21","decision":"Моя собственная запись"}]
    }
    pages,text=extract(render_book(data,START,END,theme=theme))
    assert pages>=6
    assert THEMES[theme].label in text
    assert "Предыдущая сопоставимая: 02.12.2026" in text
    assert "Сопоставимые записи: 2" in text
    assert "измерено 2/8 сфер" in text and "0/10" in text
    assert "Динамика восьми сфер" in text and "Календарь наблюдений" in text
    assert "Моя собственная запись" in text and "Пауза перед решением" in text
    assert "ДЕМО" not in text
    _,selective=extract(render_book({"checkins":ROWS},START,END,theme=theme))
    assert "Моя собственная запись" not in selective
    assert "Мой психологический профиль" not in selective


@pytest.mark.parametrize("theme", list(THEMES))
def test_empty_and_multiline_records(theme):
    pages,text=extract(render_book({"profile":([],None),"checkins":[],"experiments":[],"decisions":[]},
                                   START,END,theme=theme))
    assert pages>=5
    assert "Нет завершённых измерений" in text and "Нет отметок" in text
    assert "Нет экспериментов" in text and "Нет сохранённых выводов" in text
    notes="Длинная строка наблюдения.\n"*25+"ФИНАЛЬНАЯ МЕТКА"
    _,text=extract(render_book({"decisions":[{"day":"2026-12-21","decision":notes}]},
                               START,END,theme=theme,sample=True))
    assert "ФИНАЛЬНАЯ МЕТКА" in text and "ДЕМО" in text
