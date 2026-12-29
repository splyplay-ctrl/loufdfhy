import asyncio
import html
import logging
import re
import time

from aiogram import Bot, F, Router
from aiogram.types import (
    BusinessMessagesDeleted,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

router = Router()

# Хранилища включённых режимов:
antimat_enabled: set[tuple[str, int]] = set()          # (bc_id, chat_id)
antimat_all_connections: set[str] = set()              # (bc_id)
antimute_enabled: set[tuple[str, int]] = set()         # (bc_id, chat_id)
muted_chats: dict[tuple[str, int], float | None] = {}  # (bc_id, chat_id) -> timestamp окончания или None

bc_owners: dict[str, int] = {}                         # bc_id -> owner_user_id
bc_user_chats: dict[str, int] = {}                     # bc_id -> user_chat_id (ЛС владельца для уведомлений)

# Кэш сообщений для отслеживания удалений и изменений:
# (bc_id, chat_id, message_id) -> {"name": str, "text": str}
message_cache: dict[tuple[str, int, int], dict[str, str]] = {}

# Игнор-листы: сообщения, которые редактировал/удалял сам бот (анимации, .bold, .italic, .spam, .tt, .vp и т.д.)
ignored_edits: set[tuple[str, int, int]] = set()       # (bc_id, chat_id, message_id)
ignored_deletes: set[tuple[str, int, int]] = set()     # (bc_id, chat_id, message_id)


def mark_edit_ignored(bc_id: str, chat_id: int, message_id: int) -> None:
    ignored_edits.add((bc_id, chat_id, message_id))


def mark_delete_ignored(bc_id: str, chat_id: int, message_id: int) -> None:
    ignored_deletes.add((bc_id, chat_id, message_id))


# Базовый фильтр мата
MAT_WORDS = [
    "хуй", "хуе", "хуя", "хуи",
    "пизд", "пезд",
    "еба", "ебл", "ебн", "ебу", "ёб", "ебан",
    "бля", "блят", "бляд",
    "сука", "суки", "сучк",
    "нахуй", "похуй", "заеб", "отъеб", "въеб",
]
MAT_REGEX = re.compile(r"(?i)\b(" + "|".join(MAT_WORDS) + r")")

# Описания команд (показываются при нажатии на маленькие инлайн-кнопки)
COMMAND_DESCRIPTIONS = {
    "cmd_mute": (
        "🔇 <b>.mute / .мут</b>\n\n"
        "Удаляет все сообщения собеседника в текущем чате.\n"
        "• Без времени — навсегда до <code>.unmute</code>\n"
        "• С таймером — например <code>.mute 30</code> (сек), <code>.мут 5m</code> (мин), <code>.мут 1ч</code> (часы)"
    ),
    "cmd_unmute": (
        "🔊 <b>.unmute / .размут</b>\n\n"
        "Снимает мут с собеседника в текущем чате."
    ),
    "cmd_antimat": (
        "🛡 <b>.antimat / .антимат</b>\n\n"
        "Включает или выключает автоудаление сообщений с матом в текущем чате."
    ),
    "cmd_antimat_all": (
        "🛡 <b>.antimat all / .антимат все</b>\n\n"
        "Включает или выключает автоудаление мата <b>во всех</b> подключённых чатах сразу."
    ),
    "cmd_spam": (
        "💬 <b>.spam / .спам</b>\n\n"
        "Отправляет нужное количество одинаковых сообщений.\n"
        "Формат: <code>.спам [кол-во] (текст)</code>\n"
        "Пример: <code>.спам 5 привет</code> (лимит: 50 шт.)"
    ),
    "cmd_antimute": (
        "♻️ <b>.antimute / .антимут</b>\n\n"
        "Включает/выключает режим: твои сообщения удаляются и сразу переписываются ботом от твоего лица."
    ),
    "cmd_type": (
        "⌨️ <b>.type / .печать</b>\n\n"
        "Анимация посимвольного ввода текста с курсором.\n"
        "Формат: <code>.type (текст)</code>"
    ),
    "cmd_bold": (
        "🅱️ <b>.bold / .жирный</b>\n\n"
        "Превращает твой текст в <b>жирный</b>.\n"
        "Формат: <code>.bold (текст)</code>"
    ),
    "cmd_italic": (
        "ℹ️ <b>.italic / .курсив</b>\n\n"
        "Превращает твой текст в <i>курсив</i>.\n"
        "Формат: <code>.italic (текст)</code>"
    ),
    "cmd_tt": (
        "🎵 <b>.tt / .тикток</b>\n\n"
        "Парсит и скачивает видео из TikTok без водяного знака и отправляет в чат.\n"
        "Формат: <code>.tt (ссылка на видео)</code>"
    ),
    "cmd_vp": (
        "⏱ <b>.vp</b>\n\n"
        "Отправляет исчезающее фото (автоудаление через указанное число секунд).\n"
        "Формат: прикрепи фото и напиши в подписи <code>.vp [секунды]</code>\n"
        "Пример: <code>.vp 5</code>"
    ),
    "cmd_vpsave": (
        "💾 <b>.vpsave</b>\n\n"
        "Сохраняет исчезающее фото/видео в твоё ЛС без таймера.\n"
        "Формат: ответь на фото/видео и напиши:\n"
        "• <code>.vpsave</code> — просто удалить твою команду\n"
        "• <code>.vpsave [текст]</code> — заменить твою команду на указанный текст"
    ),
}


# Парсер времени для .mute (например: 30, 30s, 30с, 5m, 5м, 2h, 2ч)
def parse_duration(arg: str) -> int | None:
    match = re.fullmatch(r"(\d+)\s*(s|с|sec|сек|m|м|min|мин|h|ч|hour|час)?", arg.lower())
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
    return None


def format_duration(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} ч."
    if seconds >= 60 and seconds % 60 == 0:
        return f"{seconds // 60} мин."
    return f"{seconds} сек."


def extract_content(message: Message) -> str:
    if message.text:
        return message.text
    if message.caption:
        return message.caption
    if message.photo:
        return "[Фото]"
    if message.video:
        return "[Видео]"
    if message.voice:
        return "[Голосовое сообщение]"
    if message.video_note:
        return "[Видеосообщение]"
    if message.sticker:
        return f"[Стикер {message.sticker.emoji or ''}]".strip()
    if message.document:
        return "[Документ]"
    if message.audio:
        return "[Аудио]"
    return "[Медиа/сообщение]"


# Меню «Список команд» с подкатегориями
def get_categories_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Взаимодействие",
                    callback_data="cat_interaction",
                    style="success",  # зелёный
                    icon_custom_emoji_id="5465132084982992158",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✨ Эффекты текста",
                    callback_data="cat_text_effects",
                    style="primary",  # синий
                )
            ],
            [
                InlineKeyboardButton(
                    text="🎬 Медиа / TikTok",
                    callback_data="cat_media",
                    style="success",  # зелёный
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data="back_to_start",
                    style="danger",  # красный/бордовый
                )
            ],
        ]
    )


