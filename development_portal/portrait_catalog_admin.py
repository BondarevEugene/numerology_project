"""Reviewable, private editorial drafts; never writes to the published catalog."""
from __future__ import annotations

import asyncio
import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from unicodedata import category

from flask import Response, abort, g, redirect, render_template, request, url_for
from numerology_bot.knowledge_store import CASE_TITLES, MATRIX_KEYS, _valid_rows
from numerology_bot.pair_depth import validate as validate_pair_depth
from numerology_bot.personality_v2 import KEYS
from numerology_bot.portrait_patterns import LINE_DIGITS
from numerology_bot.portrait_patterns import validate as validate_patterns
from numerology_bot.social_knowledge import validate_rows as validate_social

GROUPS = {
    "knowledge": ("Углублённые трактовки", tuple(map(str, range(1, 10)))),
    "social": ("Биографии и социальный портрет", tuple(map(str, range(1, 10)))),
    "days": ("Дни рождения", tuple(map(str, range(1, 32)))),
    "lines": ("Линии психоматрицы", tuple(LINE_DIGITS)),
    "roles": ("Роли и выход из минуса", tuple(map(str, range(1, 10)))),
    "pairs": ("Парные портреты", tuple(f"{a}-{b}" for a in range(1, 10) for b in range(a, 10))),
    "pair_depth": ("Парные портреты · примеры и вопросы", tuple(f"{a}-{b}" for a in range(1, 10) for b in range(a, 10))),
}
SOCIAL_LABELS = {
    "social": "Социальная роль",
    "plus": "Проявление в плюсе",
    "minus": "Проявление в минусе",
    "family_find": "Поиск взаимности",
    "family_build": "Совместная жизнь",
}
PAIR_LABELS = {"title": "Название", "family": "Семья", "friendship": "Дружба",
               "work": "Работа", "conflict": "Конфликт", "agreement": "Договорённость"}
MATRIX_LABELS = {"title": "Название ячейки", "meaning": "Смысл", "empty": "Пустая ячейка",
                 "one": "Одна цифра", "two": "Две цифры", "many": "Много цифр"}
CHAPTERS = ("Внутреннее устройство", "Сила", "Тень", "Отношения",
            "Реализация", "Развитие", "Жизненная ситуация", "Рефлексия")

SCHEMA = """
CREATE TABLE IF NOT EXISTS portrait_catalog_draft (
 kind TEXT NOT NULL, item_key TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0),
 source_hash TEXT NOT NULL, content TEXT NOT NULL CHECK(json_valid(content)),
 updated_at TEXT NOT NULL, actor INTEGER NOT NULL,
 reviewed_revision INTEGER, reviewed_at TEXT,
 PRIMARY KEY(kind,item_key)
);
"""


@dataclass(frozen=True)
class Field:
    path: tuple
    label: str
    bound: int

    @property
    def name(self):
        return "field_" + "_".join(map(str, self.path))


def _field(key, label, bound, *prefix):
    return Field((*prefix, key), label, bound)


