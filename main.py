import asyncio
import logging
import os
import sys

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# Тянем токен из Railway Variables
BOT_TOKEN = os.getenv("BOT_TOKEN")

# Клавиатура главного меню
def get_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Взаимодействие",
                    callback_data="interaction",
                    style="success",  # зелёный цвет
                )
            ]
        ]
    )

dp = Dispatcher()

# Сюда позже будем подключать файлы с подкатегориями и командами, например:
# import interaction_commands
# dp.include_router(interaction_commands.router)

@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        f"Привет, <b>{message.from_user.first_name}</b>! 👋\n\n"
        "Я твой бот-помощник. Выбери раздел ниже:",
        reply_markup=get_main_menu(),
        parse_mode="HTML",
    )

@dp.callback_query(F.data == "interaction")
async def process_interaction(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(
        "Ты открыл раздел <b>Взаимодействие</b>!",
        parse_mode="HTML",
    )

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
