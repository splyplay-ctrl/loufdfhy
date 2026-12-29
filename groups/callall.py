import asyncio
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

from groups.moderation import get_user_rank, group_members

router = Router()


@router.message(
    F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}),
    F.text.func(lambda t: bool(t) and t.strip().lower() in {"созвать всех", "созвать", "all", "@all", "общий сбор"}),
)
async def cmd_call_all(message: Message, bot: Bot):
    chat_id = message.chat.id
    sender = message.from_user
    if not sender:
        return

    if await get_user_rank(bot, chat_id, sender.id) < 1:
        await message.reply("⛔️ Команда <b>созвать всех</b> доступна только модераторам и админам.", parse_mode="HTML")
        return

    # Собираем всех админов + всех, кто писал в чат после запуска бота
    mentions: dict[int, str] = {}
    try:
        admins = await bot.get_chat_administrators(chat_id)
        for adm in admins:
            if not adm.user.is_bot:
                mentions[adm.user.id] = adm.user.full_name
    except Exception as e:
        logging.warning(f"Не удалось получить список админов: {e}")

    for uid, name in group_members.get(chat_id, {}).items():
        mentions[uid] = name

    if not mentions:
        await message.reply("ℹ️ Пока нет известных участников для упоминания.")
        return

    items = list(mentions.items())
    chunk_size = 5
    for i in range(0, len(items), chunk_size):
        chunk = items[i:i + chunk_size]
        text = "📢 <b>Общий сбор!</b>\n" + " ".join(
            f'<a href="tg://user?id={uid}">{html.escape(name)}</a>'
            for uid, name in chunk
        )
        try:
            await message.answer(text, parse_mode="HTML")
            await asyncio.sleep(0.5)
        except Exception as e:
            logging.warning(f"Ошибка при созыве участников: {e}")
            break
