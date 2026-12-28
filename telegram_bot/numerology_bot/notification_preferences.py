"""User-requested Telegram consent status and unsubscribe; no sending jobs."""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

LABELS={"ru":"🔔 Уведомления","uk":"🔔 Сповіщення","en":"🔔 Notifications"}
COPY={
 "ru":{"title":"Не потеряемся? · Мои уведомления","news":"Новости и полезные материалы","reminders":"Напоминания о саморефлексии",
       "off":"Выключено","pending":"Ожидает подтверждения","active":"Согласие сохранено",
       "not_linked":"Сначала привяжи Telegram в личном кабинете.","unavailable":"Настройки временно недоступны. Попробуй позже.",
       "disable_news":"Отключить новости","disable_reminders":"Отключить напоминания","disable_all":"Отключить всё",
       "portal":"Настроить в кабинете","note":"Рассылки пока не запущены. Ежедневные советы — отдельная подписка."},
 "uk":{"title":"Не загубимося? · Мої сповіщення","news":"Новини та корисні матеріали","reminders":"Нагадування про саморефлексію",
       "off":"Вимкнено","pending":"Очікує підтвердження","active":"Згоду збережено",
       "not_linked":"Спочатку прив’яжи Telegram в особистому кабінеті.","unavailable":"Налаштування тимчасово недоступні. Спробуй пізніше.",
       "disable_news":"Вимкнути новини","disable_reminders":"Вимкнути нагадування","disable_all":"Вимкнути все",
       "portal":"Налаштувати в кабінеті","note":"Розсилки поки не запущено. Щоденні поради — окрема підписка."},
 "en":{"title":"Let's stay in touch? · My notifications","news":"News and useful reads","reminders":"Self-reflection reminders",
       "off":"Off","pending":"Waiting for verification","active":"Consent saved",
       "not_linked":"Link Telegram in your personal workspace first.","unavailable":"Preferences are temporarily unavailable. Please try later.",
       "disable_news":"Turn news off","disable_reminders":"Turn reminders off","disable_all":"Turn everything off",
       "portal":"Settings in my workspace","note":"Campaigns are not running yet. Daily advice is a separate subscription."},
}


async def show(message,bridge,user_id,lang,topic=None):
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
    rows.append([InlineKeyboardButton(text=copy["portal"],url=bridge.origin+"/cabinet/notifications?lang="+lang)])
    await message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),parse_mode=None)
