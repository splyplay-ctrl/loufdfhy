import html
import logging
import re
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.filters import ChatMemberUpdatedFilter, IS_NOT_MEMBER, MEMBER
from aiogram.types import ChatMemberUpdated, ChatPermissions, Message

router = Router()

# Хранилище всех участников, которые писали в группе (для созыва и статистики)
# chat_id -> {user_id: full_name}
group_members: dict[int, dict[int, str]] = {}

# Статистика сообщений: chat_id -> {user_id: count}
message_stats: dict[int, dict[int, int]] = {}

# Награды: chat_id -> {user_id: [str, ...]}
user_awards: dict[int, dict[int, list[str]]] = {}

# Префиксы / роли (задел на будущее): chat_id -> {user_id: str}
user_prefixes: dict[int, dict[int, str]] = {}

# Система модерации (ранги 1..5): chat_id -> {user_id: level}
# 1 — Мл. модератор (мут, размут)
# 2 — Модератор (варны, кик)
# 3 — Ст. модератор (бан, правила)
# 4 — Зам. создателя (назначение staff 1-3, лимит варнов, награды)
# 5 — Создатель чата (может всё)
staff_ranks: dict[int, dict[int, int]] = {}

RANK_NAMES = {
    0: "Участник",
    1: "Мл. модератор",
    2: "Модератор",
    3: "Ст. модератор",
    4: "Зам. создателя",
    5: "Создатель чата",
}

# Варны (предупреждения):
# chat_id -> {user_id: count}
user_warns: dict[int, dict[int, int]] = {}
# chat_id -> max_warns (по умолчанию 3)
warn_limits: dict[int, int] = {}

# Правила чата: chat_id -> str
chat_rules: dict[int, str] = {}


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


