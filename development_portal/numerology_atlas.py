"""Read-only cultural atlas. The historic project texts remain unmodified.

No birth dates, predictions, profiles or external requests are used. The Lo Shu
is a mathematical exhibit, not an alternative method of personality testing.
"""
from __future__ import annotations

LO_SHU = ((4, 9, 2), (3, 5, 7), (8, 1, 6))
DIGITS = tuple(range(1, 10))
LO_SHU_SOURCE = "https://old.maa.org/press/periodicals/convergence/the-magic-squares-of-manuel-moschopoulos-magic-squares-before-moschopoulos"
LO_SHU_AUTHOR_COPY = "https://www.researchgate.net/publication/289254674_The_Magic_Squares_of_Manuel_Moschopoulos_A_Translation"
LO_SHU_CONTEXT = "https://old.maa.org/press/maa-reviews/legacy-of-the-luoshu-the-mystical-mathematical-meaning-of-the-magic-square-of-order-three"
TAROT_SOURCE = "https://www.metmuseum.org/perspectives/tarot-2"
TAROT_EXHIBITION = "https://www.metmuseum.org/exhibitions/listings/2016/world-in-play/exhibition-galleries"

# Accession records independently verified on the official museum catalogue.
# These are object links, not a licence to reproduce any image.
MUSEUM_OBJECTS = (
    ("Le Bateleur", "981620", "26.79.22(1)", "Жан Дода: атрибуция или работа по его образцу", "после 1701–1732"),
    ("La Papesse (La Pances)", "979675", "26.79.22(2)", "Жан Дода: атрибуция или работа по его образцу", "после 1701–1732"),
    ("L’Impératrice", "979648", "26.79.22(3)", "Жан Дода: атрибуция или работа по его образцу", "после 1701–1732"),
    ("L’Empereur", "979117", "26.79.21(4)", "По образцу Никола Конвера", "начало XIX века"),
    ("Le Pape", "979670", "26.79.22(5)", "Жан Дода: атрибуция или работа по его образцу", "после 1701–1732"),
    ("L’Amoureux", "978999", "26.79.21(6)", "По образцу Никола Конвера", "начало XIX века"),
    ("Le Chariot", "979075", "26.79.21(7)", "По образцу Никола Конвера", "начало XIX века"),
    ("La Force", "979152", "26.79.21(11)", "По образцу Никола Конвера", "начало XIX века"),
    ("L’Ermite", "979650", "26.79.22(8)", "Жан Дода: атрибуция или работа по его образцу", "после 1701–1732"),
)
# Abstract, locally rendered exhibit marks, not reproductions of Tarot cards.
MARKS = ("✧", "☾", "✿", "◇", "✳", "∞", "✦", "≋", "☉")


def number_entries():
    # Only called inside the integrated Numerology suite, where the legacy
    # content modules are on sys.path. Neither file is edited or duplicated.
    from content import ARCHETYPE_EXTRAS as CONTENT_EXTRAS
    from content import ARCHETYPES
    from data import ARCHETYPE_EXTRAS as DATA_EXTRAS
    from data import PIF_DECODE

    entries = []
    for number in DIGITS:
        key = str(number)
        archive = ARCHETYPES[key]
        content = CONTENT_EXTRAS[key]
        data = DATA_EXTRAS[key]
        museum_title, object_id, accession, author, date = MUSEUM_OBJECTS[number - 1]
        entries.append(
            {
                "number": number,
                "title": archive["title"],
                "short_desc": archive["short_desc"],
                "full_text": archive["full_text"],
                "content_planet": content["planet"],
                "content_element": content["element"],
                "data_planet": data["planet"],
                "data_element": data["element"],
                "arcane": data["arcane"],
                "matrix_term": PIF_DECODE[key],
                "mark": MARKS[number - 1],
                "museum_title": museum_title,
                "museum_url": f"https://www.metmuseum.org/art/collection/search/{object_id}",
                "accession": accession,
                "museum_author": author,
                "museum_date": date,
            }
        )
    return entries


def lo_shu_lines(square=LO_SHU):
    """All eight rows/columns/diagonals, no divinatory or date formula."""
    coordinates = [
        ("r1", "Строка 1", ((0, 0), (0, 1), (0, 2))),
        ("r2", "Строка 2", ((1, 0), (1, 1), (1, 2))),
        ("r3", "Строка 3", ((2, 0), (2, 1), (2, 2))),
        ("c1", "Столбец 1", ((0, 0), (1, 0), (2, 0))),
        ("c2", "Столбец 2", ((0, 1), (1, 1), (2, 1))),
        ("c3", "Столбец 3", ((0, 2), (1, 2), (2, 2))),
        ("d1", "Диагональ ↘", ((0, 0), (1, 1), (2, 2))),
        ("d2", "Диагональ ↙", ((0, 2), (1, 1), (2, 0))),
    ]
    return [
        {
            "id": key,
            "title": title,
            "indices": tuple(r * 3 + c for r, c in positions),
            "values": tuple(square[r][c] for r, c in positions),
            "total": sum(square[r][c] for r, c in positions),
        }
        for key, title, positions in coordinates
    ]


def register(app, db):
    """Register GET-only public exhibits; there is deliberately no DB access."""
    from flask import abort, render_template

    del db

    def render(view, **context):
        if not app.config.get("SUITE_ENABLED"):
            abort(404)
        return render_template(
            "numerology_atlas.html",
            view=view,
            entries=number_entries(),
            lo_shu_source=LO_SHU_SOURCE,
            lo_shu_context=LO_SHU_CONTEXT,
            lo_shu_author_copy=LO_SHU_AUTHOR_COPY,
            tarot_source=TAROT_SOURCE,
            tarot_exhibition=TAROT_EXHIBITION,
            **context,
        )

    @app.get("/atlas")
    def numerology_atlas():
        return render("numbers")

    @app.get("/atlas/numbers/<int:number>")
    def numerology_atlas_number(number):
        if number not in DIGITS:
            abort(404)
        # Keep this catalogue selection distinct from a calculated result.
        return render("number", number=number)

    @app.get("/atlas/lo-shu")
    def numerology_lo_shu():
        return render("lo-shu", square=LO_SHU, lines=lo_shu_lines())

    @app.get("/atlas/arcana")
    def numerology_arcana():
        return render("arcana")
