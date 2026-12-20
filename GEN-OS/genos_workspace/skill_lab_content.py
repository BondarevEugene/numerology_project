"""Two editorial modules; illustrations are original, simplified teaching examples."""

from dataclasses import dataclass
from typing import Literal

Copy = tuple[str, str, str]


@dataclass(frozen=True)
class Drill:
    title: Copy
    prompt: Copy
    graphic: Literal["trace", "compare", "circuit", "break"]
    description: Copy
    options: tuple[Copy, ...]
    correct: int
    feedback: Copy


@dataclass(frozen=True)
class Module:
    field: Copy
    title: Copy
    outcome: Copy
    method: Copy
    example: Copy
    publisher: str
    source: str
    drills: tuple[Drill, ...]


MODULES = {
    "neuro-trace": Module(
        ("Нейробиология", "Нейробіологія", "Neuroscience"),
        ("Прочитать график потенциала действия", "Прочитати графік потенціалу дії", "Read an action potential trace"),
        ("Различить фазы по форме кривой и сравнить два учебных графика.",
         "Розрізнити фази за формою кривої та порівняти два навчальні графіки.",
         "Identify phases from the curve and compare two practice traces."),
        ("Веди взгляд слева направо. Сравни направление изменения напряжения с уровнем покоя.",
         "Веди погляд зліва направо. Порівняй напрям зміни напруги з рівнем спокою.",
         "Read left to right. Compare the direction of voltage change with the resting level."),
        ("На обычной схеме быстрый подъём к пику — деполяризация, спад от пика — реполяризация.",
         "На типовій схемі швидке зростання до піка — деполяризація, спад від піка — реполяризація.",
         "On a typical trace, the steep rise to the peak is depolarization; the fall is repolarization."),
        "OpenStax",
        "https://openstax.org/books/anatomy-and-physiology-2e/pages/12-4-the-action-potential",
        (
            Drill(
                ("Распознать фазу", "Розпізнати фазу", "Identify the phase"),
                ("Как называется отрезок B и что на нём происходит?",
                 "Як називається відрізок B і що на ньому відбувається?",
                 "What is segment B called, and what happens there?"),
                "trace",
                ("A: быстрый подъём к пику. B: спад от пика. C: кривая ниже уровня покоя.",
                 "A: швидке зростання до піка. B: спад від піка. C: крива нижче рівня спокою.",
                 "A: steep rise to the peak. B: fall from the peak. C: the trace dips below rest."),
                (
                    ("Деполяризация: потенциал растёт к пику.", "Деполяризація: потенціал зростає до піка.",
                     "Depolarization: the potential rises toward the peak."),
                    ("Реполяризация: потенциал снижается от пика к уровню покоя.",
                     "Реполяризація: потенціал знижується від піка до рівня спокою.",
                     "Repolarization: the potential falls from the peak toward rest."),
                    ("Гиперполяризация: потенциал уже ниже уровня покоя.",
                     "Гіперполяризація: потенціал уже нижчий за рівень спокою.",
                     "Hyperpolarization: the potential is already below rest."),
                ), 1,
                ("Ищи направление движения сразу после пика. Падение от пика и участок ниже уровня покоя — разные фазы.",
                 "Зверни увагу на напрям руху одразу після піка. Спад від піка й ділянка нижче рівня спокою — різні фази.",
                 "Look immediately after the peak. The fall from the peak and the dip below rest are different phases."),
            ),
            Drill(
                ("Сравнить два графика", "Порівняти два графіки", "Compare two traces"),
                ("На какой кривой потенциал сильнее опускается ниже уровня покоя после спада?",
                 "На якій кривій потенціал сильніше опускається нижче рівня спокою після спаду?",
                 "Which trace dips farther below the resting level after the fall?"),
                "compare",
                ("У кривых I и II общий пунктирный уровень покоя. После пика минимум II показан ниже минимума I.",
                 "Криві I та II мають спільний пунктирний рівень спокою. Після піка мінімум II показано нижче за мінімум I.",
                 "Traces I and II share the dashed resting line. After the peak, the trough of II is lower than that of I."),
                (
                    ("На I: её пик выше.", "На I: її пік вищий.", "I, because its peak is higher."),
                    ("На обеих одинаково: начало совпадает.", "На обох однаково: початок збігається.",
                     "Both equally, because they start at the same level."),
                    ("На II: её минимум дальше от линии покоя.", "На II: її мінімум далі від лінії спокою.",
                     "II, because its trough is farther below the resting line."),
                ), 2,
                ("Сравни нижние точки после пиков, а не высоту самих пиков.",
                 "Порівняй нижні точки після піків, а не висоту самих піків.",
                 "Compare the troughs after the peaks, not the height of the peaks."),
            ),
        ),
    ),
    "auto-wiring": Module(
        ("Автомеханика", "Автомеханіка", "Automotive mechanics"),
        ("Прочитать электросхему лампы", "Прочитати електросхему лампи", "Read a lamp wiring diagram"),
        ("Найти защиту и путь возврата тока, затем распознать обрыв на учебной схеме.",
         "Знайти захист і шлях повернення струму, а потім розпізнати обрив на навчальній схемі.",
         "Find the protection and return path, then identify an open circuit in a practice diagram."),
        ("Проследи путь от плюса источника через защиту, выключатель и нагрузку до возврата к минусу.",
         "Простеж шлях від плюса джерела через захист, вимикач і навантаження до повернення до мінуса.",
         "Trace from the positive terminal through protection, switch and load, then back to the negative terminal."),
        ("В простой цепи лампа — нагрузка; предохранитель защищает цепь, а масса служит частью обратного пути.",
         "У простому колі лампа — навантаження; запобіжник захищає коло, а маса є частиною зворотного шляху.",
         "In a simple circuit, the lamp is the load; the fuse protects the circuit and chassis ground forms part of the return path."),
        "Fluke",
        "https://www.fluke.com/en-us/learn/blog/automotive/electrical-automotive-troubleshooting",
        (
            Drill(
                ("Проследить цепь", "Простежити коло", "Trace the circuit"),
                ("Что отмечено A и B? Выбери правильную пару.",
                 "Що позначено A і B? Обери правильну пару.",
                 "What do A and B mark? Pick the correct pair."),
                "circuit",
                ("A: прямоугольник с линией внутри на питающей ветви. B: знак из трёх убывающих линий на возврате.",
                 "A: прямокутник з лінією всередині на гілці живлення. B: знак із трьох спадних ліній на зворотному шляху.",
                 "A: a rectangle with a line inside on the supply side. B: three successively shorter lines on the return side."),
                (
                    ("A — предохранитель; B — масса.", "A — запобіжник; B — маса.",
                     "A is the fuse; B is chassis ground."),
                    ("A — лампа; B — выключатель.", "A — лампа; B — вимикач.", "A is the lamp; B is the switch."),
                    ("A — выключатель; B — предохранитель.", "A — вимикач; B — запобіжник.",
                     "A is the switch; B is the fuse."),
                ), 0,
                ("Начни от плюса: защита стоит до выключателя, а масса находится на обратном пути от лампы.",
                 "Почни від плюса: захист стоїть до вимикача, а маса — на зворотному шляху від лампи.",
                 "Start at the positive terminal: protection comes before the switch, and ground is on the lamp’s return path."),
            ),
            Drill(
                ("Найти обрыв", "Знайти обрив", "Find the open circuit"),
                ("Выключатель замкнут. После какого элемента на схеме цепь разомкнута?",
                 "Вимикач замкнений. Після якого елемента на схемі коло розімкнене?",
                 "The switch is closed. After which component is the circuit open in this diagram?"),
                "break",
                ("Сверху линия непрерывна до лампы. На нижнем участке от лампы к точке массы нарисован разрыв.",
                 "Зверху лінія неперервна до лампи. Унизу на шляху від лампи до точки маси намальовано розрив.",
                 "The upper line is continuous to the lamp. The lower line from the lamp toward ground has a visible gap."),
                (
                    ("После предохранителя, до выключателя.", "Після запобіжника, до вимикача.",
                     "After the fuse, before the switch."),
                    ("После лампы, на пути к массе.", "Після лампи, на шляху до маси.",
                     "After the lamp, on the return to ground."),
                    ("После выключателя, до лампы.", "Після вимикача, до лампи.",
                     "After the switch, before the lamp."),
                ), 1,
                ("Проследи обратный путь от лампы к массе и найди, где прерывается линия.",
                 "Простеж зворотний шлях від лампи до маси й знайди, де переривається лінія.",
                 "Follow the return path from the lamp to ground and look for the gap."),
            ),
        ),
    ),
}
