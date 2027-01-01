import html
import logging
import re

import aiohttp
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

router = Router()

# Словарь популярных названий и сокращений валют
CURRENCY_ALIASES: dict[str, str] = {
    "usd": "USD", "доллар": "USD", "долларов": "USD", "доллара": "USD", "бакс": "USD", "баксов": "USD", "$": "USD",
    "eur": "EUR", "евро": "EUR", "€": "EUR",
    "rub": "RUB", "руб": "RUB", "рубль": "RUB", "рубля": "RUB", "рублей": "RUB", "₽": "RUB",
    "kzt": "KZT", "тенге": "KZT", "тг": "KZT", "₸": "KZT",
    "uah": "UAH", "грн": "UAH", "гривна": "UAH", "гривен": "UAH", "₴": "UAH",
    "byn": "BYN", "бел": "BYN", "белруб": "BYN",
    "gbp": "GBP", "фунт": "GBP", "фунтов": "GBP", "£": "GBP",
    "cny": "CNY", "юань": "CNY", "юаней": "CNY", "¥": "CNY",
    "try": "TRY", "лира": "TRY", "лир": "TRY",
    "uzs": "UZS", "сум": "UZS", "сумов": "UZS",
    "jpy": "JPY", "иена": "JPY", "йена": "JPY",
    "chf": "CHF", "франк": "CHF",
    "pln": "PLN", "злотый": "PLN", "злотых": "PLN",
    "aed": "AED", "дирхам": "AED",
    "ton": "TON", "тон": "TON",
    "btc": "BTC", "биток": "BTC", "биткоин": "BTC",
    "eth": "ETH", "эфир": "ETH",
    "usdt": "USDT",
}


def resolve_currency(name: str) -> str:
    cleaned = name.strip().lower()
    return CURRENCY_ALIASES.get(cleaned, cleaned.upper())


async def fetch_rate(from_cur: str, to_cur: str) -> float | None:
    """Получает актуальный курс валют через open.er-api.com (без ключа)."""
    url = f"https://open.er-api.com/v6/latest/{from_cur}"
    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=15) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            if data.get("result") != "success":
                return None
            rates = data.get("rates", {})
            return rates.get(to_cur)


async def process_curs_request(message: Message):
    if not message.text:
        return

    text = message.text.strip()
    # Поддерживаем форматы:
    # .curs USD в RUB
    # .curs 100 доллар в тенге
    # .curs 50.5 eur в kzt
    match = re.fullmatch(
        r"\.curs\s+(?:(\d+(?:[.,]\d+)?)\s+)?([a-zA-Zа-яА-ЯёЁ$€₽₸₴£¥]+)\s+(?:в|to|in)\s+([a-zA-Zа-яА-ЯёЁ$€₽₸₴£¥]+)",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        await message.reply(
            "💱 <b>Конвертер валют</b>\n\n"
            "Примеры:\n"
            "• <code>.curs USD в KZT</code>\n"
            "• <code>.curs 100 доллар в тенге</code>\n"
            "• <code>.curs 5000 руб в usd</code>",
            parse_mode="HTML",
        )
        return

    amount_str, from_raw, to_raw = match.groups()
    amount = float(amount_str.replace(",", ".")) if amount_str else 1.0
    from_cur = resolve_currency(from_raw)
    to_cur = resolve_currency(to_raw)

    try:
        rate = await fetch_rate(from_cur, to_cur)
        if rate is None:
            await message.reply(
                f"❌ Не удалось найти курс для пары <b>{html.escape(from_cur)} → {html.escape(to_cur)}</b>.",
                parse_mode="HTML",
            )
            return

        result = amount * rate
        await message.reply(
            f"💱 <b>{amount:g} {html.escape(from_cur)}</b> = <b>{result:,.2f} {html.escape(to_cur)}</b>\n"
            f"<i>Курс: 1 {html.escape(from_cur)} = {rate:,.4f} {html.escape(to_cur)}</i>",
            parse_mode="HTML",
        )
    except Exception as e:
        logging.exception(f"Ошибка в .curs: {e}")
        await message.reply("❌ Ошибка при получении курса валют. Попробуй чуть позже.")


# Личные чаты (Telegram Business)
@router.business_message(F.text.func(lambda t: bool(t) and t.strip().lower().startswith(".curs")))
async def cmd_curs_business(message: Message):
    await process_curs_request(message)


# Группы и личка с ботом
@router.message(
    F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP, ChatType.PRIVATE}),
    F.text.func(lambda t: bool(t) and t.strip().lower().startswith(".curs")),
)
async def cmd_curs_group(message: Message):
    await process_curs_request(message)
