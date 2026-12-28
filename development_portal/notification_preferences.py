"""Versioned, account-scoped preferences. No campaign jobs or transports."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime

from flask import (
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from numerology_admin import is_suspended
from telegram_bridge import identity

VERSION="2026-12-news-reminders-v1"
CHANNELS=("email","telegram")
TOPICS=("news","reminders")
SCHEMA="""
CREATE TABLE IF NOT EXISTS num_notification_consent (
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 channel TEXT NOT NULL CHECK(channel IN ('email','telegram')),
 topic TEXT NOT NULL CHECK(topic IN ('news','reminders')),
 state TEXT NOT NULL CHECK(state IN ('off','pending','active')),
 granted_at TEXT, changed_at TEXT NOT NULL, version TEXT NOT NULL, source TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale IN ('ru','uk','en')),
 PRIMARY KEY(user_id,channel,topic),
 CHECK((state='off' AND granted_at IS NULL) OR (state!='off' AND granted_at IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS num_notification_event (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 channel TEXT NOT NULL, topic TEXT NOT NULL, state TEXT NOT NULL, version TEXT NOT NULL,
 source TEXT NOT NULL, changed_at TEXT NOT NULL, locale TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS num_notification_events_account ON num_notification_event(user_id,changed_at);
CREATE TRIGGER IF NOT EXISTS num_notification_email_removed
BEFORE DELETE ON num_email_address BEGIN
 INSERT INTO num_notification_event(user_id,channel,topic,state,version,source,changed_at,locale)
 SELECT user_id,channel,topic,'off',version,'channel-removed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),locale
 FROM num_notification_consent WHERE user_id=OLD.user_id AND channel='email' AND state!='off';
 UPDATE num_notification_consent SET state='off',granted_at=NULL,source='channel-removed',
 changed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE user_id=OLD.user_id AND channel='email' AND state!='off';
END;
CREATE TRIGGER IF NOT EXISTS num_notification_email_changed
BEFORE UPDATE OF address ON num_email_address WHEN lower(OLD.address)!=lower(NEW.address) BEGIN
 INSERT INTO num_notification_event(user_id,channel,topic,state,version,source,changed_at,locale)
 SELECT user_id,channel,topic,'off',version,'channel-changed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),locale
 FROM num_notification_consent WHERE user_id=OLD.user_id AND channel='email' AND state!='off';
 UPDATE num_notification_consent SET state='off',granted_at=NULL,source='channel-changed',
 changed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE user_id=OLD.user_id AND channel='email' AND state!='off';
END;
CREATE TRIGGER IF NOT EXISTS num_notification_telegram_removed
BEFORE DELETE ON telegram_link BEGIN
 INSERT INTO num_notification_event(user_id,channel,topic,state,version,source,changed_at,locale)
 SELECT user_id,channel,topic,'off',version,'channel-removed',strftime('%Y-%m-%dT%H:%M:%fZ','now'),locale
 FROM num_notification_consent WHERE user_id=OLD.user_id AND channel='telegram' AND state!='off';
 UPDATE num_notification_consent SET state='off',granted_at=NULL,source='channel-removed',
 changed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE user_id=OLD.user_id AND channel='telegram' AND state!='off';
END;
"""
COPY={
 "ru":{
  "title":"Не потеряемся?","intro":"Иногда будем делиться новостями, полезными материалами и напоминаниями. Только то, что ты сам выберешь.",
  "registration":"После регистрации выбери, как будем держать связь. Это по желанию, можно спокойно пропустить.",
  "channels":"Каналы связи","email":"Электронная почта","telegram":"Telegram",
  "news":"Новости и полезные материалы","reminders":"Напоминания о саморефлексии",
  "off":"Выключено","suggested":"Пока не подписан","pending":"Ожидает подтверждения канала","ready":"Канал подтверждён — сохрани выбор ещё раз",
  "active":"Согласие сохранено","unlinked":"Канал не подтверждён","linked":"Канал подтверждён",
  "email_settings":"Подтвердить email →","telegram_settings":"Связать Telegram →","telegram_unavailable":"Привязка Telegram пока недоступна.","delivery_note":"После сохранения активной подписки открой /notifications в боте и отдельно подключи доставку в этом чате.","email_delivery_note":"Новостная email-рассылка ожидает отдельной маркетинговой настройки.",
  "privacy":"Ничего не отправляется без отдельного согласия. Служебные письма (вход, восстановление, заказанные отчёты) и отдельная подписка на ежедневные советы не меняются.",
  "pending_help":"Если канал ещё не подтверждён, выбор сохраняется как намерение. После подтверждения снова сохрани настройки для активации. Доставка зависит от настройки сервиса.",
  "agree":"Да, держим связь!","save":"Сохранить выбранные подписки","skip":"Не сейчас — без подписки","disable":"Отключить всё","back":"← В кабинет",
  "conflict":"Настройки изменились. Проверь текущий выбор и подтверди ещё раз.","saved":"Твой выбор сохранён.","disabled":"Все эти подписки отключены.","language":"Язык интерфейса",
 },
 "uk":{
  "title":"Не загубимося?","intro":"Іноді ділитимемося новинами, корисними матеріалами й нагадуваннями. Лише те, що ти сам обереш.",
  "registration":"Після реєстрації обери, як будемо підтримувати зв’язок. Це за бажанням, можна пропустити.",
  "channels":"Канали зв’язку","email":"Електронна пошта","telegram":"Telegram",
  "news":"Новини та корисні матеріали","reminders":"Нагадування про саморефлексію",
  "off":"Вимкнено","suggested":"Ще не підписано","pending":"Очікує підтвердження каналу","ready":"Канал підтверджено — збережи вибір ще раз",
  "active":"Згоду збережено","unlinked":"Канал не підтверджено","linked":"Канал підтверджено",
  "email_settings":"Підтвердити email →","telegram_settings":"Пов’язати Telegram →","telegram_unavailable":"Прив’язка Telegram поки недоступна.","delivery_note":"Після збереження активної підписки відкрий /notifications у боті й окремо підключи доставку в цьому чаті.","email_delivery_note":"Email-розсилка новин очікує окремого маркетингового налаштування.",
  "privacy":"Нічого не надсилається без окремої згоди. Службові листи (вхід, відновлення, замовлені звіти) й окрема підписка на щоденні поради не змінюються.",
  "pending_help":"Якщо канал ще не підтверджено, вибір зберігається як намір. Після підтвердження знову збережи налаштування для активації. Доставка залежить від налаштування сервісу.",
  "agree":"Так, тримаймо зв’язок!","save":"Зберегти вибрані підписки","skip":"Не зараз — без підписки","disable":"Вимкнути все","back":"← До кабінету",
  "conflict":"Налаштування змінилися. Перевір поточний вибір і підтвердь ще раз.","saved":"Твій вибір збережено.","disabled":"Усі ці підписки вимкнено.","language":"Мова інтерфейсу",
 },
 "en":{
  "title":"Let's stay in touch?","intro":"Every now and then we'll share news, useful reads and reminders. Only what you choose.",
  "registration":"After signing up, choose how we stay in touch. It is completely optional — feel free to skip.",
  "channels":"Channels","email":"Email","telegram":"Telegram",
  "news":"News and useful reads","reminders":"Self-reflection reminders",
  "off":"Off","suggested":"Not subscribed yet","pending":"Waiting for channel verification","ready":"Channel verified — save your choice again",
  "active":"Consent saved","unlinked":"Channel not verified","linked":"Channel verified",
  "email_settings":"Verify email →","telegram_settings":"Link Telegram →","telegram_unavailable":"Telegram linking is not available yet.","delivery_note":"After saving active consent, open /notifications in the bot and separately enable delivery in this chat.","email_delivery_note":"News email awaits a separate marketing setup.",
  "privacy":"Nothing is sent without separate consent. Transactional email (sign-in, recovery, requested reports) and your separate daily advice subscription are unchanged.",
  "pending_help":"If a channel isn't verified, your selection is saved as an intention. After verification, save it again to activate. Delivery depends on service settings.",
  "agree":"Yes, let's stay in touch!","save":"Save selected subscriptions","skip":"Not now — no subscription","disable":"Turn everything off","back":"← My workspace",
  "conflict":"Your preferences changed. Review the current choices and confirm again.","saved":"Your selection is saved.","disabled":"All these subscriptions are off.","language":"Interface language",
 },
}


def locale(value):
    return value if value in COPY else "ru"


def words(value):
    return COPY[locale(value)]


def channels(conn,uid,bridge_enabled):
    return {
        "email":bool(conn.execute("SELECT 1 FROM num_email_address WHERE user_id=?",(uid,)).fetchone()),
        "telegram":bool(bridge_enabled and conn.execute("SELECT 1 FROM telegram_link WHERE user_id=?",(uid,)).fetchone()),
    }


def preferences(conn,uid,bridge_enabled):
    available=channels(conn,uid,bridge_enabled)
    values={(channel,topic):"off" for channel in CHANNELS for topic in TOPICS}
    for row in conn.execute("SELECT channel,topic,state,version FROM num_notification_consent WHERE user_id=?",(uid,)):
        values[row["channel"],row["topic"]]=("off" if row["version"]!=VERSION else
            "pending" if row["state"]=="active" and not available[row["channel"]] else row["state"])
    return values,available


def revision(conn,uid,bridge_enabled):
    rows=[tuple(row) for row in conn.execute("SELECT channel,topic,state,version,changed_at,locale FROM num_notification_consent WHERE user_id=? ORDER BY channel,topic",(uid,))]
    email=conn.execute("SELECT address,verified_at FROM num_email_address WHERE user_id=?",(uid,)).fetchone()
    telegram=conn.execute("SELECT identity FROM telegram_link WHERE user_id=?",(uid,)).fetchone()
    # Bind the optimistic revision to the exact current verified endpoints; never expose them.
    message=json.dumps([uid,rows,channels(conn,uid,bridge_enabled),tuple(email) if email else None,
                        tuple(telegram) if telegram else None],sort_keys=True)
    return hmac.new(current_app.config["SECRET_KEY"].encode(),message.encode(),hashlib.sha256).hexdigest()


def store(conn,uid,channel,topic,state,source,lang=None):
    old=conn.execute("SELECT state,version,locale FROM num_notification_consent WHERE user_id=? AND channel=? AND topic=?",
                     (uid,channel,topic)).fetchone()
    # Repeated saves are idempotent, but a newer policy requires fresh explicit consent.
    lang=locale(lang or (old["locale"] if old else "ru"))
    if (old and old["state"]==state and old["version"]==VERSION and old["locale"]==lang) or (old is None and state=="off"):
        return
    stamp=datetime.now(UTC).isoformat(timespec="microseconds")
    conn.execute("""INSERT INTO num_notification_consent VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(user_id,channel,topic) DO UPDATE SET state=excluded.state,
                    granted_at=excluded.granted_at,changed_at=excluded.changed_at,version=excluded.version,source=excluded.source,locale=excluded.locale""",
                 (uid,channel,topic,state,None if state=="off" else stamp,stamp,VERSION,source,lang))
    conn.execute("INSERT INTO num_notification_event(user_id,channel,topic,state,version,source,changed_at,locale) VALUES(?,?,?,?,?,?,?,?)",
                 (uid,channel,topic,state,VERSION,source,stamp,lang))


def register(app,db,*,bridge_enabled,pepper,api_bridge):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/notifications",methods=["GET","POST"])
    def notification_preferences():
        if not g.user:
            return redirect(url_for("login"))
        uid=g.user["id"]
        lang=locale(request.form.get("lang") or request.args.get("lang") or session.get("notification_locale"))
        session["notification_locale"]=lang
        welcome=bool(session.get("notification_welcome"))
        conn=db()
        if request.method=="POST":
            action=request.form.get("action")
            if action not in {"save","skip","disable"} or request.form.get("version")!=VERSION:
                abort(400)
            if action=="skip" and not welcome:
                abort(400)
            chosen=request.form.getlist("choice")
            valid={f"{channel}:{topic}" for channel in CHANNELS for topic in TOPICS}
            if len(chosen)!=len(set(chosen)) or not set(chosen)<=valid:
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                if is_suspended(db,uid):
                    abort(403)
                if action=="save" and request.form.get("revision")!=revision(conn,uid,bridge_enabled):
                    return redirect(url_for("notification_preferences",lang=lang,result="conflict"),303)
                available=channels(conn,uid,bridge_enabled)
                for channel in CHANNELS:
                    for topic in TOPICS:
                        selected=action=="save" and f"{channel}:{topic}" in chosen
                        state=("active" if available[channel] else "pending") if selected else "off"
                        store(conn,uid,channel,topic,state,"registration" if welcome else "cabinet",lang)
            session.pop("notification_welcome",None)
            if welcome:
                return redirect(url_for("cabinet"),303)
            return redirect(url_for("notification_preferences",lang=lang,result="saved" if action=="save" else "disabled"),303)
        values,available=preferences(conn,uid,bridge_enabled)
        return render_template("notification_preferences.html",copy=words(lang),lang=lang,channels=CHANNELS,
                               topics=TOPICS,values=values,available=available,welcome=welcome,version=VERSION,
                               revision=revision(conn,uid,bridge_enabled),result=request.args.get("result"))

    @app.post("/api/telegram/v1/notifications")
    def notification_preferences_bridge():
        payload=api_bridge()
        if set(payload)!={"telegram_id","action","topic"} or payload["action"] not in {"status","disable"}:
            abort(400)
        topic=payload["topic"]
        if payload["action"]=="status" and topic!="" or payload["action"]=="disable" and topic not in (*TOPICS,"all"):
            abort(400)
        try:
            ident=identity(pepper,payload["telegram_id"])
        except ValueError:
            abort(400)
        conn=db()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            row=conn.execute("SELECT user_id FROM telegram_link WHERE identity=?",(ident,)).fetchone()
            if not row or is_suspended(db,row["user_id"]):
                return jsonify(status="not_linked")
            uid=row["user_id"]
            if payload["action"]=="disable":
                for key in TOPICS if topic=="all" else (topic,):
                    store(conn,uid,"telegram",key,"off","telegram")
            values,_=preferences(conn,uid,True)
            return jsonify(status="ok",preferences={key:values["telegram",key] for key in TOPICS})
