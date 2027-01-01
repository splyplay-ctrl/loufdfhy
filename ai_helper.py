import html
import logging
import os
import re
import sqlite3

import aiohttp
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

router = Router()

# Настройки из Railway Variables
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_API_URL = os.getenv("AI_API_URL", "https://api.openai.com/v1/chat/completions")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")

# Путь к Railway Volume (по умолчанию /data)
VOLUME_DIR = os.getenv("VOLUME_PATH", "/data")
os.makedirs(VOLUME_DIR, exist_ok=True)
DB_PATH = os.path.join(VOLUME_DIR, "ai_cache.db")

# Готовые шаблоны для .ai (можно вызывать: .ai шаблон [название] [текст])
AI_TEMPLATES: dict[str, str] = {
    "кратко": "Сделай краткий и понятный пересказ этого текста в 3-5 пунктах:

{text}",
    "исправь": "Исправь орфографические, пунктуационные и грамматические ошибки в тексте. Верни только исправленный вариант:

{text}",
    "код": "Напиши чистый, рабочий код с краткими комментариями для следующей задачи:

{text}",
    "поясни": "Объясни максимально простыми словами, как для школьника:

{text}",
    "ответ": "Придумай вежливый, краткий и естественный ответ на это сообщение:

{text}",
    "идея": "Предложи 5 креативных и рабочих идей по следующей теме:

{text}",
    "перевод": "Переведи этот текст на русский язык (если он на русском — переведи на английский):

{text}",
}


def init_db():
    """Создаёт таблицу кэша в Railway Volume, если её ещё нет."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_cache (
                query_key TEXT PRIMARY KEY,
                original_query TEXT,
                response_text TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


init_db()


def normalize_query(text: str) -> str:
    """Нормализует запрос для точного попадания в кэш."""
    cleaned = re.sub(r"[^\w\s]", "", text.lower(), flags=re.UNICODE)
    return " ".join(cleaned.split())


def get_cached_answer(query_key: str) -> str | None:
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT response_text FROM ai_cache WHERE query_key = ?",
            (query_key,),
        )
        row = cur.fetchone()
        return row[0] if row else None


def save_cached_answer(query_key: str, original_query: str, answer: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (query_key, original_query, response_text)
            VALUES (?, ?, ?)
            """,
            (query_key, original_query, answer),
        )
        conn.commit()


async def ask_ai_api(prompt: str) -> str | None:
    if not AI_API_KEY:
        return None

    headers = {
        "Authorization": f"Bearer {AI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "Ты краткий, полезный и дружелюбный ИИ-помощник в Telegram. Отвечай по делу на русском языке.",
            },
            {"role": "user", "content": prompt},
        ],
        "max_tokens": 700,
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(AI_API_URL, headers=headers, json=payload, timeout=30) as resp:
            if resp.status != 200:
                err_text = await resp.text()
                logging.error(f"AI API error {resp.status}: {err_text}")
                return None
            data = await resp.json()
            return data["choices"][0]["message"]["content"].strip()


async def process_ai_request(message: Message):
    if not message.text:
        return

    raw = message.text.strip()
    parts = raw.split(maxsplit=1)

    if len(parts) < 2 or not parts[1].strip():
        templates_list = "\n".join(f"• <code>{k}</code>" for k in AI_TEMPLATES)
        await message.reply(
            "🤖 <b>Как пользоваться ИИ:</b>\n\n"
            "• <code>.ai [вопрос]</code> — обычный запрос (ответы кэшируются в Railway Volume)\n"
            "• <code>.ai шаблоны</code> — список готовых шаблонов\n"
            "• <code>.ai шаблон [название] [текст]</code> — запуск по шаблону\n\n"
            f"<b>Доступные шаблоны:</b>\n{templates_list}",
            parse_mode="HTML",
        )
        return

    prompt_raw = parts[1].strip()
    prompt_lower = prompt_raw.lower()

    # Показать список готовых шаблонов
    if prompt_lower in ("шаблоны", "список шаблонов"):
        lines = ["📋 <b>Готовые шаблоны для .ai:</b>\n"]
        for name, tpl in AI_TEMPLATES.items():
            desc = tpl.split(":", 1)[0]
            lines.append(f"• <code>.ai шаблон {name} [текст]</code> — {html.escape(desc)}")
        await message.reply("\n".join(lines), parse_mode="HTML")
        return

    # Запуск по готовому шаблону
    if prompt_lower.startswith("шаблон "):
        tpl_parts = prompt_raw.split(maxsplit=2)
        if len(tpl_parts) < 3:
            await message.reply(
                "❗️ Формат: <code>.ai шаблон [название] [текст]</code>\n"
                "Список шаблонов: <code>.ai шаблоны</code>",
                parse_mode="HTML",
            )
            return
        tpl_name = tpl_parts[1].strip().lower()
        tpl_text = tpl_parts[2].strip()
        if tpl_name not in AI_TEMPLATES:
            await message.reply(
                f"ℹ️ Шаблон <code>{html.escape(tpl_name)}</code> не найден. Напиши <code>.ai шаблоны</code>.",
                parse_mode="HTML",
            )
            return
        prompt = AI_TEMPLATES[tpl_name].format(text=tpl_text)
    else:
        prompt = prompt_raw

    query_key = normalize_query(prompt)

    # 1. Проверяем кэш в Railway Volume
    cached = get_cached_answer(query_key)
    if cached:
        await message.reply(
            f"⚡ <b>Ответ из кэша:</b>\n\n{html.escape(cached)}",
            parse_mode="HTML",
        )
        return

    if not AI_API_KEY:
        await message.reply("⚠️ <code>AI_API_KEY</code> не задан в Variables на Railway.", parse_mode="HTML")
        return

    # 2. Если в кэше нет — спрашиваем ИИ и сохраняем в базу
    wait_msg = await message.reply("🤖 Думаю...")
    try:
        answer = await ask_ai_api(prompt)
        if not answer:
            await wait_msg.edit_text("❌ Не удалось получить ответ от ИИ. Проверь ключ и лимиты API.")
            return

        save_cached_answer(query_key, prompt, answer)

        await wait_msg.edit_text(
            f"🤖 <b>Ответ ИИ:</b>\n\n{html.escape(answer)}",
            parse_mode="HTML",
        )
    except Exception as e:
        logging.exception(f"Ошибка в .ai: {e}")
        try:
            await wait_msg.edit_text("❌ Ошибка при обращении к ИИ.")
        except Exception:
            pass


# Личные чаты (Telegram Business)
@router.business_message(F.text.func(lambda t: bool(t) and t.strip().lower().startswith(".ai")))
async def cmd_ai_business(message: Message):
    await process_ai_request(message)


# Группы и личка с ботом
@router.message(
    F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP, ChatType.PRIVATE}),
    F.text.func(lambda t: bool(t) and t.strip().lower().startswith(".ai")),
)
async def cmd_ai_group(message: Message):
    await process_ai_request(message)