def get_back_to_categories() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ К категориям",
                    callback_data="commands_menu",
                    style="danger",
                )
            ]
        ]
    )


# Сетка маленьких инлайн-кнопок (как на скриншоте) для «Взаимодействие»
def get_interaction_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=".mute", callback_data="cmd_mute", style="primary"),
                InlineKeyboardButton(text=".unmute", callback_data="cmd_unmute", style="success"),
                InlineKeyboardButton(text=".spam", callback_data="cmd_spam", style="danger"),
            ],
            [
                InlineKeyboardButton(text=".antimat", callback_data="cmd_antimat", style="success"),
                InlineKeyboardButton(text=".antimute", callback_data="cmd_antimute", style="primary"),
            ],
            [
                InlineKeyboardButton(text=".antimat all", callback_data="cmd_antimat_all", style="danger"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Назад", callback_data="commands_menu", style="danger"),
            ],
        ]
    )


@router.callback_query(F.data == "commands_menu")
async def open_commands_menu(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text(
        "📚 <b>Список команд</b>\n\nВыбери подкатегорию:",
        reply_markup=get_categories_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "cat_interaction")
async def open_interaction_category(callback: CallbackQuery):
    await callback.answer()
    text = (
        "👤 <b>Подкатегория: Взаимодействие</b>\n\n"
        "Нажми на кнопку команды, чтобы посмотреть описание:\n"
        "🔔 <i>Уведомления об удалённых и изменённых сообщениях работают автоматически.</i>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=get_interaction_keyboard(),
        parse_mode="HTML",
    )


# Универсальный обработчик нажатий на маленькие кнопки команд
@router.callback_query(F.data.startswith("cmd_"))
async def show_command_info(callback: CallbackQuery):
    desc = COMMAND_DESCRIPTIONS.get(callback.data)
    if not desc:
        await callback.answer("Описание пока не добавлено.", show_alert=True)
        return

    # Определяем, в какую категорию вернуть кнопку «Назад»
    if callback.data in ("cmd_type", "cmd_bold", "cmd_italic"):
        back_cb = "cat_text_effects"
    elif callback.data in ("cmd_tt", "cmd_vp", "cmd_vpsave"):
        back_cb = "cat_media"
    else:
        back_cb = "cat_interaction"

    await callback.answer()
    await callback.message.edit_text(
        desc,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⬅️ Назад", callback_data=back_cb, style="danger")]
            ]
        ),
        parse_mode="HTML",
    )


