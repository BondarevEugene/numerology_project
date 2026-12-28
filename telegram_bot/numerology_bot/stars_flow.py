"""Telegram interface for the opt-in paid PDF; free remains the default."""
from __future__ import annotations

import asyncio
import logging
import re
import sqlite3

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from numerology_bot.monitoring import Metrics
from numerology_bot.stars import CURRENCY, Orders, Settings, read_quote

COPY = {
    "ru": (
        "Оплата PDF пока недоступна. Попробуй позже; списания не было.",
        "PDF-портрет GENESIS",
        "{amount} ⭐ за один PDF. Прочитай условия и подтверди согласие перед оплатой. После оплаты PDF можно повторно получить 7 дней.",
        "Условия покупки", "Принимаю условия · к оплате", "Поддержка по оплате",
        "Счёт недоступен: срок или цена изменились, либо оплата уже начата. Не плати повторно; проверь /mypdf.",
        "Оплата подтверждена. Если файл не пришёл, получи его снова командой /mypdf без повторной оплаты.",
        "Не удалось выдать файл. Не оплачивай заново. Используй /paysupport.",
        "Свежего оплаченного PDF нет. Если ты уже заплатил, обратись в /paysupport.",
        "Покупки и возвраты решает продавец, не поддержка Telegram. Напиши продавцу и приложи номер заказа; дату рождения указывать не нужно.",
        "Уже есть счёт или расчёт оплаты в процессе. Проверь сообщения выше или /mypdf.",
        "Номер заказа",
        "Если PDF уже оплачен, не создавай новый счёт. /mypdf [номер] выдаёт доступный оплаченный файл.",
        "Персональный цифровой PDF с нумерологической трактовкой; не психологический тест.",
        "Для платной выдачи PDF хранится зашифрованным до 7 дней после оплаты; обычный расчёт остаётся временным.",
        "Цена изменилась. Нажми «Скачать PDF» ещё раз, чтобы увидеть новую цену. Списания не было.",
    ),
    "uk": (
        "Оплата PDF поки недоступна. Спробуй пізніше; списання не було.",
        "PDF-портрет GENESIS",
        "{amount} ⭐ за один PDF. Прочитай умови та підтвердь згоду до оплати. Після оплати PDF можна повторно отримати протягом 7 днів.",
        "Умови покупки", "Приймаю умови · до оплати", "Підтримка щодо оплати",
        "Рахунок недоступний: строк або ціна змінилися, чи оплату вже розпочато. Не плати вдруге; перевір /mypdf.",
        "Оплату підтверджено. Якщо файл не надійшов, знову отримай його командою /mypdf без повторної оплати.",
        "Не вдалося видати файл. Не сплачуй знову. Скористайся /paysupport.",
        "Нещодавно оплаченого PDF немає. Якщо вже сплачено, звернись через /paysupport.",
        "Покупки й повернення вирішує продавець, а не підтримка Telegram. Напиши продавцю й додай номер замовлення; дату народження вказувати не потрібно.",
        "Уже є рахунок або оплата триває. Перевір попередні повідомлення чи /mypdf.",
        "Номер замовлення",
        "Якщо PDF оплачено, не створюй нового рахунку. /mypdf [номер] повертає доступний оплачений файл.",
        "Персональний цифровий PDF з нумерологічною інтерпретацією; не психологічний тест.",
        "Для платної видачі PDF зберігається зашифрованим до 7 днів після оплати; звичайний розрахунок є тимчасовим.",
        "Ціна змінилася. Натисни «Завантажити PDF» ще раз, щоб побачити нову ціну. Списання не було.",
    ),
    "en": (
        "PDF payment is temporarily unavailable. Try again later; nothing was charged.",
        "GENESIS PDF portrait",
        "{amount} ⭐ for one PDF. Read the terms and confirm before paying. After payment the PDF can be downloaded again for 7 days.",
        "Purchase terms", "Agree to terms · continue to payment", "Payment support",
        "This invoice is unavailable: time or price changed, or checkout is already in progress. Don’t pay again; check /mypdf.",
        "Payment confirmed. If the file hasn’t arrived, use /mypdf to download it again without paying.",
        "The file could not be delivered. Don’t pay again. Use /paysupport.",
        "No recent paid PDF found. If you have already paid, use /paysupport.",
        "The seller handles purchases and refunds, not Telegram support. Send the seller your order number; no birth date is needed.",
        "An invoice or checkout is already pending. Check earlier messages or /mypdf.",
        "Order number",
        "If you paid, don’t start another checkout. /mypdf [number] retrieves an available paid file.",
        "A personal digital PDF for numerology reflection; not a psychological test.",
        "For paid delivery the PDF is stored encrypted for up to 7 days after payment; the original calculation stays temporary.",
        "The price changed. Select Download PDF again to see the new price. Nothing was charged.",
    ),
}
KEYS = (
    "unavailable", "title", "offer", "terms", "agree", "support", "invalid", "paid",
    "delivery_failed", "none", "support_text", "pending", "order", "recovery", "description", "retention", "price_changed",
)
MESSAGES = {lang: dict(zip(KEYS, value, strict=True)) for lang,value in COPY.items()}
ORDER_ID = re.compile(r"[A-Za-z0-9_-]{24}")


