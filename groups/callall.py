import asyncio
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.types import Message

from groups.moderation import group_members

router = Router()


async def _is_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


@router.message(
    F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}),
    F.text.lower().in_({"созвать всех", "созвать", "all", "@all"}),
)
async def cmd_call_all(message: Message, bot: Bot):
    chat_id = message.chat.id
    sender = message.from_user
    if not sender:
        return

    if not await _is_admin(bot, chat_id, sender.id):
        await message.reply("⛔️ Команда <b>созвать всех</b> доступна только администраторам.", parse_mode="HTML")
        return

    # Собираем всех админов + всех, кто писал в чат с момента запуска бота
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

    # Отправляем упоминания пачками по 5 человек, чтобы Telegram не обрезал уведомления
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