def fields_for(kind, row):
    if kind == "knowledge":
        fields = []
        for key, title in zip(KEYS, CHAPTERS, strict=True):
            fields += [_field("title", f"{title} — заголовок", 80, "base", "content", "sections", key),
                       _field("body", f"{title} — основной текст", 1500, "base", "content", "sections", key)]
        fields += [
            _field("title", "Название образа", 100, "base"),
            _field("theme", "Тема", 120, "base", "content"),
            _field("motto", "Девиз", 220, "base", "content"),
        ]
        for i, cycle in enumerate(row["base"]["content"]["cycle"]):
            fields.append(_field("label", f"Цикл {cycle['number']} — пояснение", 80,
                                 "base", "content", "cycle", i))
        for key, label in (("strength", "Сила"), ("shadow", "Тень"), ("growth", "Рост"),
                           ("example_helpful", "Помогающий пример"), ("example_excess", "Чрезмерность"),
                           ("example_action", "Действие")):
            fields.append(_field(key, f"Графический акцент — {label}", 100,
                                 "base", "content", "visual"))
        for key, bound, label in (("depth", 1700, "Углубление"), ("practice", 700, "Практика")):
            fields.extend(_field(i, f"{label}: {ch}", bound, key) for i, ch in enumerate(CHAPTERS))
        fields.extend(_field(i, label, 600, "cases") for i, label in enumerate(CASE_TITLES))
        fields.extend(_field(key, MATRIX_LABELS[key], 380, "matrix") for key in MATRIX_KEYS)
        return fields
    if kind == "social":
        fields = [_field(key, label, 750) for key, label in SOCIAL_LABELS.items()]
        for key, label in (("careers", "Профессия"), ("practices", "Практика"), ("hobbies", "Увлечение")):
            fields.extend(_field(i, f"{label} {i+1}", 350, key) for i in range(len(row[key])))
        fields.extend(_field("analogy", f"Авторский ракурс: {bio['name']}", 450, "bios", i)
                      for i, bio in enumerate(row["bios"]))
        return fields
    if kind == "days":
        return [_field("title", "Название оттенка", 100), _field("body", "Трактовка дня", 620),
                _field("question", "Вопрос для наблюдения", 200)]
    if kind == "lines":
        labels = {"title": "Название", "meaning": "Смысл", "empty": "Пустая линия",
                  "partial": "Частичная линия", "full": "Все три ячейки", "question": "Вопрос"}
        return [_field(key, label, 100 if key == "title" else 200) for key, label in labels.items()]
    if kind == "roles":
        fields = []
        for i, role in enumerate(row["roles"]):
            fields.extend((_field("example", f"{role['role']} — пример", 320, "roles", i),
                           _field("counterexample", f"{role['role']} — контрпример", 220, "roles", i)))
        for i, _ in enumerate(row["shadows"]):
            labels = {"trigger": "Триггер", "reaction": "Реакция", "consequence": "Последствия",
                      "action": "Альтернатива", "question": "Вопрос"}
            fields.extend(_field(key, f"Ситуация {i+1} — {label}", 200, "shadows", i)
                          for key, label in labels.items())
        return fields
    if kind == "pairs":
        return [_field(key, label, 100 if key == "title" else 400) for key, label in PAIR_LABELS.items()]
    if kind == "pair_depth":
        return [_field(key,label,480,"examples") for key,label in PAIR_LABELS.items() if key!="title"]+[_field(i,f"Вопрос {i+1}",200,"questions") for i in range(3)]
    raise ValueError("unknown editorial group")


def _digest(value):
    return hashlib.sha256(_dump(value).encode()).hexdigest()


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _get(row, path):
    for key in path:
        row = row[key]
    return row


def _set(row, path, value):
    _get(row, path[:-1])[path[-1]] = value


def _clean(text, bound):
    if not isinstance(text, str):
        raise TypeError("invalid field")
    value = text.strip()
    if not value or len(value) > bound or any(category(c).startswith("C") and c != "\n" for c in value):
        raise ValueError("invalid editorial text")
    return value


def _replace(group, key, data, item):
    result = deepcopy(data)
    if group == "knowledge" or group == "social":
        result[int(key)] = item
    elif group == "pair_depth":
        result[key] = item
    elif group == "lines":
        index = list(LINE_DIGITS).index(key)
        result[group][index] = item
    else:
        result[group][key] = item
    return result


def _validate(group, key, original, item, data):
    # Rebuild with only whitelisted fields, proving locked facts/keys have not changed.
    checked = deepcopy(original)
    for field in fields_for(group, original):
        value = _clean(_get(item, field.path), field.bound)
        _set(checked, field.path, value)
    if checked != item:
        raise ValueError("protected editorial data modified")
    candidate = _replace(group, key, data, item)
    if group == "knowledge":
        _valid_rows(candidate)
    elif group == "social":
        validate_social(candidate)
    elif group == "pair_depth":
        validate_pair_depth(candidate)
    else:
        validate_patterns(candidate)


