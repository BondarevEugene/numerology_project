"""Test symbolic hypotheses against personal experience; not psychometrics."""
from datetime import UTC, datetime, timedelta

from development_vector import selected_theme
from flask import abort, g, redirect, render_template, request, url_for
from personality_lab import parse_day, safe_note, today

# Six concrete first-person hypotheses per number; not claims about the visitor.
HYPOTHESES = {
    1: ("Мне нравится начинать новые дела.", "Я охотно беру ответственность за общий результат.", "В споре мне бывает трудно принять критику.", "Иногда мне проще решить самому, чем делегировать.", "Мне важно иметь свободу выбора.", "Я способен поддерживать людей, не решая всё за них."),
    2: ("Мне важно понимать мотивы других.", "Я легко замечаю потребность в компромиссе.", "Иногда мне сложно принять решение без поддержки.", "Я могу менять своё мнение ради согласия.", "Я умею последовательно выполнять договорённости.", "Мне полезно отдельно формулировать собственные желания."),
    3: ("Я люблю придумывать способы выразить идею.", "Мне нравится объяснять и организовывать.", "Иногда меня увлекают новые возможности прежде завершения старых.", "Мне важно получать обратную связь о своей работе.", "Я способен превратить знание в полезный проект.", "Я умею замечать, когда нужно остановиться и уточнить план."),
    4: ("Меня увлекает создание чего-то нового.", "Мне важно, чтобы процесс был понятен и упорядочен.", "Я сильно реагирую на то, что считаю несправедливым.", "Иногда мне трудно отказаться от заранее выбранного плана.", "Я способен разбить идею на реальные шаги.", "Мне полезно оставлять место восстановлению и гибкости."),
    5: ("Меня привлекает обмен знаниями и идеями.", "Я ценю свободу выбора в деятельности.", "Мне иногда трудно долго держать фокус на одной задаче.", "Я могу обижаться, когда происходящее не соответствует моим ожиданиям.", "Мне нравится находить понятную логику в процессах.", "Я способен слушать позицию, с которой не согласен."),
    6: ("Мне интересно создавать приятную и удобную среду.", "Я стараюсь учитывать чувства близких.", "Иногда комфорт отвлекает меня от завершения дел.", "Мне бывает сложно выбирать между несколькими привлекательными вариантами.", "Мне нравится делиться опытом, если меня об этом просят.", "Я способен сохранить самостоятельность и близость одновременно."),
    7: ("Меня привлекают движение и новые задачи.", "Мне важно видеть конкретную цель.", "Иногда я тороплюсь с решением.", "Мне полезно заранее продумать порядок действий.", "Я умею направлять усилия на выбранное дело.", "Я могу остановиться и пересмотреть решение при новых фактах."),
    8: ("Мне нравится видеть фактический результат работы.", "Я внимательно разбираюсь в процессах.", "Иногда мне трудно доверить задачу другому.", "Я склонен браться за работу даже без ясной цели.", "Мне важно справедливо распределять ответственность.", "Я способен делегировать, если договорённости понятны."),
    9: ("Я охотно помогаю, если другой человек этого хочет.", "Мне важно, чтобы дело было доведено до конца.", "Я могу сильно реагировать на ощущение несправедливости.", "Иногда я беру на себя больше помощи, чем могу дать.", "Мне нравится учиться и размышлять над опытом.", "Я способен договариваться о границах сотрудничества."),
}
STATUS = {"match":"Совпало в этом случае","different":"Не совпало","mixed":"Зависит от обстоятельств","unknown":"Пока не знаю"}
REVISION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS personality_hypothesis_observation (
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 9), revision INTEGER NOT NULL,
 item INTEGER NOT NULL CHECK(item BETWEEN 1 AND 6), day TEXT NOT NULL,
 verdict TEXT NOT NULL CHECK(verdict IN ('match','different','mixed','unknown')),
 evidence TEXT NOT NULL CHECK(length(evidence)<=600), updated TEXT NOT NULL,
 UNIQUE(user_id,number,revision,item,day)
);
CREATE INDEX IF NOT EXISTS hypothesis_owner ON personality_hypothesis_observation(user_id,number,revision,day);
"""


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/personality-verify", methods=["GET","POST"])
    def personality_verify():
        if not g.user:
            return redirect(url_for("login"))
        conn,uid,now=db(),g.user["id"],today()
        number=selected_theme(conn,uid)
        error=None
        if request.method=="POST":
            action=request.form.get("action")
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if action=="delete":
                        if request.form.get("confirm")!="1":
                            raise ValueError
                        eid=request.form.get("observation",type=int)
                        if not conn.execute("DELETE FROM personality_hypothesis_observation WHERE user_id=? AND id=?",(uid,eid)).rowcount:
                            abort(404)
                    elif action=="save":
                        if number not in HYPOTHESES or request.form.get("number",type=int)!=number:
                            raise ValueError
                        item=request.form.get("item",type=int)
                        verdict=request.form.get("verdict")
                        day=parse_day(request.form.get("day"),now)
                        note=safe_note(request.form.get("evidence",""),600,required=verdict!="unknown")
                        if (item not in range(1,7) or verdict not in STATUS or
                            request.form.get("consent")!="1" or request.form.get("revision",type=int)!=REVISION):
                            raise ValueError
                        exists=conn.execute("SELECT 1 FROM personality_hypothesis_observation WHERE user_id=? AND number=? AND revision=? AND item=? AND day=?",
                                            (uid,number,REVISION,item,day.isoformat())).fetchone()
                        if not exists and conn.execute("SELECT COUNT(*) FROM personality_hypothesis_observation WHERE user_id=?",(uid,)).fetchone()[0]>=400:
                            raise ValueError
                        conn.execute(
                            "INSERT INTO personality_hypothesis_observation(user_id,number,revision,item,day,verdict,evidence,updated) VALUES(?,?,?,?,?,?,?,?) "
                            "ON CONFLICT(user_id,number,revision,item,day) DO UPDATE SET verdict=excluded.verdict,evidence=excluded.evidence,updated=excluded.updated",
                            (uid,number,REVISION,item,day.isoformat(),verdict,note,datetime.now(UTC).isoformat()),
                        )
                    else:
                        abort(400)
                return redirect(url_for("personality_verify"),code=303)
            except ValueError:
                error="Проверь дату, согласие, актуальный портрет и описание конкретного события. Лимит: 400 наблюдений."
        rows=conn.execute(
            "SELECT * FROM personality_hypothesis_observation WHERE user_id=? AND number=? AND revision=? ORDER BY day DESC,id DESC",
            (uid,number,REVISION),
        ).fetchall()
        start=(now-timedelta(days=29)).isoformat()
        cards=[]
        for i,hypothesis in enumerate(HYPOTHESES.get(number,()),1):
            items=[r for r in rows if r["item"]==i]
            recent=[r for r in items if start<=r["day"]<=now.isoformat()]
            counts={key:sum(r["verdict"]==key for r in recent) for key in STATUS}
            cards.append(dict(item=i,statement=hypothesis,counts=counts,total=len(recent),latest=items[0] if items else None,
                              today=next((r for r in items if r["day"]==now.isoformat()),None)))
        # Preserve old number observations but clearly separate them from current selected portrait.
        history=conn.execute(
            "SELECT * FROM personality_hypothesis_observation WHERE user_id=? ORDER BY day DESC,id DESC LIMIT 400",(uid,),
        ).fetchall()
        return render_template("personality_verify.html",number=number,cards=cards,history=history,statuses=STATUS,
                               revision=REVISION,now=now.isoformat(),start=start,min_day=(now-timedelta(days=365)).isoformat(),
                               error=error),400 if error else 200
