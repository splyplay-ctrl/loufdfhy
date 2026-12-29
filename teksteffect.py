import asyncio
import html
import logging

from aiogram import F, Router
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import glavno

router = Router()


def get_text_effects_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=".type", callback_data="cmd_type", style="primary"),
                InlineKeyboardButton(text=".bold", callback_data="cmd_bold", style="success"),
                InlineKeyboardButton(text=".italic", callback_data="cmd_italic", style="primary"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Назад", callback_data="commands_menu", style="danger"),
            ],
        ]
    )


@router.callback_query(F.data == "cat_text_effects")
async def open_text_effects_category(callback: CallbackQuery):
    await callback.answer()
    text = (
        "✨ <b>Подкатегория: Эффекты текста</b>\n\n"
        "Нажми на кнопку команды, чтобы посмотреть описание:"
    )
    await callback.message.edit_text(
        text,
        reply_markup=get_text_effects_keyboard(),
        parse_mode="HTML",
    )


def _is_text_effect_command(message: Message) -> bool:
    if not message.business_connection_id or not message.text:
        return False
    text_lower = message.text.strip().lower()
    return text_lower.startswith((
        ".type ", ".печать ",
        ".bold ", ".жирный ",
        ".italic ", ".курсив ",
    ))


@router.business_message(_is_text_effect_command)
async def on_text_effect_command(message: Message):
    bc_id = message.business_connection_id
    chat_id = message.chat.id
    sender_id = message.from_user.id if message.from_user else None

    # Выполняем только для владельца этой бизнес-сессии
    if bc_id in glavno.bc_owners and sender_id != glavno.bc_owners[bc_id]:
        return

    text = message.text.strip()
    text_lower = text.lower()

    # Помечаем сообщение, чтобы логгер в glavno.py не слал уведомления об изменениях
    glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)

    # 1. Команда .type / .печать (текст)
    if text_lower.startswith((".type ", ".печать ")):
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.edit_text(
                "❗️ Формат: <code>.type (текст)</code> или <code>.печать (текст)</code>",
                parse_mode="HTML",
            )
            return

        orig_text = parts[1].strip()
        cursor = "▌"
        typing_text = ""

        for ch in orig_text:
            typing_text += ch
            try:
                await message.edit_text(typing_text + cursor)
                await asyncio.sleep(0.15)
            except Exception as e:
                logging.warning(f"Ошибка в анимации .type: {e}")
                break

        try:
            await message.edit_text(orig_text)
        except Exception:
            pass
        return

    # 2. Команда .bold / .жирный (текст)
    if text_lower.startswith((".bold ", ".жирный ")):
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.edit_text(
                "❗️ Формат: <code>.bold (текст)</code> или <code>.жирный (текст)</code>",
                parse_mode="HTML",
            )
            return

        formatted = f"<b>{html.escape(parts[1].strip())}</b>"
        try:
            await message.edit_text(formatted, parse_mode="HTML")
        except Exception as e:
            logging.warning(f"Ошибка в .bold: {e}")
        return

    # 3. Команда .italic / .курсив (текст)
    if text_lower.startswith((".italic ", ".курсив ")):
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.edit_text(
                "❗️ Формат: <code>.italic (текст)</code> или <code>.курсив (текст)</code>",
                parse_mode="HTML",
            )
            return

        formatted = f"<i>{html.escape(parts[1].strip())}</i>"
        try:
            await message.edit_text(formatted, parse_mode="HTML")
        except Exception as e:
            logging.warning(f"Ошибка в .italic: {e}")
        return