class Sources:
    """Each request sees a single consistent copy of each source."""
    def __init__(self, app):
        self.app = app
        self.cache = {}

    def source(self, kind, key):
        slot = kind if kind in {"knowledge", "social", "pair_depth"} else "patterns"
        if slot not in self.cache:
            if slot == "knowledge":
                self.cache[slot] = asyncio.run(self.app.config["KNOWLEDGE_CATALOG"].get())
            elif slot == "social":
                async def all_social():
                    rows, sources = {}, set()
                    for n in range(1, 10):
                        rows[n], source = await self.app.config["SOCIAL_CATALOG"].get(n)
                        sources.add(source)
                    return rows, ", ".join(sorted(sources))
                self.cache[slot] = asyncio.run(all_social())
            elif slot == "pair_depth":
                self.cache[slot] = asyncio.run(self.app.config["PAIR_DEPTH_CATALOG"].get())
            else:
                self.cache[slot] = asyncio.run(self.app.config["PATTERNS_CATALOG"].get())
        data, source = self.cache[slot]
        if kind in {"knowledge", "social"}:
            row = data[int(key)]
        elif kind == "pair_depth":
            row = data[key]
        elif kind == "lines":
            row = next(x for x in data["lines"] if x["key"] == key)
        else:
            row = data[kind][key]
        return data, row, source


def _select():
    group = request.args.get("group", "days")
    if group not in GROUPS:
        abort(404)
    key = request.args.get("key", GROUPS[group][1][0])
    if key not in GROUPS[group][1]:
        abort(404)
    return group, key


def _now():
    return datetime.now(UTC).isoformat()


def _draft(conn, kind, key):
    return conn.execute("SELECT * FROM portrait_catalog_draft WHERE kind=? AND item_key=?",
                        (kind, key)).fetchone()


