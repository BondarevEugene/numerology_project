"""Localized PDF furniture is deterministic and separates editorial text."""
from numerology_bot.report_locale import LABELS, translate


def test_russian_and_unknown_strings_are_exact_identity():
    text = "Непереведений авторський текст · 12,34% · 1994–2003"
    for locale in ("ru", "invalid", "en", "uk"):
        assert translate(text, locale) == text
    for literal in LABELS:
        assert translate(literal, "ru") == literal


def test_headers_and_static_furniture():
    assert translate("ЧИСЛО 08  ·  ЖИЗНЕННЫЕ ПРОЯВЛЕНИЯ", "en") == "NUMBER 08  ·  LIFE EXPRESSIONS"
    assert translate("ЧИСЛО 01  ·  СОЦИАЛЬНЫЙ ПОРТРЕТ", "uk") == "ЧИСЛО 01  ·  СОЦІАЛЬНИЙ ПОРТРЕТ"
    assert translate("ЧИСЛО 09  ·  ЛИЧНЫЕ ЗАМЕТКИ", "en") == "NUMBER 09  ·  PERSONAL NOTES"
    assert translate("ЧИСЛО 08 · LIFE EXPRESSIONS", "en") == "NUMBER 08 · LIFE EXPRESSIONS"
    assert translate("Психоматрица · количество цифр", "uk") == "Психоматриця · кількість цифр"
    assert translate("Число сознания 8", "en") == "Consciousness number 8"
    assert translate("СИТУАЦИЯ 03", "uk") == "СИТУАЦІЯ 03"
    assert translate("Личная практика", "en") == "Personal practice"


def test_numeric_dynamic_formats_and_date_are_not_changed():
    assert translate("17.02.2000 · День рождения · ПРИМЕР", "en") == "17.02.2000 · Birth day · EXAMPLE"
    assert translate("17.02.2000 · День рождения", "uk") == "17.02.2000 · День народження"
    assert translate("Расчёт: 17 → 1 + 7 = 8", "en") == "Calculation: 17 → 1 + 7 = 8"
    assert translate("Рабочие числа: 12 · 3 · -2 · 2", "uk") == "Робочі числа: 12 · 3 · -2 · 2"
    assert translate("Рабочие числа: 12 / 3 / 0 / 0", "en") == "Working numbers: 12 / 3 / 0 / 0"
    assert translate("Рабочие числа: ", "en") == "Working numbers: "
    for val in ("18,90%", "17", "×2", "01/22", "8 ×2  ·  Some title", "8 · Some label"):
        assert translate(val, "en") == val


def test_birth_stats_and_source_and_bar_annotation():
    value = (
        "39 722 137 зарегистрированных рождений в США, 1994–2003. Доля числа 8: "
        "12,34%. Это частота рождения, а не распространённость черт характера."
    )
    assert translate(value, "en") == (
        "39 722 137 registered births in the US, 1994–2003. Share of number 8: "
        "12,34%. This is birth frequency, not prevalence of personality traits."
    )
    assert translate(value, "uk") == (
        "39 722 137 зареєстрованих народжень у США, 1994–2003. Частка числа 8: "
        "12,34%. Це частота народжень, а не поширеність рис характеру."
    )
    assert translate("Источник ↗ ВОЗ · социальные связи", "en") == "Source ↗ WHO · social connection"
    assert translate("Источник ↗ a catalog title", "uk") == "Джерело ↗ a catalog title"
    assert translate("Already translated. Полосы масштабированы к максимальной частоте.", "en") == (
        "Already translated. The bars are scaled to the highest frequency."
    )


def test_anchored_prefixes_only_and_editorial_body_untouched():
    body = "Це незмінний текст з каталогу."
    assert translate(f"Контрпример: {body}", "uk") == f"Контрприклад: {body}"
    assert translate(f"Триггер: {body}", "en") == f"Trigger: {body}"
    assert translate(f"Последствия: {body}", "en") == f"Consequences: {body}"
    assert translate(f"Альтернатива: {body}", "en") == f"Alternative: {body}"
    assert translate(f"Текст с Триггер: {body}", "uk") == f"Текст с Триггер: {body}"
    assert translate("ЧИСЛО 03  ·  НЕИЗВЕСТНАЯ ГЛАВА", "en") == "ЧИСЛО 03  ·  НЕИЗВЕСТНАЯ ГЛАВА"
    assert translate("Число сознания 88", "en") == "Число сознания 88"
    assert translate("Расчёт: редакционный текст", "uk") == "Расчёт: редакционный текст"
