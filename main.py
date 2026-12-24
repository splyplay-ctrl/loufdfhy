import asyncio
import logging
import os
import re
import sys

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    BusinessConnection,
    CallbackQuery,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# Тянем токен из Railway Variables
BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_USERNAME = "@SpookyHelperbot"

# Хранилище: для каких чатов (business_connection_id, chat_id) включён антимат
antimat_enabled: set[tuple[str, int]] = set()

# Базовый список слов/корней для фильтра (можно расширять)
MAT_WORDS = [
    "хуй", "хуе", "хуя", "хуи",
    "пизд", "пезд",
    "еба", "ебл", "ебн", "ебу", "ёб", "ебан",
    "бля", "блят", "бляд",
    "сука", "суки", "сучк",
    "нахуй", "похуй", "заеб", "отъеб", "въеб",
]
MAT_REGEX = re.compile(r"(?i)\b(" + "|".join(MAT_WORDS) + r")")

# Клавиатура главного меню
def get_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👤 Взаимодействие",
                    callback_data="interaction",
                    style="success",
                    icon_custom_emoji_id="5465132084982992158",
                    # зелёный цвет
                    # Если нужен именно анимированный кастомный значок,
                    # раскомментируй строку ниже и вставь ID эмодзи:
                    # icon_custom_emoji_id="1234567890123456789",
                )
            ]
        ]
    )

# Клавиатура с инструкцией подключения
def get_connect_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📋 Скопировать юзернейм",
                    copy_text=CopyTextButton(text=BOT_USERNAME),
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔗 Подключиться",
                    url="tg://settings/business",
                    style="primary",  # синий цвет
                )
            ],
            [
                InlineKeyboardButton(
                    text="👤 Взаимодействие",
                    callback_data="interaction",
                    style="success",  # зелёный цвет
                )
            ],
        ]
    )

dp = Dispatcher()

# Сюда позже будем подключать файлы с подкатегориями и командами:
# import interaction_commands
# dp.include_router(interaction_commands.router)

@dp.message(CommandStart())
async def cmd_start(message: Message):
    text = (
        f"Привет, <b>{message.from_user.first_name}</b>! 👋\n\n"
        "Я твой бот-помощник. Чтобы я работал в твоих чатах, подключи меня:\n\n"
        "1. Нажми кнопку <b>«Скопировать юзернейм»</b> ниже — скопируется "
        f"<code>{BOT_USERNAME}</code>\n"
        "2. Нажми кнопку <b>«Подключиться»</b> (откроются настройки аккаунта)\n"
        "3. Зайди в <b>Автоматизация чатов</b> и вставь скопированный юзернейм\n\n"
        "<i>После этого я сразу напишу, что аккаунт подключён.</i>"
    )
    await message.answer(
        text,
        reply_markup=get_connect_menu(),
        parse_mode="HTML",
    )

@dp.callback_query(F.data == "interaction")
async def process_interaction(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(
        "Ты открыл раздел <b>👤 Взаимодействие</b>!\n\n"
        "Доступные команды в подключённых чатах:\n"
        "• <code>.antimat</code> — включить/выключить удаление сообщений с матом.",
        parse_mode="HTML",
    )

# Событие подключения/отключения аккаунта в "Автоматизация чатов"
@dp.business_connection()
async def on_business_connection(connection: BusinessConnection, bot: Bot):
    if connection.is_enabled:
        await bot.send_message(
            chat_id=connection.user_chat_id,
            text=(
                "✅ <b>Аккаунт подключён!</b>\n\n"
                "Теперь можешь писать команды прямо в переписках с собеседниками:\n"
                "• <code>.antimat</code> — вкл/выкл автоудаление мата."
            ),
            reply_markup=get_main_menu(),
            parse_mode="HTML",
        )
    else:
        await bot.send_message(
            chat_id=connection.user_chat_id,
            text="⚠️ Аккаунт отключён от бота.",
        )

# Обработка сообщений и команды .antimat во всех подключённых чатах
@dp.business_message()
async def on_business_message(message: Message, bot: Bot):
    if not message.text or not message.business_connection_id:
        return

    chat_key = (message.business_connection_id, message.chat.id)
    text_lower = message.text.strip().lower()

    # Переключение режима .antimat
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

    # Если антимат включён — проверяем сообщение на мат и удаляем
    if chat_key in antimat_enabled and MAT_REGEX.search(message.text):
        try:
            await bot.delete_business_messages(
                business_connection_id=message.business_connection_id,
                message_ids=[message.message_id],
            )
        except Exception as e:
            logging.warning(f"Не удалось удалить сообщение: {e}")

async def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN не найден! Проверь Variables на Railway.")
        return

    bot = Bot(token=BOT_TOKEN)
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    asyncio.run(main())
