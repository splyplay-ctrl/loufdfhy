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

# Подключаем файлы из основной папки
import glavno
import teksteffect
import media_tools

# Подключаем модули из новой папки groups/
from groups import moderation as groups_mod
from groups import callall as groups_callall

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

# Регистрируем роутеры групп (работают во всех группах, куда добавили бота)
dp.include_router(groups_mod.router)
dp.include_router(groups_callall.router)

# Регистрируем роутеры бизнес-бота
dp.include_router(media_tools.router)
dp.include_router(teksteffect.router)
dp.include_router(glavno.router)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    text = (
        f"Привет, <b>{message.from_user.first_name}</b>! 👋\n\n"
        "Я твой бот-помощник. Чтобы я работал в твоих личных чатах, подключи меня:\n\n"
        "1. Нажми кнопку <b>«Скопировать юзернейм»</b> ниже — скопируется "
        f"<code>{BOT_USERNAME}</code>\n"
        "2. Нажми кнопку <b>«Подключиться»</b> (откроется раздел <b>Аккаунт</b>)\n"
        "3. Зайди в <b>Автоматизация чатов</b> и вставь скопированный юзернейм\n\n"
        "<i>Также меня можно добавить в любую группу — я сам попрошу права администратора и буду работать как модератор (бан, мут, созвать всех).</i>"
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
