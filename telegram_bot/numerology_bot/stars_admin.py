"""Operator-only, explicit commands. Run on the same private persistent volume."""
from __future__ import annotations

import argparse
import asyncio

from aiogram import Bot

from numerology_bot.__main__ import configuration
from numerology_bot.stars import CURRENCY, Orders
from numerology_bot.stars_flow import ORDER_ID


async def run(args):
    if not ORDER_ID.fullmatch(args.order) or args.buyer <= 0:
        raise ValueError("Invalid order or buyer")
    store = Orders.from_env()
    if not store:
        raise ValueError("Payment storage is not configured")
    order = store.get(args.order,args.buyer)
    if not order:
        raise ValueError("No matching order")
    if args.command == "status":
        print(f"{order.id}: {order.state}; {order.amount} XTR")
        return
    if args.command == "abandon":
        if args.confirm != "CHECKED-NO-CHARGE-" + args.order:
            raise ValueError("Confirm only after reconciling Telegram transactions")
        if not store.confirm_abandoned(order.id, order.user):
            raise ValueError("Order is not an expired approved checkout")
        print("Approved checkout abandoned; no Stars moved.")
        return
    if args.confirm != "REFUND-" + args.order:
        raise ValueError("Explicit refund confirmation required")
    details = store.refund_details(order.id)
    if not details or details[0] != args.buyer:
        raise ValueError("No paid charge eligible for refund")
    token, _ = configuration()
    async with Bot(token) as bot:
        if not await bot.refund_star_payment(user_id=details[0], telegram_payment_charge_id=details[1]):
            raise ValueError("Telegram did not confirm refund")
    store.mark_refunded(order.id, order.user, CURRENCY, order.amount, details[1])
    print("Telegram confirmed refund.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "refund", "abandon"))
    parser.add_argument("--order", required=True)
    parser.add_argument("--buyer", type=int, required=True)
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - never expose tokens or payment artifacts.
        print(f"Not confirmed ({type(error).__name__}). Reconcile Telegram before retrying.")
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
