import asyncio
import logging
import re

from aiogram import Bot, F, Router
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

router = Router()

# Хранилища включённых режимов:
antimat_enabled: set[tuple[str, int]] = set()      # (bc_id, chat_id)
antimat_all_connections: set[str] = set()          # (bc_id)
antimute_enabled: set[tuple[str, int]] = set()     # (bc_id, chat_id)
bc_owners: dict[str, int] = {}                     # bc_id -> owner_user_id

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
                    text="⬅️ Назад",
                    callback_data="back_to_start",
                    style="danger",  # красный/бордовый
                )
            ],
        ]
    )


# Кнопка возврата к списку категорий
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
        "Пиши команды прямо в подключённых чатах:\n\n"
        "• <code>.antimat</code> — вкл/выкл автоудаление мата в этом чате\n"
        "• <code>.antimat all</code> — вкл/выкл автоудаление мата <b>ВО ВСЕХ чатах</b>\n"
        "• <code>.spam [кол-во] (текст)</code> — отправить текст несколько раз\n"
        "  <i>Пример: .spam 5 привет</i>\n"
        "• <code>.antimute</code> — вкл/выкл удаление твоих сообщений "
        "и переписывание их ботом от твоего лица"
    )
    await callback.message.edit_text(
        text,
        reply_markup=get_back_to_categories(),
        parse_mode="HTML",
    )


# Обработка всех сообщений в подключённых чатах
@router.business_message()
async def on_business_message(message: Message, bot: Bot):
    if not message.text or not message.business_connection_id:
        return

    bc_id = message.business_connection_id
    chat_id = message.chat.id
    chat_key = (bc_id, chat_id)
    text = message.text.strip()
    text_lower = text.lower()
    sender_id = message.from_user.id if message.from_user else None

    # 1. Команда .antimat all (глобально для всех чатов)
    if text_lower == ".antimat all":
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

    # 2. Команда .antimat (только для текущего чата)
    if text_lower == ".antimat":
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

    # 3. Команда .antimute
    if text_lower == ".antimute":
        if sender_id:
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

    # 4. Команда .spam [кол-во] (текст)
    if text_lower.startswith(".spam "):
        parts = text.split(maxsplit=2)
        if len(parts) < 3 or not parts[1].isdigit():
            await message.edit_text(
                "❗️ Формат: <code>.spam [кол-во] (текст)</code>\n"
                "Пример: <code>.spam 5 привет</code>",
                parse_mode="HTML",
            )
            return

        count = min(int(parts[1]), 50)  # защита от лимитов Telegram
        spam_text = parts[2]

        # Удаляем исходную команду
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

    # 5. Работа фильтра .antimat / .antimat all
    if (chat_key in antimat_enabled or bc_id in antimat_all_connections) and MAT_REGEX.search(text):
        try:
            await bot.delete_business_messages(
                business_connection_id=bc_id,
                message_ids=[message.message_id],
            )
        except Exception as e:
            logging.warning(f"Не удалось удалить мат: {e}")
        return

    # 6. Работа режима .antimute: удаляет сообщение владельца и отправляет его через бота
    if chat_key in antimute_enabled and sender_id == bc_owners.get(bc_id):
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
