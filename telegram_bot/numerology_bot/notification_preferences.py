"""User-requested Telegram consent status and unsubscribe; no sending jobs."""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

LABELS={"ru":"🔔 Уведомления","uk":"🔔 Сповіщення","en":"🔔 Notifications"}
COPY={
 "ru":{"title":"Не потеряемся? · Мои уведомления","news":"Новости и полезные материалы","reminders":"Напоминания о саморефлексии",
       "off":"Выключено","pending":"Ожидает подтверждения","active":"Согласие сохранено",
       "not_linked":"Сначала привяжи Telegram в личном кабинете.","unavailable":"Настройки временно недоступны. Попробуй позже.",
       "disable_news":"Отключить новости","disable_reminders":"Отключить напоминания","disable_all":"Отключить всё",
       "portal":"Настроить в кабинете","note":"Ежедневные советы — отдельная подписка.","delivery_on":"Подключить доставку в этом чате","delivery_off":"Отключить доставку в этом чате","delivery_ready":"Чат подключён для доставки.","delivery_not_ready":"Для доставки подключи этот чат отдельно. Отправка зависит от настроек сервиса.","delivery_unavailable":"Отправка новостей пока не настроена."},
 "uk":{"title":"Не загубимося? · Мої сповіщення","news":"Новини та корисні матеріали","reminders":"Нагадування про саморефлексію",
       "off":"Вимкнено","pending":"Очікує підтвердження","active":"Згоду збережено",
       "not_linked":"Спочатку прив’яжи Telegram в особистому кабінеті.","unavailable":"Налаштування тимчасово недоступні. Спробуй пізніше.",
       "disable_news":"Вимкнути новини","disable_reminders":"Вимкнути нагадування","disable_all":"Вимкнути все",
       "portal":"Налаштувати в кабінеті","note":"Щоденні поради — окрема підписка.","delivery_on":"Підключити доставку в цьому чаті","delivery_off":"Вимкнути доставку в цьому чаті","delivery_ready":"Чат підключено для доставки.","delivery_not_ready":"Для доставки підключи цей чат окремо. Надсилання залежить від налаштувань сервісу.","delivery_unavailable":"Надсилання новин поки не налаштовано."},
 "en":{"title":"Let's stay in touch? · My notifications","news":"News and useful reads","reminders":"Self-reflection reminders",
       "off":"Off","pending":"Waiting for verification","active":"Consent saved",
       "not_linked":"Link Telegram in your personal workspace first.","unavailable":"Preferences are temporarily unavailable. Please try later.",
       "disable_news":"Turn news off","disable_reminders":"Turn reminders off","disable_all":"Turn everything off",
       "portal":"Settings in my workspace","note":"Daily advice is a separate subscription.","delivery_on":"Enable delivery in this chat","delivery_off":"Disable delivery in this chat","delivery_ready":"This chat is connected for delivery.","delivery_not_ready":"Connect this chat separately for delivery. Sending depends on service settings.","delivery_unavailable":"News delivery is not configured yet."},
}


async def show(message,bridge,user_id,lang,topic=None,*,delivery=False,delivery_action="status"):
    copy=COPY[lang]
    result=await bridge.notification_preferences(user_id,topic) if bridge else None
    if result is None:
        await message.answer(copy["unavailable"],parse_mode=None)
        return
    if result["status"]=="not_linked":
        await message.answer(copy["not_linked"],parse_mode=None)
        return
    prefs=result["preferences"]
    text="\n\n".join([copy["title"],*(f"{copy[key]} — {copy[prefs[key]]}" for key in ("news","reminders")),copy["note"]])
    rows=[[InlineKeyboardButton(text=copy["disable_"+key],callback_data=f"notifications:off:{key}")]
          for key in ("news","reminders") if prefs[key]!="off"]
    if rows:
        rows.append([InlineKeyboardButton(text=copy["disable_all"],callback_data="notifications:off:all")])
    if delivery and any(value=="active" for value in prefs.values()):
        state=await bridge.news_delivery(user_id,delivery_action)
        if state=="connected":
            text+="\n\n"+copy["delivery_ready"]
            rows.append([InlineKeyboardButton(text=copy["delivery_off"],callback_data="notifications:delivery:disconnect")])
        elif state=="disconnected":
            text+="\n\n"+copy["delivery_not_ready"]
            rows.append([InlineKeyboardButton(text=copy["delivery_on"],callback_data="notifications:delivery:connect")])
        else:
            text+="\n\n"+copy["delivery_unavailable"]
    rows.append([InlineKeyboardButton(text=copy["portal"],url=bridge.origin+"/cabinet/notifications?lang="+lang)])
    await message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),parse_mode=None)
