"""Independent adult self-report. IPIP public-domain 50-item lexical markers."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from flask import abort, g, redirect, render_template, request, url_for
from personality_lab import safe_note

SOURCE = "https://ipip.ori.org/New_IPIP-50-item-scale.htm"
RUSSIAN = "https://ipip.ori.org/Russian50-itemBigFiveFactorMarkers.htm"
SCORING = "https://ipip.ori.org/newScoringInstructions.htm"
# Exact English sample order. Russian wording from Olga Hypponen's published
# IPIP translation, with obvious typographical errors corrected. Not newly validated.
ITEMS = (
    ("Am the life of the party.", "Вы — душа любой вечеринки.", 0, 1),
    ("Feel little concern for others.", "Вы редко беспокоитесь за других.", 1, -1),
    ("Am always prepared.", "Жизнь редко застаёт Вас врасплох.", 2, 1),
    ("Get stressed out easily.", "Легко подвергаетесь стрессу.", 3, -1),
    ("Have a rich vocabulary.", "У вас богатый словарный запас.", 4, 1),
    ("Don't talk a lot.", "Не говорите много.", 0, -1),
    ("Am interested in people.", "Люди Вам интересны.", 1, 1),
    ("Leave my belongings around.", "Часто разбрасываете вещи.", 2, -1),
    ("Am relaxed most of the time.", "Обычно спокойны.", 3, 1),
    ("Have difficulty understanding abstract ideas.", "Вам сложно понимать абстрактные идеи.", 4, -1),
    ("Feel comfortable around people.", "Вы чувствуете себя комфортно в кругу людей.", 0, 1),
    ("Insult people.", "Вы можете оскорбить.", 1, -1),
    ("Pay attention to details.", "Обращаете внимание на детали.", 2, 1),
    ("Worry about things.", "Часто беспокоитесь.", 3, -1),
    ("Have a vivid imagination.", "У вас богатое воображение.", 4, 1),
    ("Keep in the background.", "Держитесь на заднем плане.", 0, -1),
    ("Sympathize with others' feelings.", "Сочувствуете чувствам других.", 1, 1),
    ("Make a mess of things.", "Создаёте беспорядок.", 2, -1),
    ("Seldom feel blue.", "Редко грустите.", 3, 1),
    ("Am not interested in abstract ideas.", "Вы не интересуетесь абстрактными идеями.", 4, -1),
    ("Start conversations.", "Вы часто начинаете разговор сами.", 0, 1),
    ("Am not interested in other people's problems.", "Вам не интересны проблемы окружающих.", 1, -1),
    ("Get chores done right away.", "Работаете эффективно.", 2, 1),
    ("Am easily disturbed.", "Вас легко вывести из равновесия.", 3, -1),
    ("Have excellent ideas.", "У вас часто возникают превосходные идеи.", 4, 1),
    ("Have little to say.", "Вы немногословны.", 0, -1),
    ("Have a soft heart.", "У вас мягкое сердце.", 1, 1),
    ("Often forget to put things back in their proper place.", "Часто забываете положить вещи на место.", 2, -1),
    ("Get upset easily.", "Легко расстраиваетесь.", 3, -1),
    ("Do not have a good imagination.", "У вас не очень хорошее воображение.", 4, -1),
    ("Talk to a lot of different people at parties.", "Говорите с большим количеством различных людей на вечеринках.", 0, 1),
    ("Am not really interested in others.", "На самом деле люди вам не интересны.", 1, -1),
    ("Like order.", "Любите порядок.", 2, 1),
    ("Change my mood a lot.", "Часто меняете настроение.", 3, -1),
    ("Am quick to understand things.", "Легко вникаете в суть вещей.", 4, 1),
    ("Don't like to draw attention to myself.", "Не любите привлекать к себе внимание.", 0, -1),
    ("Take time out for others.", "Вы уделяете время другим.", 1, 1),
    ("Shirk my duties.", "Уклоняетесь от обязанностей.", 2, -1),
    ("Have frequent mood swings.", "Подвержены частым колебаниям настроения.", 3, -1),
    ("Use difficult words.", "Используете сложные слова.", 4, 1),
    ("Don't mind being the center of attention.", "Не возражаете быть центром внимания.", 0, 1),
    ("Feel others' emotions.", "Чувствуете настроения/эмоции окружающих.", 1, 1),
    ("Follow a schedule.", "Следуете распорядку/плану.", 2, 1),
    ("Get irritated easily.", "Легко раздражаетесь.", 3, -1),
    ("Spend time reflecting on things.", "Останавливаетесь, чтобы обдумать происходящее.", 4, 1),
    ("Am quiet around strangers.", "Вы мало говорите в кругу незнакомых Вам людей.", 0, -1),
    ("Make people feel at ease.", "С вами люди чувствуют себя непринуждённо.", 1, 1),
    ("Am exacting in my work.", "Вы аккуратны в работе.", 2, 1),
    ("Often feel blue.", "Часто бываете грустны.", 3, -1),
    ("Am full of ideas.", "Полны идей.", 4, 1),
)
TRAITS = (
    ("Экстраверсия", "Привычный способ общаться и проявлять инициативу в социальной среде.", "◉"),
    ("Доброжелательность", "Самооценка склонности учитывать чувства и потребности других.", "◇"),
    ("Добросовестность", "Самооценка организованности, внимания к деталям и обязательствам.", "▣"),
    ("Эмоциональная устойчивость", "Собственное описание эмоциональных реакций; это не диагноз.", "◔"),
    ("Интеллект / воображение", "Интерес к идеям, воображению и абстрактному мышлению. Не измерение IQ.", "✦"),
)
INTERESTS = {"practical":"Практические задачи", "research":"Исследование и анализ", "creative":"Творчество",
             "social":"Помощь и обучение", "initiative":"Организация и инициатива", "order":"Данные и порядок"}
VALUES = {"freedom":"Свобода", "security":"Безопасность", "family":"Близкие отношения", "growth":"Развитие",
          "justice":"Справедливость", "creativity":"Созидание", "service":"Помощь другим", "health":"Здоровье",
          "integrity":"Честность", "peace":"Спокойствие", "responsibility":"Ответственность", "achievement":"Достижения"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS profile_ipip (
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 completed TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale IN ('ru','en')), version TEXT NOT NULL,
 scores TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS profile_ipip_owner ON profile_ipip(user_id,id);
CREATE TABLE IF NOT EXISTS profile_ipip_draft (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
 locale TEXT NOT NULL CHECK(locale IN ('ru','en')), answers TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profile_preferences (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
 interests TEXT NOT NULL, values_json TEXT NOT NULL, note TEXT NOT NULL, updated TEXT NOT NULL
);
"""
VERSION = "ipip-bffm50-v1"