def register(app, db):
    from numerology_admin import admin_role, can_edit_knowledge

    with app.app_context():
        conn = db()
        conn.executescript(SCHEMA)
        conn.commit()

    @app.route("/admin/portrait-catalog", methods=["GET", "POST"])
    def admin_portrait_catalog():
        if not can_edit_knowledge(db):
            abort(403)
        group, key = _select()
        data, original, source = Sources(app).source(group, key)
        source_hash = _digest(original)
        conn = db()
        if request.method == "POST":
            action = request.form.get("action")
            conn.execute("BEGIN IMMEDIATE")
            draft = _draft(conn, group, key)
            rev = draft["revision"] if draft else 0
            if request.form.get("revision", type=int) != rev or request.form.get("source_hash") != source_hash:
                abort(409)
            if draft and draft["source_hash"] != source_hash and action != "reset":
                abort(409, "Публикация изменилась. Сбросьте устаревший черновик.")
            if action == "save":
                try:
                    item = deepcopy(original)
                    fields = fields_for(group, original)
                    allowed = {field.name for field in fields} | {"action", "csrf", "revision", "source_hash"}
                    if set(request.form) != allowed or any(len(request.form.getlist(k)) != 1 for k in allowed):
                        raise ValueError("unexpected form fields")
                    for field in fields:
                        _set(item, field.path, _clean(request.form[field.name], field.bound))
                    _validate(group, key, original, item, data)
                except (ValueError, KeyError, TypeError):
                    abort(400, "Проверьте заполнение и ограничения полей.")
                conn.execute(
                    """INSERT INTO portrait_catalog_draft
                       (kind,item_key,revision,source_hash,content,updated_at,actor,reviewed_revision,reviewed_at)
                       VALUES (?,?,?,?,?,?,?,NULL,NULL)
                       ON CONFLICT(kind,item_key) DO UPDATE SET
                       revision=excluded.revision, source_hash=excluded.source_hash,
                       content=excluded.content, updated_at=excluded.updated_at,actor=excluded.actor,
                       reviewed_revision=NULL,reviewed_at=NULL""",
                    (group,key,rev+1,source_hash,_dump(item),_now(),g.user["id"]))
            elif action == "review":
                if admin_role(db) != "owner":
                    abort(403)
                if not draft or request.form.get("confirm") != "1":
                    abort(400)
                try:
                    _validate(group,key,original,json.loads(draft["content"]),data)
                except (ValueError, KeyError, TypeError):
                    abort(400)
                conn.execute(
                    """UPDATE portrait_catalog_draft SET reviewed_revision=revision,reviewed_at=?
                       WHERE kind=? AND item_key=?""", (_now(),group,key))
            elif action == "reset":
                if not draft or request.form.get("confirm") != "1":
                    abort(400)
                # Retain monotonically increasing revision to invalidate stale open forms.
                conn.execute("""UPDATE portrait_catalog_draft SET revision=revision+1,
                  source_hash=?,content=?,updated_at=?,actor=?,reviewed_revision=NULL,reviewed_at=NULL
                  WHERE kind=? AND item_key=?""", (source_hash,_dump(original),_now(),g.user["id"],group,key))
            else:
                abort(400)
            conn.commit()
            return redirect(url_for("admin_portrait_catalog",group=group,key=key),code=303)
        draft = _draft(conn, group, key)
        content = json.loads(draft["content"]) if draft else original
        fields = []
        for field in fields_for(group, original):
            fields.append({"name": field.name, "label": field.label, "bound": field.bound,
                           "current": _get(original, field.path), "value": _get(content, field.path)})
        records = conn.execute("SELECT kind,item_key,revision,reviewed_revision FROM portrait_catalog_draft").fetchall()
        statuses = {(r["kind"],r["item_key"]): "reviewed" if r["revision"]==r["reviewed_revision"] else "draft"
                    for r in records}
        reviewed_count = sum(value=="reviewed" for value in statuses.values())
        facts = []
        if group == "social":
            facts = [(bio["name"],bio["birth"],bio["fact"],bio["source_label"],bio["url"]) for bio in original["bios"]]
            facts.append(("Статистика","",original["social_stat"]["fact"],
                          original["social_stat"]["label"],original["social_stat"]["url"]))
        return render_template("portrait_catalog_admin.html",group=group,key=key,groups=GROUPS,
                               source=source,source_hash=source_hash,fields=fields,draft=draft,
                               stale=bool(draft and draft["source_hash"]!=source_hash),
                               statuses=statuses,reviewed_count=reviewed_count,facts=facts)

    @app.post("/admin/portrait-catalog/export")
    def admin_portrait_catalog_export():
        if admin_role(db) != "owner":
            abort(403)
        if request.form.get("confirm") != "1":
            abort(400)
        conn = db()
        drafts = conn.execute(
            """SELECT kind,item_key,revision,source_hash,content FROM portrait_catalog_draft
               WHERE reviewed_revision=revision ORDER BY kind,item_key""").fetchall()
        if not drafts:
            abort(400, "Нет проверенных черновиков.")
        sources = Sources(app)
        records = []
        for d in drafts:
            kind,key=d["kind"],d["item_key"]
            if kind not in GROUPS or key not in GROUPS[kind][1]:
                abort(409)
            data,original,_ = sources.source(kind,key)
            if d["source_hash"] != _digest(original):
                abort(409, "Изменилась публикация. Нужна повторная проверка черновика.")
            try:
                item = json.loads(d["content"])
                _validate(kind,key,original,item,data)
            except (ValueError, KeyError, TypeError):
                abort(409)
            records.append({"kind":kind,"item_key":key,"draft_revision":d["revision"],
                            "base_sha256":d["source_hash"],"content":item})
        payload={"schema":"numerology.editorial-review.v1","locale":"ru","records":records}
        payload["sha256"]=_digest(payload)
        return Response(json.dumps(payload,ensure_ascii=False,indent=2),mimetype="application/json",
                        headers={"Content-Disposition":"attachment; filename=numerology-reviewed-drafts.json"})
