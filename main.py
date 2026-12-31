import asyncio
import logging
import os
import sys

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    BotCommand,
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

# Подключаем модули из папки groups/
from groups import callall as groups_callall
from groups import moderation as groups_mod

BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_USERNAME = "@SpookyHelperbot"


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
                    url="tg://settings/edit",
                    style="primary",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Список команд",
                    callback_data="commands_menu",
                    style="success",
                )
            ],
        ]
    )


dp = Dispatcher()

# 1. Роутеры бизнес-бота (личные чаты / Автоматизация чатов)
# Подключаем первыми и строго по business_message, чтобы не конфликтовали с группами
dp.include_router(media_tools.router)
dp.include_router(teksteffect.router)
dp.include_router(glavno.router)

# 2. Роутеры групп (callall подключаем до moderation, чтобы общий хендлер его не перехватывал)
dp.include_router(groups_callall.router)
dp.include_router(groups_mod.router)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    text = (
        f"Привет, <b>{message.from_user.first_name}</b>! 👋\n\n"
        "Я твой бот-помощник. Чтобы я работал в твоих личных чатах, подключи меня:\n\n"
        "1. Нажми кнопку <b>«Скопировать юзернейм»</b> ниже — скопируется "
        f"<code>{BOT_USERNAME}</code>\n"
        "2. Нажми кнопку <b>«Подключиться»</b> (откроется раздел <b>Аккаунт</b>)\n"
        "3. Зайди в <b>Автоматизация чатов</b> и вставь скопированный юзернейм\n\n"
        "<i>Также меня можно добавить в любую группу — я сам попрошу права администратора и буду работать как модератор.</i>"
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


async def set_bot_commands(bot: Bot):
    commands = [
        BotCommand(command="help", description="Показывает все команды по категориям"),
        BotCommand(command="commands", description="Краткий список команд чата"),
        BotCommand(command="staff", description="Список модераторов в чате"),
    ]
    await bot.set_my_commands(commands)


async def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN не найден! Проверь Variables на Railway.")
        return

    bot = Bot(token=BOT_TOKEN)
    await set_bot_commands(bot)
    await bot.delete_webhook(drop_pending_updates=True)

    # ВАЖНО: явно указываем allowed_updates, чтобы Telegram присылал и сообщения из групп,
    # и события Telegram Business (business_connection, business_message и т.д.)
    allowed_updates = [
        "message",
        "edited_message",
        "callback_query",
        "my_chat_member",
        "chat_member",
        "business_connection",
        "business_message",
        "edited_business_message",
        "deleted_business_messages",
    ]
    await dp.start_polling(bot, allowed_updates=allowed_updates)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    asyncio.run(main())