async def get_user_rank(bot: Bot, chat_id: int, user_id: int) -> int:
    """Возвращает ранг пользователя (0..5) с учётом прав Telegram и системы модерации."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        if member.status == ChatMemberStatus.CREATOR:
            return 5
        local_rank = staff_ranks.get(chat_id, {}).get(user_id, 0)
        if member.status == ChatMemberStatus.ADMINISTRATOR and local_rank < 3:
            return 3
        return local_rank
    except Exception:
        return staff_ranks.get(chat_id, {}).get(user_id, 0)


# 1. Когда бота добавляют в группу — он сам просит сделать его админом и дать все права
@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_NOT_MEMBER >> MEMBER))
async def on_bot_added_to_group(event: ChatMemberUpdated, bot: Bot):
    if event.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    text = (
        "👋 Привет! Спасибо, что добавили меня в группу!\n\n"
        "Чтобы я мог модерировать чат, пожалуйста, <b>сделайте меня администратором</b> "
        "и выдайте <b>все права</b> (особенно: удаление сообщений, блокировка и ограничение пользователей).\n\n"
        "<b>Основные команды:</b>\n"
        "• <code>бан</code> / <code>кик</code> / <code>мут [время]</code> / <code>размут</code> (ответом на сообщение)\n"
        "• <code>варн</code> / <code>снять варн</code> / <code>лимит варнов [число]</code>\n"
        "• <code>модер [1-5]</code> (ответом) — назначить ранг модерации\n"
        "• <code>наградить [текст]</code> (ответом) — выдать награду\n"
        "• <code>профиль</code> — твой профиль (или ответом — профиль человека)\n"
        "• <code>статы</code> / <code>статистика</code> — топ по сообщениям\n"
        "• <code>!правила</code> / <code>установить правила [текст]</code>\n"
        "• <code>созвать всех</code> — упомянуть участников группы"
    )
    try:
        await bot.send_message(event.chat.id, text, parse_mode="HTML")
    except Exception as e:
        logging.warning(f"Не удалось отправить приветствие в группу {event.chat.id}: {e}")


# 2. Основной обработчик сообщений в группах: учёт статистики + все команды модерации
@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def track_and_moderate(message: Message, bot: Bot):
    chat_id = message.chat.id
    sender = message.from_user

    # Запоминаем участника и считаем сообщения
    if sender and not sender.is_bot:
        group_members.setdefault(chat_id, {})[sender.id] = sender.full_name
        stats = message_stats.setdefault(chat_id, {})
        stats[sender.id] = stats.get(sender.id, 0) + 1

    if not message.text or not sender:
        return

    text = message.text.strip()
    text_lower = text.lower()

    # ============================================================
    # КОМАНДЫ БЕЗ ОБЯЗАТЕЛЬНОГО ОТВЕТА НА СООБЩЕНИЕ
    # ============================================================

    # --- !правила / правила ---
    if text_lower in ("!правила", "правила"):
        rules = chat_rules.get(chat_id)
        if not rules:
            await message.reply(
                "📜 Правила этого чата ещё не установлены.\n"
                "Модератор (ранг 3+) может задать их командой:\n"
                "<code>установить правила [текст]</code>",
                parse_mode="HTML",
            )
        else:
            await message.reply(f"📜 <b>Правила чата:</b>\n\n{html.escape(rules)}", parse_mode="HTML")
        return

    # --- установить правила [текст] (ранг 3+) ---
    if text_lower.startswith(("установить правила ", "!установить правила ", "задать правила ")):
        if await get_user_rank(bot, chat_id, sender.id) < 3:
            await message.reply("⛔️ Устанавливать правила может только <b>Ст. модератор (3+)</b> или админ.", parse_mode="HTML")
            return
        parts = text.split(maxsplit=2)
        if len(parts) < 3 or not parts[2].strip():
            await message.reply("❗️ Формат: <code>установить правила [текст]</code>", parse_mode="HTML")
            return
        chat_rules[chat_id] = parts[2].strip()
        await message.reply("✅ <b>Правила чата обновлены!</b> Посмотреть: <code>!правила</code>", parse_mode="HTML")
        return

    # --- лимит варнов [число] / .varn [число] (ранг 4+) ---
    if text_lower.startswith(("лимит варнов ", "варн лимит ", ".varn ", ".варн ")):
        if await get_user_rank(bot, chat_id, sender.id) < 4:
            await message.reply("⛔️ Менять лимит варнов может только <b>Зам. создателя (4+)</b> или создатель чата.", parse_mode="HTML")
            return
        arg = text.split()[-1]
        if not arg.isdigit() or int(arg) < 1:
            await message.reply("❗️ Укажи число от 1. Пример: <code>лимит варнов 3</code>", parse_mode="HTML")
            return
        warn_limits[chat_id] = int(arg)
        await message.reply(f"⚙️ Новый лимит предупреждений: <b>{arg}</b> (при достижении — бан).", parse_mode="HTML")
        return

    # --- статы / статистика ---
    if text_lower in ("статы", "статистика", "топ", "!статы"):
        stats = message_stats.get(chat_id, {})
        if not stats:
            await message.reply("ℹ️ Пока нет статистики сообщений.")
            return
        top_users = sorted(stats.items(), key=lambda x: x[1], reverse=True)[:15]
        members = group_members.get(chat_id, {})
        lines = ["📊 <b>Статистика чата (топ по сообщениям):</b>\n"]
        for i, (uid, count) in enumerate(top_users, start=1):
            name = html.escape(members.get(uid, f"ID {uid}"))
            lines.append(f"{i}. <b>{name}</b> — {count} сообщ.")
        await message.reply("\n".join(lines), parse_mode="HTML")
        return

    # --- профиль (можно просто написать или ответить на чужое сообщение) ---
    if text_lower in ("профиль", "!профиль", "мой профиль"):
        target = message.reply_to_message.from_user if (message.reply_to_message and message.reply_to_message.from_user) else sender
        rank = await get_user_rank(bot, chat_id, target.id)
        rank_title = RANK_NAMES.get(rank, "Участник")
        msg_count = message_stats.get(chat_id, {}).get(target.id, 0)
        warns = user_warns.get(chat_id, {}).get(target.id, 0)
        max_w = warn_limits.get(chat_id, 3)
        prefix = user_prefixes.get(chat_id, {}).get(target.id, "нет")
        awards = user_awards.get(chat_id, {}).get(target.id, [])
        awards_text = ", ".join(html.escape(a) for a in awards) if awards else "пока нет"

        profile_text = (
            f"👤 <b>Профиль: {html.escape(target.full_name)}</b>\n\n"
            f"• <b>Статус:</b> {rank_title} (ранг {rank})\n"
            f"• <b>Префикс:</b> {html.escape(prefix)}\n"
            f"• <b>Сообщений в чате:</b> {msg_count}\n"
            f"• <b>Варны:</b> {warns} / {max_w}\n"
            f"• <b>Награды:</b> {awards_text}"
        )
        await message.reply(profile_text, parse_mode="HTML")
        return

    # ============================================================
    # КОМАНДЫ, КОТОРЫЕ РАБОТАЮТ ОТВЕТОМ НА СООБЩЕНИЕ
    # ============================================================

    # --- модер [1-5] / staff [1-5] (назначить ранг модерации) ---
    if text_lower.startswith(("модер ", "ранг ", "staff ")):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя: <code>модер [0-5]</code>", parse_mode="HTML")
            return
        sender_rank = await get_user_rank(bot, chat_id, sender.id)
        if sender_rank < 4:
            await message.reply("⛔️ Назначать модерацию может только <b>Зам. создателя (4+)</b> или создатель чата.", parse_mode="HTML")
            return

        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip().isdigit():
            await message.reply("❗️ Укажи ранг от 0 до 5 (0 — снять). Пример: <code>модер 1</code>", parse_mode="HTML")
            return
        new_rank = int(parts[1].strip())
        if new_rank < 0 or new_rank > 5:
            await message.reply("❗️ Ранг должен быть от 0 до 5.")
            return
        if new_rank >= sender_rank and sender_rank < 5:
            await message.reply("⛔️ Нельзя выдать ранг выше или равный своему.")
            return

        target = message.reply_to_message.from_user
        if new_rank == 0:
            staff_ranks.get(chat_id, {}).pop(target.id, None)
            await message.reply(f"🔻 Пользователь <b>{html.escape(target.full_name)}</b> снят с модерации.", parse_mode="HTML")
        else:
            staff_ranks.setdefault(chat_id, {})[target.id] = new_rank
            await message.reply(
                f"🛡 Пользователю <b>{html.escape(target.full_name)}</b> выдан ранг: "
                f"<b>{new_rank} ({RANK_NAMES[new_rank]})</b>.",
                parse_mode="HTML",
            )
        return

    # --- наградить [текст] (ранг 4+) ---
    if text_lower.startswith(("наградить ", "награда ")):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя: <code>наградить [текст награды]</code>", parse_mode="HTML")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 4:
            await message.reply("⛔️ Выдавать награды может только <b>Зам. создателя (4+)</b> или создатель чата.", parse_mode="HTML")
            return
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.reply("❗️ Укажи текст награды. Пример: <code>наградить Лучший участник</code>", parse_mode="HTML")
            return
        award = parts[1].strip()
        target = message.reply_to_message.from_user
        user_awards.setdefault(chat_id, {}).setdefault(target.id, []).append(award)
        await message.reply(
            f"🏆 Пользователь <b>{html.escape(target.full_name)}</b> получил награду: <b>{html.escape(award)}</b>!",
            parse_mode="HTML",
        )
        return

    # --- варн / предупреждение (ранг 2+) ---
    if text_lower in ("варн", "предупреждение"):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя командой <code>варн</code>.", parse_mode="HTML")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 2:
            await message.reply("⛔️ Выдавать варны может только <b>Модератор (2+)</b>.", parse_mode="HTML")
            return

        target = message.reply_to_message.from_user
        warns_dict = user_warns.setdefault(chat_id, {})
        current = warns_dict.get(target.id, 0) + 1
        max_w = warn_limits.get(chat_id, 3)

        if current >= max_w:
            warns_dict[target.id] = 0
            try:
                await bot.ban_chat_member(chat_id=chat_id, user_id=target.id)
                await message.reply(
                    f"🚫 Пользователь <b>{html.escape(target.full_name)}</b> получил {current}/{max_w} варнов и был <b>забанен</b>!",
                    parse_mode="HTML",
                )
            except Exception as e:
                logging.warning(f"Ошибка при бане за варны: {e}")
                await message.reply("❌ Достигнут лимит варнов, но не удалось забанить (проверь права бота).")
        else:
            warns_dict[target.id] = current
            await message.reply(
                f"⚠️ Пользователь <b>{html.escape(target.full_name)}</b> получил предупреждение ({current}/{max_w}).",
                parse_mode="HTML",
            )
        return

    # --- снять варн (ранг 2+) ---
    if text_lower in ("снять варн", "разварн"):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя командой <code>снять варн</code>.", parse_mode="HTML")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 2:
            await message.reply("⛔️ Снимать варны может только <b>Модератор (2+)</b>.", parse_mode="HTML")
            return
        target = message.reply_to_message.from_user
        warns_dict = user_warns.setdefault(chat_id, {})
        current = warns_dict.get(target.id, 0)
        if current <= 0:
            await message.reply("ℹ️ У пользователя и так 0 варнов.")
            return
        warns_dict[target.id] = current - 1
        max_w = warn_limits.get(chat_id, 3)
        await message.reply(
            f"✅ У пользователя <b>{html.escape(target.full_name)}</b> снят 1 варн ({current - 1}/{max_w}).",
            parse_mode="HTML",
        )
        return

    # --- кик (ранг 2+) ---
    if text_lower == "кик":
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя, которого нужно кикнуть.")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 2:
            await message.reply("⛔️ Команда <b>кик</b> доступна только <b>Модератору (2+)</b>.", parse_mode="HTML")
            return
        target = message.reply_to_message.from_user
        try:
            await bot.ban_chat_member(chat_id=chat_id, user_id=target.id)
            await bot.unban_chat_member(chat_id=chat_id, user_id=target.id)
            await message.reply(f"👢 Пользователь <b>{html.escape(target.full_name)}</b> кикнут из чата.", parse_mode="HTML")
        except Exception as e:
            logging.warning(f"Ошибка при кике: {e}")
            await message.reply("❌ Не удалось кикнуть. Проверь, что я админ с правом блокировки.")
        return

    # --- бан (ранг 3+) ---
    if text_lower == "бан":
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя, которого нужно забанить.")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 3:
            await message.reply("⛔️ Команда <b>бан</b> доступна только <b>Ст. модератору (3+)</b>.", parse_mode="HTML")
            return
        target = message.reply_to_message.from_user
        try:
            await bot.ban_chat_member(chat_id=chat_id, user_id=target.id)
            await message.reply(f"🚫 Пользователь <b>{html.escape(target.full_name)}</b> забанен.", parse_mode="HTML")
        except Exception as e:
            logging.warning(f"Ошибка при бане: {e}")
            await message.reply("❌ Не удалось забанить. Проверь, что я администратор с правом блокировки.")
        return

    # --- мут [время] (ранг 1+) ---
    if text_lower == "мут" or text_lower.startswith("мут "):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply(
                "❗️ Ответь на сообщение пользователя и напиши <code>мут [время]</code>\n"
                "Примеры: <code>мут 30с</code>, <code>мут 10м</code>, <code>мут 2ч</code>, <code>мут 1д</code>",
                parse_mode="HTML",
            )
            return
        if await get_user_rank(bot, chat_id, sender.id) < 1:
            await message.reply("⛔️ Команда <b>мут</b> доступна только <b>Мл. модератору (1+)</b>.", parse_mode="HTML")
            return
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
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
                f"🔇 Пользователь <b>{html.escape(target.full_name)}</b> замьючен на <b>{format_mute_duration(seconds)}</b>.",
                parse_mode="HTML",
            )
        except Exception as e:
            logging.warning(f"Ошибка при муте: {e}")
            await message.reply("❌ Не удалось выдать мут. Проверь, что я администратор с правом ограничения пользователей.")
        return

    # --- размут (ранг 1+) ---
    if text_lower == "размут":
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply("❗️ Ответь на сообщение пользователя, которого нужно размутить.")
            return
        if await get_user_rank(bot, chat_id, sender.id) < 1:
            await message.reply("⛔️ Команда <b>размут</b> доступна только <b>Мл. модератору (1+)</b>.", parse_mode="HTML")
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
            await message.reply(f"🔊 Мут с пользователя <b>{html.escape(target.full_name)}</b> снят!", parse_mode="HTML")
        except Exception as e:
            logging.warning(f"Ошибка при размуте: {e}")
            await message.reply("❌ Не удалось снять мут. Проверь мои права администратора.")
        return