def _private(message):
    return bool(isinstance(message, Message) and message.chat.type == "private" and message.from_user
                and message.chat.id == message.from_user.id)


def _language(user):
    lang = (user.language_code or "").lower().split("-")[0] if user else ""
    return lang if lang in MESSAGES else "en"


def _kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _link(title, url):
    return InlineKeyboardButton(text=title, url=url)


class StarsPDF:
    def __init__(self, settings=None, store: Orders | None = None, *, fetch=read_quote, metrics: Metrics | None = None):
        self.settings = settings or Settings()
        self.store = store
        self.fetch = fetch
        self.metrics = metrics
        self.delivery_lock = asyncio.Lock()
        self.log = logging.getLogger("numerology.stars")

    async def mode(self):
        if not self.settings.enabled:
            return False, None
        quote = await self.fetch(self.settings)
        if quote is None:
            return None, None
        if not quote.enabled:
            return False, None
        if not self.store or not self.settings.can_invoice():
            return None, None
        return True, quote.amount

    def support_keyboard(self, lang):
        support = self.settings.support
        return _kb([[_link(MESSAGES[lang]["support"], support)]]) if support else None

    async def offer(self, message, visit, amount, pdf):
        lang = visit.lang
        words = MESSAGES[lang]
        try:
            order = await asyncio.to_thread(self.store.offer, message.chat.id, visit.nonce, lang,
                                            amount, self.settings.terms, pdf)
        except (OSError, sqlite3.Error, ValueError):
            await message.answer(words["unavailable"], reply_markup=self.support_keyboard(lang))
            return
        if order and order.state == "paid":
            await self.deliver(message, message.chat.id, order.id, lang)
            return
        if order is None or order.state != "offered":
            await message.answer(words["pending"], reply_markup=self.support_keyboard(lang))
            return
        rows = [[_link(words["terms"], order.terms)],
                [InlineKeyboardButton(text=words["agree"], callback_data="paypdf:" + order.id)]]
        if self.settings.support:
            rows.append([_link(words["support"], self.settings.support)])
        details = words["offer"].format(amount=order.amount) + "\n\n" + words["retention"]
        await message.answer(details + f'\n\n{words["order"]}: {order.id}', reply_markup=_kb(rows))

    def attach(self, router, *, permits):
        @router.message(Command("terms"), F.chat.type == "private")
        async def terms(message: Message):
            lang = _language(message.from_user)
            words = MESSAGES[lang]
            url = self.settings.terms
            await message.answer(words["terms"] if url else words["unavailable"],
                                 reply_markup=_kb([[_link(words["terms"], url)]]) if url else None)

        @router.message(Command("paysupport", "support"), F.chat.type == "private")
        async def support(message: Message):
            lang = _language(message.from_user)
            words = MESSAGES[lang]
            await message.answer(words["support_text"] + "\n\n" + words["recovery"],
                                 reply_markup=self.support_keyboard(lang))

        @router.message(Command("mypdf"), F.chat.type == "private")
        async def recover(message: Message):
            if not _private(message):
                return
            lang = _language(message.from_user)
            key = (message.text or "").partition(" ")[2].strip()
            if key and not ORDER_ID.fullmatch(key):
                await message.answer(MESSAGES[lang]["none"], reply_markup=self.support_keyboard(lang))
                return
            await self.deliver(message, message.from_user.id, key or None, lang)

        @router.callback_query(F.data.startswith("paypdf:"))
        async def payment_callback(query: CallbackQuery):
            message = query.message
            lang = _language(query.from_user)
            oid = query.data.removeprefix("paypdf:")
            if not isinstance(message, Message) or message.chat.type != "private" or message.chat.id != query.from_user.id:
                await query.answer(MESSAGES[lang]["invalid"], show_alert=True)
                return
            await query.answer()
            if not self.store or not permits(query.from_user.id) or not ORDER_ID.fullmatch(oid):
                await message.answer(MESSAGES[lang]["unavailable"])
                return
            try:
                order = await asyncio.to_thread(self.store.get, oid, query.from_user.id)
                if order is None:
                    await message.answer(MESSAGES[lang]["invalid"])
                    return
                lang = order.lang
                active, amount = await self.mode()
                words = MESSAGES[lang]
                if active is None:
                    await message.answer(words["unavailable"], reply_markup=self.support_keyboard(lang))
                    return
                if active and amount != order.amount:
                    await message.answer(words["price_changed"], reply_markup=self.support_keyboard(lang))
                    return
                if not active or order.terms != self.settings.terms:
                    await message.answer(words["invalid"], reply_markup=self.support_keyboard(lang))
                    return
                issued = await asyncio.to_thread(self.store.issue, oid, query.from_user.id, amount, order.terms)
                if not issued:
                    await message.answer(MESSAGES[lang]["invalid"])
                    return
                await message.answer_invoice(
                    title=words["title"], description=words["description"] + f' {words["order"]}: {issued.id}',
                    payload=issued.id, currency=CURRENCY, provider_token="",
                    prices=[LabeledPrice(label=words["title"], amount=issued.amount)],
                    start_parameter="pdf-" + issued.id,
                )
            except (OSError, sqlite3.Error, TelegramAPIError) as exc:
                self.log.warning("Invoice could not be sent (%s)", type(exc).__name__)
                await message.answer(MESSAGES[lang]["unavailable"], reply_markup=self.support_keyboard(lang))

        @router.pre_checkout_query()
        async def approve(query: PreCheckoutQuery):
            lang = _language(query.from_user)
            yes = False
            if (self.store and self.settings.enabled and self.settings.can_invoice() and permits(query.from_user.id)
                    and ORDER_ID.fullmatch(query.invoice_payload)):
                try:
                    order = await asyncio.to_thread(self.store.get, query.invoice_payload, query.from_user.id)
                    if order:
                        lang = order.lang
                        yes = await asyncio.to_thread(
                            self.store.approve, query.invoice_payload, query.from_user.id, query.currency,
                            query.total_amount, query.id,
                        )
                except (OSError, sqlite3.Error) as exc:
                    self.log.warning("Checkout ledger error (%s)", type(exc).__name__)
            await query.answer(ok=yes, error_message=None if yes else MESSAGES[lang]["invalid"])

        @router.message(F.successful_payment)
        async def successful(message: Message):
            if not _private(message):
                return
            payment = message.successful_payment
            lang = _language(message.from_user)
            if not self.store or not ORDER_ID.fullmatch(payment.invoice_payload):
                await message.answer(MESSAGES[lang]["delivery_failed"], reply_markup=self.support_keyboard(lang))
                return
            async with self.delivery_lock:
                try:
                    settled = await asyncio.to_thread(
                        self.store.settle, payment.invoice_payload, message.from_user.id,
                        payment.currency, payment.total_amount, payment.telegram_payment_charge_id,
                    )
                except (OSError, sqlite3.Error) as exc:
                    self.log.warning("Settlement ledger error (%s)", type(exc).__name__)
                    settled = None
                if not settled:
                    await message.answer(MESSAGES[lang]["delivery_failed"], reply_markup=self.support_keyboard(lang))
                    return
                order, deliver = settled
                if deliver:
                    await self.deliver(message, message.from_user.id, order.id, order.lang)

        @router.message(F.refunded_payment)
        async def refunded(message: Message):
            if not _private(message) or not self.store:
                return
            payment = message.refunded_payment
            if ORDER_ID.fullmatch(payment.invoice_payload):
                try:
                    await asyncio.to_thread(self.store.mark_refunded, payment.invoice_payload, message.from_user.id,
                                            payment.currency, payment.total_amount, payment.telegram_payment_charge_id)
                except (OSError, sqlite3.Error) as exc:
                    self.log.warning("Refund ledger error (%s)", type(exc).__name__)

    async def deliver(self, message, user, key, lang):
        words = MESSAGES[lang]
        try:
            receipt = await asyncio.to_thread(self.store.receipt, user, key) if self.store else None
            if not receipt:
                await message.answer(words["none"], reply_markup=self.support_keyboard(lang))
                return
            order,data = receipt
            lang = order.lang
            words = MESSAGES[lang]
            caption = f'{words["order"]}: {order.id}\n\n{words["paid"]}'
            if data is None:
                await message.answer(caption + "\n\n" + words["delivery_failed"],
                                     reply_markup=self.support_keyboard(lang))
                return
            try:
                await message.answer_document(BufferedInputFile(data, filename="Numerology-portrait.pdf"),
                                              caption=caption, reply_markup=self.support_keyboard(lang))
            except Exception:
                if self.metrics:
                    self.metrics.pdf_failed += 1
                raise
            if self.metrics:
                self.metrics.pdf_delivered += 1
            await asyncio.to_thread(self.store.mark_delivered, user, order.id)
        except (OSError, sqlite3.Error, TelegramAPIError) as exc:
            self.log.warning("PDF delivery interrupted (%s)", type(exc).__name__)
            await message.answer(words["delivery_failed"], reply_markup=self.support_keyboard(lang))
