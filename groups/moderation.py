import logging
import re
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.filters import ChatMemberUpdatedFilter, IS_NOT_MEMBER, MEMBER
from aiogram.types import ChatMemberUpdated, ChatPermissions, Message

router = Router()

# Хранилище всех участников, которые писали в группе (для команды «созвать всех»)
# chat_id -> {user_id: full_name}
group_members: dict[int, dict[int, str]] = {}


def parse_mute_duration(arg: str) -> int | None:
    """Парсит время мута: 30, 30с, 5м, 5m, 2ч, 2h, 1д, 1d."""
    match = re.fullmatch(
        r"(\d+)\s*(s|с|sec|сек|m|м|min|мин|h|ч|hour|час|d|д|day|дн|дней)?",
        arg.strip().lower(),
    )
    if not match:
        return None
    value = int(match.group(1))
    unit = match.group(2)
    if not unit or unit in ("s", "с", "sec", "сек"):
        return value
    if unit in ("m", "м", "min", "мин"):
        return value * 60
    if unit in ("h", "ч", "hour", "час"):
        return value * 3600
    if unit in ("d", "д", "day", "дн", "дней"):
        return value * 86400
    return None


def format_mute_duration(seconds: int) -> str:
    if seconds >= 86400 and seconds % 86400 == 0:
        return f"{seconds // 86400} дн."
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} ч."
    if seconds >= 60 and seconds % 60 == 0:
        return f"{seconds // 60} мин."
    return f"{seconds} сек."


async def _is_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


# 1. Когда бота добавляют в группу — он сам просит сделать его админом и дать права
@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_NOT_MEMBER >> MEMBER))
async def on_bot_added_to_group(event: ChatMemberUpdated, bot: Bot):
    if event.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    text = (
        "👋 Привет! Спасибо, что добавили меня в группу!\n\n"
        "Чтобы я мог модерировать чат (<b>бан</b>, <b>мут</b>, <b>созвать всех</b>), "
        "пожалуйста, <b>сделайте меня администратором</b> и выдайте <b>все права</b> "
        "(особенно: удаление сообщений и блокировка пользователей).\n\n"
        "<b>Команды (ответом на сообщение):</b>\n"
        "• <code>бан</code> — забанить пользователя\n"
        "• <code>мут [время]</code> — замутить (например: <code>мут 10м</code>, <code>мут 1ч</code>, <code>мут 30с</code>)\n"
        "• <code>размут</code> — снять мут\n"
        "• <code>созвать всех</code> — упомянуть всех участников группы"
    )
    try:
        await bot.send_message(event.chat.id, text, parse_mode="HTML")
    except Exception as e:
        logging.warning(f"Не удалось отправить приветствие в группу {event.chat.id}: {e}")


# 2. Запоминаем участников группы для команды «созвать всех»
@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def track_and_moderate(message: Message, bot: Bot):
    if message.from_user and not message.from_user.is_bot:
        members = group_members.setdefault(message.chat.id, {})
        members[message.from_user.id] = message.from_user.full_name

    if not message.text:
        return

    text = message.text.strip()
    text_lower = text.lower()
    chat_id = message.chat.id
    sender = message.from_user
    if not sender:
        return

    # --- Команда: бан (ответом на сообщение) ---
    if text_lower == "бан":
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя, которого нужно забанить.")
            return

        if not await _is_admin(bot, chat_id, sender.id):
            await message.reply("⛔️ Команда <b>бан</b> доступна только администраторам.", parse_mode="HTML")
            return

        target = message.reply_to_message.from_user
        try:
            await bot.ban_chat_member(chat_id=chat_id, user_id=target.id)
            await message.reply(
                f"🚫 Пользователь <b>{target.full_name}</b> забанен.",
                parse_mode="HTML",
            )
        except Exception as e:
            logging.warning(f"Ошибка при бане: {e}")
            await message.reply(
                "❌ Не удалось забанить. Проверь, что я администратор с правом блокировки пользователей."
            )
        return

    # --- Команда: мут [время] (ответом на сообщение) ---
    if text_lower == "мут" or text_lower.startswith("мут "):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply(
                "❗️ Ответь на сообщение пользователя и напиши <code>мут [время]</code>\n"
                "Примеры: <code>мут 30с</code>, <code>мут 10м</code>, <code>мут 2ч</code>, <code>мут 1д</code>",
                parse_mode="HTML",
            )
            return

        if not await _is_admin(bot, chat_id, sender.id):
            await message.reply("⛔️ Команда <b>мут</b> доступна только администраторам.", parse_mode="HTML")
            return

        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            # По умолчанию 1 час
            seconds = 3600
        else:
            seconds = parse_mute_duration(parts[1])
            if seconds is None or seconds < 30:
                await message.reply(
                    "❗️ Неверный формат времени (минимум 30 сек).\n"
                    "Примеры: <code>мут 30с</code>, <code>мут 10м</code>, <code>мут 2ч</code>, <code>мут 1д</code>",
                    parse_mode="HTML",
                )
                return

        target = message.reply_to_message.from_user
        until_date = int(time.time()) + seconds
        try:
            await bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=target.id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=until_date,
            )
            await message.reply(
                f"🔇 Пользователь <b>{target.full_name}</b> замьючен на <b>{format_mute_duration(seconds)}</b>.",
                parse_mode="HTML",
            )
        except Exception as e:
            logging.warning(f"Ошибка при муте: {e}")
            await message.reply(
                "❌ Не удалось выдать мут. Проверь, что я администратор с правом ограничения пользователей."
            )
        return

    # --- Команда: размут (ответом на сообщение) ---
    if text_lower == "размут":
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя, которого нужно размутить.")
            return

        if not await _is_admin(bot, chat_id, sender.id):
            await message.reply("⛔️ Команда <b>размут</b> доступна только администраторам.", parse_mode="HTML")
            return

        target = message.reply_to_message.from_user
        try:
            await bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=target.id,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_audios=True,
                    can_send_documents=True,
                    can_send_photos=True,
                    can_send_videos=True,
                    can_send_video_notes=True,
                    can_send_voice_notes=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True,
                ),
            )
            await message.reply(
                f"🔊 Мут с пользователя <b>{target.full_name}</b> снят!",
                parse_mode="HTML",
            )
        except Exception as e:
            logging.warning(f"Ошибка при размуте: {e}")
            await message.reply("❌ Не удалось снять мут. Проверь мои права администратора.")
        return
