"""Deterministic symbolic reading for the client's own cabinet, version 1."""
from utils import calculate_full_matrix_logic, sum_digits

VERSION = "cabinet_v1"
THEMES = {
    1: ("Инициатива", "Где небольшой первый шаг поможет сдвинуть дело с места?"),
    2: ("Сотрудничество", "С кем стоит сверить ожидания, прежде чем браться за задачу?"),
    3: ("Любопытство", "Какой вопрос стоит задать, чтобы посмотреть на задачу иначе?"),
    4: ("Порядок", "Какую повторяющуюся задачу можно упростить одним ясным правилом?"),
    5: ("Гибкость", "Какой запасной вариант ты попробуешь, если первый не сработает?"),
    6: ("Забота", "Какую помощь можно предложить, не решая за другого человека?"),
    7: ("Наблюдение", "Что изменится, если сначала собрать факты, а потом сделать вывод?"),
    8: ("Ресурсы", "Что стоит перераспределить на этой неделе: время, деньги или ответственность?"),
    9: ("Завершение", "Что из начатого стоит закончить, а что пора осознанно отпустить?"),
}


def calculate(birth):
    number = sum_digits(birth.day)
    theme, prompt = THEMES[number]
    matrix, *_ = calculate_full_matrix_logic(birth.day, birth.month, birth.year)
    return {
        "birth": birth.strftime("%d.%m.%Y"),
        "day": birth.day,
        "number": number,
        "theme": theme,
        "prompt": prompt,
        "matrix": tuple((i, matrix[str(i)].replace("-", "—")) for i in range(1, 10)),
    }
