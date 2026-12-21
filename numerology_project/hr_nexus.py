"""Genesis HR's curated Nexus graph. Nodes cannot point to code or filesystem paths."""
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from flask import abort, render_template, request


@dataclass(frozen=True)
class Node:
    label: str
    purpose: str
    x: int
    y: int
    parents: tuple[str, ...] = ()
    protocol: str | None = None
    archived: bool = False


NODES = MappingProxyType({
    "core": Node("Ядро HR", "Отсюда начинается расчёт. Ни один узел не получает доступ к базе или админке.",
                 50, 15),
    "matrix": Node("Психоматрица", "Строит таблицу частот цифр по историческому алгоритму v8.2.",
                   20, 38, ("core",), "matrix"),
    "archetype": Node("Архетип", "Показывает архивную трактовку числа всей даты.",
                      50, 38, ("core",), "archetype"),
    "pair": Node("Аркан пары", "Показывает символический аркан по двум дням рождения. Без процента совместимости.",
                 80, 38, ("core",), "pair"),
    "pdf": Node("PDF-отчёт", "Объединяет результаты в скачиваемый отчёт.",
                50, 63, ("matrix", "archetype", "pair"), "pdf"),
    "profile": Node("Личный терминал", "Архивный Nexus v8.5. Личный кабинет и история пока не подключены.",
                    20, 84, ("matrix",), archived=True),
    "admin": Node("Forge / админка", "Редактор и запуск пользовательских модулей выключены. Этот узел только обозначает архивную часть.",
                  80, 84, ("pair",), archived=True),
})


def register_nexus(app, make_report, make_pdf, notice):
    def run(protocol):
        report = make_report(date(2020, 10, 1), date(2000, 10, 8) if protocol == "pair" else None)
        if protocol == "matrix":
            matrix = report["matrix"]
            expected = ("11", "22", "", "44", "", "66", "", "", "")
            actual = tuple(matrix[str(i)] for i in range(1, 10))
            return actual == expected, " / ".join(value or "—" for value in actual)
        if protocol == "archetype":
            return report["number"] == "6", f"Архетип: {report['number']}"
        if protocol == "pair":
            return report["pair"] == 9, f"Аркан пары: {report['pair']}"
        if protocol == "pdf":
            with make_pdf(report) as pdf:
                data = pdf.read()
            return data.startswith(b"%PDF-") and len(data) > 1000, f"PDF: {len(data)} байт"
        raise ValueError("No registered protocol")

    def show(selected=None):
        if selected is None:
            selected = "core"
        if selected not in NODES:
            abort(404)
        node = NODES[selected]
        outcome = None
        status = 200
        if request.method == "POST":
            if not node.protocol or node.archived:
                abort(405)
            ok, detail = run(node.protocol)
            outcome = {"ok": ok, "detail": detail}
            status = 200 if ok else 500
        return render_template(
            "hr_nexus.html", nodes=NODES, selected=selected, node=node, outcome=outcome,
            notice=notice, edges=[
                (source, dest, NODES[source], child)
                for dest, child in NODES.items() for source in child.parents
            ],
        ), status

    app.add_url_rule("/nexus", "hr_nexus", show)
    app.add_url_rule("/nexus/<selected>", "hr_nexus_node", show, methods=["GET", "POST"])