# --- Отслеживание УДАЛЁННЫХ сообщений (включено всегда) ---
@router.deleted_business_messages()
async def on_deleted_business_messages(event: BusinessMessagesDeleted, bot: Bot):
    bc_id = event.business_connection_id
    chat_id = event.chat.id
    notify_chat_id = bc_user_chats.get(bc_id) or bc_owners.get(bc_id)
    if not notify_chat_id:
        return

    for msg_id in event.message_ids:
        key = (bc_id, chat_id, msg_id)

        # Пропускаем, если сообщение удалил сам бот (.spam, .antimat, .antimute, .mute, .tt, .vp, .vpsave)
        if key in ignored_deletes:
            ignored_deletes.discard(key)
            message_cache.pop(key, None)
            continue

        cached = message_cache.pop(key, None)
        if not cached:
            continue

        sender_name = html.escape(cached["name"])
        msg_text = html.escape(cached["text"])

        notify_text = (
            f"Сообщение от <b>{sender_name}</b> удалённо\n\n"
            f"сообщение:\n"
            f"<blockquote>{msg_text}</blockquote>"
        )
        try:
            await bot.send_message(
                chat_id=notify_chat_id,
                text=notify_text,
                parse_mode="HTML",
            )
        except Exception as e:
            logging.warning(f"Не удалось отправить лог удаления: {e}")


# --- Отслеживание ИЗМЕНЁННЫХ сообщений (включено всегда) ---
@router.edited_business_message()
async def on_edited_business_message(message: Message, bot: Bot):
    bc_id = message.business_connection_id
    if not bc_id:
        return

    chat_id = message.chat.id
    msg_id = message.message_id
    cache_key = (bc_id, chat_id, msg_id)

    sender_name = message.from_user.full_name if message.from_user else "Неизвестно"
    new_text = extract_content(message)

    # Пропускаем, если изменение сделал сам бот
    if cache_key in ignored_edits:
        message_cache[cache_key] = {"name": sender_name, "text": new_text}
        return

    notify_chat_id = bc_user_chats.get(bc_id) or bc_owners.get(bc_id)

    old_cached = message_cache.get(cache_key)
    message_cache[cache_key] = {"name": sender_name, "text": new_text}

    if not notify_chat_id or not old_cached:
        return

    old_text = old_cached["text"]
    if old_text == new_text:
        return

    notify_text = (
        f"Сообщение от <b>{html.escape(sender_name)}</b> изменено\n\n"
        f"было:\n"
        f"<blockquote>{html.escape(old_text)}</blockquote>\n\n"
        f"стало:\n"
        f"<blockquote>{html.escape(new_text)}</blockquote>"
    )
    try:
        await bot.send_message(
            chat_id=notify_chat_id,
            text=notify_text,
            parse_mode="HTML",
        )
    except Exception as e:
        logging.warning(f"Не удалось отправить лог изменения: {e}")


