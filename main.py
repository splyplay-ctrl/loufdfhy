import asyncio
import logging
import os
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

# Подключаем файлы с командами и подкатегориями
import glavno
import teksteffect
import media_tools

BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_USERNAME = "@SpookyHelperbot"


# Главное меню (после старта)
def get_start_menu() -> InlineKeyboardMarkup:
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
                    url="tg://settings/edit",  # прямой переход в раздел «Аккаунт»
                    style="primary",  # синий
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Список команд",
                    callback_data="commands_menu",
                    style="success",  # зелёный
                )
            ],
        ]
    )


dp = Dispatcher()

# Регистрируем роутеры из всех модулей
dp.include_router(media_tools.router)
dp.include_router(teksteffect.router)
dp.include_router(glavno.router)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    text = (
        f"Привет, <b>{message.from_user.first_name}</b>! 👋\n\n"
        "Я твой бот-помощник. Чтобы я работал в твоих чатах, подключи меня:\n\n"
        "1. Нажми кнопку <b>«Скопировать юзернейм»</b> ниже — скопируется "
        f"<code>{BOT_USERNAME}</code>\n"
        "2. Нажми кнопку <b>«Подключиться»</b> (откроется раздел <b>Аккаунт</b>)\n"
        "3. Зайди в <b>Автоматизация чатов</b> и вставь скопированный юзернейм\n\n"
        "<i>После этого я сразу напишу, что аккаунт подключён.</i>"
    )
    await message.answer(
        text,
        reply_markup=get_start_menu(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "back_to_start")
async def back_to_start(callback: CallbackQuery):
    await callback.answer()
    text = (
        f"Привет, <b>{callback.from_user.first_name}</b>! 👋\n\n"
        "Выбери действие ниже:"
    )
    await callback.message.edit_text(
        text,
        reply_markup=get_start_menu(),
        parse_mode="HTML",
    )


@dp.business_connection()
async def on_business_connection(connection: BusinessConnection, bot: Bot):
    # Запоминаем владельца и его ЛС для уведомлений (удалённые/изменённые сообщения)
    glavno.bc_owners[connection.id] = connection.user.id
    glavno.bc_user_chats[connection.id] = connection.user_chat_id

    if connection.is_enabled:
        await bot.send_message(
            chat_id=connection.user_chat_id,
            text=(
                "✅ <b>Аккаунт подключён!</b>\n\n"
                "Уведомления об удалённых и изменённых сообщениях уже работают автоматически.\n"
                "Открой <b>Список команд</b>, чтобы посмотреть все функции."
            ),
            reply_markup=get_start_menu(),
            parse_mode="HTML",
        )
    else:
        await bot.send_message(
            chat_id=connection.user_chat_id,
            text="⚠️ Аккаунт отключён от бота.",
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
