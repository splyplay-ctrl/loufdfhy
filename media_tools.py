import asyncio
import logging

import aiohttp
from aiogram import Bot, F, Router
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import glavno

router = Router()


def get_media_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=".tt", callback_data="cmd_tt", style="primary"),
                InlineKeyboardButton(text=".vp", callback_data="cmd_vp", style="success"),
                InlineKeyboardButton(text=".vpsave", callback_data="cmd_vpsave", style="danger"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Назад", callback_data="commands_menu", style="danger"),
            ],
        ]
    )


@router.callback_query(F.data == "cat_media")
async def open_media_category(callback: CallbackQuery):
    await callback.answer()
    text = (
        "🎬 <b>Подкатегория: Медиа / TikTok</b>\n\n"
        "Нажми на кнопку команды, чтобы посмотреть описание:"
    )
    await callback.message.edit_text(
        text,
        reply_markup=get_media_keyboard(),
        parse_mode="HTML",
    )


def _is_media_command(message: Message) -> bool:
    if not message.business_connection_id:
        return False
    raw = (message.text or message.caption or "").strip().lower()
    return raw.startswith((
        ".tt ", ".тикток ",
        ".vp", ".vpsave",
    ))


async def _fetch_tiktok_video(url: str) -> bytes | None:
    """Скачивает видео TikTok без водяного знака через публичный API tikwm.com."""
    api_url = "https://www.tikwm.com/api/"
    async with aiohttp.ClientSession() as session:
        async with session.post(api_url, data={"url": url}, timeout=20) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            if data.get("code") != 0:
                return None
            video_url = data.get("data", {}).get("play")
            if not video_url:
                return None

        async with session.get(video_url, timeout=40) as vresp:
            if vresp.status != 200:
                return None
            return await vresp.read()


@router.business_message(_is_media_command)
async def on_media_command(message: Message, bot: Bot):
    bc_id = message.business_connection_id
    chat_id = message.chat.id
    sender_id = message.from_user.id if message.from_user else None

    # Выполняем только для владельца этой бизнес-сессии
    if bc_id in glavno.bc_owners and sender_id != glavno.bc_owners[bc_id]:
        return

    raw = (message.text or message.caption or "").strip()
    raw_lower = raw.lower()

    # 1. Команда .tt / .тикток (ссылка)
    if raw_lower.startswith((".tt ", ".тикток ")):
        parts = raw.split(maxsplit=1)
        if len(parts) < 2 or "http" not in parts[1]:
            glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
            await message.edit_text(
                "❗️ Формат: <code>.tt (ссылка на видео TikTok)</code>",
                parse_mode="HTML",
            )
            return

        tt_url = parts[1].strip()
        glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
        try:
            await message.edit_text("⏳ Скачиваю видео из TikTok...")
        except Exception:
            pass

        try:
            video_bytes = await _fetch_tiktok_video(tt_url)
            if not video_bytes:
                await message.edit_text("❌ Не удалось скачать видео. Проверь ссылку.")
                return

            glavno.mark_delete_ignored(bc_id, chat_id, message.message_id)
            try:
                await bot.delete_business_messages(
                    business_connection_id=bc_id,
                    message_ids=[message.message_id],
                )
            except Exception:
                pass

            await bot.send_video(
                chat_id=chat_id,
                video=BufferedInputFile(video_bytes, filename="tiktok.mp4"),
                business_connection_id=bc_id,
            )
        except Exception as e:
            logging.warning(f"Ошибка при скачивании TikTok: {e}")
            try:
                await message.edit_text("❌ Ошибка при загрузке видео.")
            except Exception:
                pass
        return

    # 2. Команда .vp [секунды] (с прикреплённым фото)
    if raw_lower.startswith(".vp") and not raw_lower.startswith(".vpsave"):
        if not message.photo:
            glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
            await message.edit_text(
                "❗️ Прикрепи фото и напиши в подписи <code>.vp [секунды]</code>",
                parse_mode="HTML",
            )
            return

        parts = raw.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip().isdigit():
            glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
            await message.edit_caption(
                caption="❗️ Укажи время в секундах. Пример: <code>.vp 5</code>",
                parse_mode="HTML",
            )
            return

        seconds = max(1, min(int(parts[1].strip()), 3600))
        photo_id = message.photo[-1].file_id

        # Удаляем исходную команду с фото и отправляем исчезающее фото с таймером
        glavno.mark_delete_ignored(bc_id, chat_id, message.message_id)
        try:
            await bot.delete_business_messages(
                business_connection_id=bc_id,
                message_ids=[message.message_id],
            )
        except Exception:
            pass

        sent = await bot.send_photo(
            chat_id=chat_id,
            photo=photo_id,
            has_spoiler=True,
            business_connection_id=bc_id,
        )

        # Планируем автоудаление через указанное число секунд
        async def _delete_later(b_id: str, c_id: int, m_id: int, delay: int):
            await asyncio.sleep(delay)
            glavno.mark_delete_ignored(b_id, c_id, m_id)
            try:
                await bot.delete_business_messages(
                    business_connection_id=b_id,
                    message_ids=[m_id],
                )
            except Exception as err:
                logging.warning(f"Не удалось удалить .vp фото: {err}")

        asyncio.create_task(_delete_later(bc_id, chat_id, sent.message_id, seconds))
        return

    # 3. Команда .vpsave [текст замены] (в ответ на фото/видео)
    if raw_lower == ".vpsave" or raw_lower.startswith(".vpsave "):
        reply = message.reply_to_message
        if not reply or (not reply.photo and not reply.video):
            glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
            await message.edit_text(
                "❗️ Ответь на фото или видео командой <code>.vpsave</code> (или <code>.vpsave текст</code>).",
                parse_mode="HTML",
            )
            return

        notify_chat_id = glavno.bc_user_chats.get(bc_id) or glavno.bc_owners.get(bc_id)
        parts = raw.split(maxsplit=1)
        replace_text = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None

        # Сразу заменяем или удаляем саму команду
        if replace_text:
            glavno.mark_edit_ignored(bc_id, chat_id, message.message_id)
            try:
                await message.edit_text(replace_text)
            except Exception as e:
                logging.warning(f"Не удалось заменить текст в .vpsave: {e}")
        else:
            glavno.mark_delete_ignored(bc_id, chat_id, message.message_id)
            try:
                await bot.delete_business_messages(
                    business_connection_id=bc_id,
                    message_ids=[message.message_id],
                )
            except Exception as e:
                logging.warning(f"Не удалось удалить команду .vpsave: {e}")

        # Сохраняем медиа в ЛС владельцу без исчезания
        if notify_chat_id:
            try:
                if reply.photo:
                    await bot.send_photo(
                        chat_id=notify_chat_id,
                        photo=reply.photo[-1].file_id,
                        caption="💾 Сохранённое фото",
                    )
                elif reply.video:
                    await bot.send_video(
                        chat_id=notify_chat_id,
                        video=reply.video.file_id,
                        caption="💾 Сохранённое видео",
                    )
            except Exception as e:
                logging.warning(f"Не удалось отправить сохранённое медиа в ЛС: {e}")