# --- Обработка всех сообщений в подключённых чатах ---
@router.business_message()
async def on_business_message(message: Message, bot: Bot):
    if not message.business_connection_id:
        return

    bc_id = message.business_connection_id
    chat_id = message.chat.id
    chat_key = (bc_id, chat_id)
    sender_id = message.from_user.id if message.from_user else None
    sender_name = message.from_user.full_name if message.from_user else "Неизвестно"

    # Сохраняем сообщение в кэш для логов удаления/изменения
    message_cache[(bc_id, chat_id, message.message_id)] = {
        "name": sender_name,
        "text": extract_content(message),
    }

    # Строго проверяем, принадлежит ли сообщение владельцу именно ЭТОЙ сессии (bc_id)
    is_owner = bc_id in bc_owners and sender_id == bc_owners[bc_id]

    text = message.text.strip() if message.text else ""
    text_lower = text.lower()

    # 1. Проверяем, является ли сообщение командой (чтобы не попадало под мут)
    is_command = text_lower.startswith((
        ".mute", ".мут",
        ".unmute", ".размут",
        ".antimat", ".антимат",
        ".antimute", ".антимут",
        ".spam", ".спам",
        ".type", ".печать",
        ".bold", ".жирный",
        ".italic", ".курсив",
        ".tt", ".тикток",
        ".vp", ".vpsave",
    ))

    # 2. Если это НЕ команда — проверяем .mute (удаляет сообщения собеседника)
    if not is_command and chat_key in muted_chats:
        expire_at = muted_chats[chat_key]
        if expire_at is not None and time.time() >= expire_at:
            del muted_chats[chat_key]
        elif sender_id and not is_owner:
            mark_delete_ignored(bc_id, chat_id, message.message_id)
            try:
                await bot.delete_business_messages(
                    business_connection_id=bc_id,
                    message_ids=[message.message_id],
                )
            except Exception as e:
                logging.warning(f"Не удалось удалить сообщение в mute: {e}")
            return

    if not text:
        return

    # Команды выполняются только если их написал владелец этой сессии
    if is_command and bc_id in bc_owners and not is_owner:
        return

    # 3. Команда .mute / .мут [время]
    if text_lower in (".mute", ".мут") or text_lower.startswith((".mute ", ".мут ")):
        if sender_id and bc_id not in bc_owners:
            bc_owners[bc_id] = sender_id

        parts = text.split(maxsplit=1)
        mark_edit_ignored(bc_id, chat_id, message.message_id)
        if len(parts) == 1:
            muted_chats[chat_key] = None
            await message.edit_text(
                "🔇 <b>Собеседник замьючен</b> (навсегда, до команды <code>.unmute</code> / <code>.размут</code>).",
                parse_mode="HTML",
            )
            return

        duration = parse_duration(parts[1].strip())
        if duration is None or duration <= 0:
            await message.edit_text(
                "❗️ Неверный формат времени.\n"
                "Примеры: <code>.mute 30</code> (секунды), <code>.mute 5m</code> (минуты), <code>.мут 2ч</code> (часы)",
                parse_mode="HTML",
            )
            return

        muted_chats[chat_key] = time.time() + duration
        await message.edit_text(
            f"🔇 <b>Собеседник замьючен</b> на <b>{format_duration(duration)}</b>.",
            parse_mode="HTML",
        )
        return

    # 4. Команда .unmute / .размут
    if text_lower in (".unmute", ".размут"):
        mark_edit_ignored(bc_id, chat_id, message.message_id)
        if chat_key in muted_chats:
            del muted_chats[chat_key]
            await message.edit_text("🔊 <b>Мут снят!</b>", parse_mode="HTML")
        else:
            await message.edit_text("ℹ️ Собеседник и так не в муте.")
        return

    # 5. Команда .antimat all / .антимат все
    if text_lower in (".antimat all", ".антимат все"):
        mark_edit_ignored(bc_id, chat_id, message.message_id)
        if bc_id in antimat_all_connections:
            antimat_all_connections.remove(bc_id)
            status = "выключен 🔴"
        else:
            antimat_all_connections.add(bc_id)
            status = "включён 🟢"
        await message.edit_text(
            f"<b>Антимат для ВСЕХ чатов</b>: {status}",
            parse_mode="HTML",
        )
        return

    # 6. Команда .antimat / .антимат
    if text_lower in (".antimat", ".антимат"):
        mark_edit_ignored(bc_id, chat_id, message.message_id)
        if chat_key in antimat_enabled:
            antimat_enabled.remove(chat_key)
            status = "выключен 🔴"
        else:
            antimat_enabled.add(chat_key)
            status = "включён 🟢"
        await message.edit_text(
            f"<b>Антимат</b> для этого чата: {status}",
            parse_mode="HTML",
        )
        return

    # 7. Команда .antimute / .антимут
    if text_lower in (".antimute", ".антимут"):
        mark_edit_ignored(bc_id, chat_id, message.message_id)
        if sender_id and bc_id not in bc_owners:
            bc_owners[bc_id] = sender_id
        if chat_key in antimute_enabled:
            antimute_enabled.remove(chat_key)
            status = "выключен 🔴"
        else:
            antimute_enabled.add(chat_key)
            status = "включён 🟢"
        await message.edit_text(
            f"<b>Антимут</b> для этого чата: {status}",
            parse_mode="HTML",
        )
        return

    # 8. Команда .spam / .спам [кол-во] (текст)
    if text_lower.startswith((".spam ", ".спам ")):
        parts = text.split(maxsplit=2)
        if len(parts) < 3 or not parts[1].isdigit():
            mark_edit_ignored(bc_id, chat_id, message.message_id)
            await message.edit_text(
                "❗️ Формат: <code>.spam [кол-во] (текст)</code>\n"
                "Пример: <code>.спам 5 привет</code>",
                parse_mode="HTML",
            )
            return

        count = min(int(parts[1]), 50)
        spam_text = parts[2]

        mark_delete_ignored(bc_id, chat_id, message.message_id)
        try:
            await bot.delete_business_messages(
                business_connection_id=bc_id,
                message_ids=[message.message_id],
            )
        except Exception as e:
            logging.warning(f"Не удалось удалить команду .spam: {e}")

        for _ in range(count):
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=spam_text,
                    business_connection_id=bc_id,
                )
                await asyncio.sleep(0.3)
            except Exception as e:
                logging.warning(f"Ошибка при спаме: {e}")
                break
        return

    # 9. Работа фильтра .antimat / .antimat all
    if (chat_key in antimat_enabled or bc_id in antimat_all_connections) and MAT_REGEX.search(text):
        mark_delete_ignored(bc_id, chat_id, message.message_id)
        try:
            await bot.delete_business_messages(
                business_connection_id=bc_id,
                message_ids=[message.message_id],
            )
        except Exception as e:
            logging.warning(f"Не удалось удалить мат: {e}")
        return

    # 10. Работа режима .antimute: удаляет сообщение владельца ЭТОЙ сессии и отправляет через бота
    if chat_key in antimute_enabled and is_owner:
        mark_delete_ignored(bc_id, chat_id, message.message_id)
        try:
            await bot.delete_business_messages(
                business_connection_id=bc_id,
                message_ids=[message.message_id],
            )
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                business_connection_id=bc_id,
            )
        except Exception as e:
            logging.warning(f"Ошибка в antimute: {e}")