def score(answers):
    if set(answers) != {str(i) for i in range(1, 51)}:
        raise ValueError("All 50 answers are required")
    result = [0]*5
    for i, (_, _, trait, direction) in enumerate(ITEMS, 1):
        value = answers[str(i)]
        if type(value) is not int or not 1 <= value <= 5:
            raise ValueError("invalid answer")
        result[trait] += value if direction == 1 else 6-value
    return result


def read_answers(form):
    result = {}
    for i in range(1, 51):
        field = form.getlist(f"q{i}")
        if len(field) > 1 or (field and field[0] not in {"","1","2","3","4","5"}):
            raise ValueError("invalid answer")
        if field and field[0]:
            result[str(i)] = int(field[0])
    return result


def opts(form, key, allowed, limit):
    values = form.getlist(key)
    if len(values) > limit or len(set(values)) != len(values) or not set(values) <= set(allowed):
        raise ValueError("invalid choice")
    return values


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/profile", methods=["GET", "POST"])
    def scientific_profile():
        if not g.user:
            return redirect(url_for("login"))
        uid = g.user["id"]
        draft = db().execute("SELECT * FROM profile_ipip_draft WHERE user_id=?", (uid,)).fetchone()
        locale = draft["locale"] if draft else request.args.get("locale","ru")
        if locale not in {"ru","en"}:
            abort(400)
        answers = json.loads(draft["answers"]) if draft else {}
        error = None
        if request.method == "POST":
            action = request.form.get("action")
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            if action in {"draft","finish"}:
                if request.form.get("consent") != "1" or request.form.get("adult") != "1":
                    abort(400)
                locale = request.form.get("locale")
                if locale not in {"ru","en"} or draft and locale != draft["locale"]:
                    abort(400)
                try:
                    answers = read_answers(request.form)
                    if action == "finish":
                        scores = score(answers)
                except ValueError:
                    error = "Заполни все 50 утверждений для результата. Можно сохранить незавершённый черновик."
                else:
                    with db():
                        db().execute("BEGIN IMMEDIATE")
                        if action == "finish":
                            if db().execute("SELECT COUNT(*) FROM profile_ipip WHERE user_id=?",(uid,)).fetchone()[0]>=20:
                                abort(409)
                            db().execute("INSERT INTO profile_ipip(user_id,completed,locale,version,scores) "
                                         "VALUES(?,?,?,?,?)",(uid,stamp,locale,VERSION,json.dumps(scores)))
                            db().execute("DELETE FROM profile_ipip_draft WHERE user_id=?",(uid,))
                        else:
                            db().execute("INSERT INTO profile_ipip_draft VALUES(?,?,?) ON CONFLICT(user_id) "
                                         "DO UPDATE SET locale=excluded.locale,answers=excluded.answers",
                                         (uid,locale,json.dumps(answers)))
                    return redirect(url_for("scientific_profile",locale=locale),code=303)
            elif action in {"delete_draft","delete_result","delete_preferences"}:
                if request.form.get("confirm") != "1":
                    abort(400)
                with db():
                    db().execute("PRAGMA secure_delete=ON")
                    if action == "delete_draft":
                        db().execute("DELETE FROM profile_ipip_draft WHERE user_id=?",(uid,))
                    elif action == "delete_preferences":
                        db().execute("DELETE FROM profile_preferences WHERE user_id=?",(uid,))
                    else:
                        rid = request.form.get("result",type=int)
                        if not db().execute("DELETE FROM profile_ipip WHERE user_id=? AND id=?",(uid,rid)).rowcount:
                            abort(404)
                return redirect(url_for("scientific_profile"),code=303)
            elif action == "preferences":
                if request.form.get("consent") != "1":
                    abort(400)
                try:
                    interests=opts(request.form,"interest",INTERESTS,6)
                    values=opts(request.form,"value",VALUES,3)
                    note=safe_note(request.form.get("note",""),500)
                except ValueError:
                    error="Выбери не более трёх ценностей, проверь длину заметки."
                else:
                    with db():
                        db().execute("INSERT INTO profile_preferences VALUES(?,?,?,?,?) ON CONFLICT(user_id) "
                                     "DO UPDATE SET interests=excluded.interests,values_json=excluded.values_json,"
                                     "note=excluded.note,updated=excluded.updated",
                                     (uid,json.dumps(interests),json.dumps(values),note,stamp))
                    return redirect(url_for("scientific_profile"),code=303)
            else:
                abort(400)
        history=[{**dict(row),"completed":datetime.fromisoformat(row["completed"]).astimezone(ZoneInfo("Europe/Kyiv")).isoformat(),"score":json.loads(row["scores"])} for row in db().execute(
            "SELECT * FROM profile_ipip WHERE user_id=? ORDER BY id DESC",(uid,))]
        selected=request.args.get("result",type=int)
        current=next((r for r in history if r["id"]==selected),None) if selected else (history[0] if history else None)
        if selected and not current:
            abort(404)
        previous=next((r for r in history if current and r["id"]<current["id"]
                       and r["locale"]==current["locale"] and r["version"]==current["version"]),None)
        pref=db().execute("SELECT * FROM profile_preferences WHERE user_id=?",(uid,)).fetchone()
        preferences={"interests":[],"values":[],"note":""} if not pref else {
            "interests":json.loads(pref["interests"]),"values":json.loads(pref["values_json"]),"note":pref["note"]}
        return render_template("scientific_profile.html",items=tuple(enumerate(ITEMS,1)),answers=answers,
                               traits=TRAITS,locale=locale,history=history,current=current,previous=previous,
                               interests=INTERESTS,values=VALUES,preferences=preferences,draft=draft,error=error,
                               source=SOURCE,russian=RUSSIAN,scoring=SCORING)
