import html

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

router = Router()

# Пользовательские РП-команды по чатам: chat_id -> {name_lower: {"emoji": str, "action": str}}
rp_commands: dict[int, dict[str, dict[str, str]]] = {}

# Готовые РП-команды (доступны сразу во всех чатах)
DEFAULT_RP_COMMANDS: dict[str, dict[str, str]] = {
    # Экшен / жёсткие
    "убить": {"emoji": "🔪", "action": "убил"},
    "расстрелять": {"emoji": "🔫", "action": "расстрелял"},
    "прижать к стене": {"emoji": "🧱", "action": "прижал к стене"},
    "ударить": {"emoji": "👊", "action": "ударил"},
    "избить": {"emoji": "🥊", "action": "избил"},
    "задушить": {"emoji": "🪢", "action": "задушил"},
    "взорвать": {"emoji": "💣", "action": "взорвал"},
    "казнить": {"emoji": "🪓", "action": "казнил"},
    "сжечь": {"emoji": "🔥", "action": "сжёг"},
    "утопить": {"emoji": "🌊", "action": "утопил"},
    "скинуть с крыши": {"emoji": "🏢", "action": "скинул с крыши"},
    "сломать нос": {"emoji": "💥", "action": "сломал нос"},
    "дать леща": {"emoji": "🐟", "action": "дал леща"},
    "дать подзатыльник": {"emoji": "👋", "action": "дал подзатыльник"},
    "укусить": {"emoji": "🦷", "action": "укусил"},
    "пнуть": {"emoji": "🦵", "action": "пнул"},
    "выкинуть в окно": {"emoji": "🪟", "action": "выкинул в окно"},
    "связать": {"emoji": "⛓", "action": "связал"},
    # Милые / дружеские
    "обнять": {"emoji": "🫂", "action": "крепко обнял"},
    "поцеловать": {"emoji": "💋", "action": "поцеловал"},
    "погладить": {"emoji": "🐾", "action": "погладил по голове"},
    "пожать руку": {"emoji": "🤝", "action": "пожал руку"},
    "подарить цветы": {"emoji": "💐", "action": "подарил цветы"},
    "похвалить": {"emoji": "👏", "action": "похвалил"},
    "поделиться едой": {"emoji": "🍕", "action": "поделился пиццей с"},
    "выпить": {"emoji": "🍻", "action": "чокнулся и выпил с"},
    "пожать лапу": {"emoji": "🐶", "action": "пожал лапу"},
    "поддержать": {"emoji": "💙", "action": "поддержал"},
    # Приколы / спорт
    "баскет": {"emoji": "🏀", "action": "поиграл в баскетбол с"},
    "футбол": {"emoji": "⚽️", "action": "поиграл в футбол с"},
    "послать": {"emoji": "🖕", "action": "послал куда подальше"},
    "посмеяться": {"emoji": "😂", "action": "посмеялся над"},
    "заплакать": {"emoji": "😭", "action": "поплакал в плечо"},
    "украсть": {"emoji": "🥷", "action": "украл"},
    "усыпить": {"emoji": "😴", "action": "усыпил"},
    "разбудить": {"emoji": "⏰", "action": "разбудил"},
}


async def handle_rp_message(message: Message) -> bool:
    """
    Проверяет, является ли сообщение РП-командой (+рп, -рп, список рп или действие).
    Возвращает True, если команда обработана, иначе False.
    """
    if not message.text or not message.from_user:
        return False

    chat_id = message.chat.id
    sender = message.from_user
    text = message.text.strip()
    text_lower = text.lower()

    # +рп [название] [смайл] [действие]
    if text_lower.startswith("+рп "):
        parts = text.split(maxsplit=3)
        if len(parts) < 4:
            await message.reply(
                "❗️ Формат: <code>+рп [название] [смайл] [действие]</code>\n"
                "Пример: <code>+рп баскет 🏀 поиграл в баскетбол с</code>",
                parse_mode="HTML",
            )
            return True
        rp_name = parts[1].lower()
        rp_emoji = parts[2]
        rp_action = parts[3].strip()
        rp_commands.setdefault(chat_id, {})[rp_name] = {"emoji": rp_emoji, "action": rp_action}
        await message.reply(
            f"✅ РП-команда <b>{html.escape(rp_name)}</b> добавлена! ({rp_emoji})",
            parse_mode="HTML",
        )
        return True

    # -рп [название]
    if text_lower.startswith("-рп "):
        parts = text.split(maxsplit=1)
        rp_name = parts[1].strip().lower()
        if rp_commands.get(chat_id, {}).pop(rp_name, None):
            await message.reply(f"🗑 РП-команда <b>{html.escape(rp_name)}</b> удалена.", parse_mode="HTML")
        else:
            await message.reply("ℹ️ Такой пользовательской РП-команды нет.")
        return True

    # рп / рп команды / список рп
    if text_lower in ("рп", "рп команды", "список рп"):
        merged_rp = {**DEFAULT_RP_COMMANDS, **rp_commands.get(chat_id, {})}
        lines = ["🎭 <b>РП-команды чата:</b>\n"]
        for name, data in merged_rp.items():
            lines.append(f"• {data['emoji']} <code>{html.escape(name)}</code> — {html.escape(data['action'])}")
        lines.append("\n<i>Добавить свою: +рп [название] [смайл] [действие]</i>")
        await message.reply("\n".join(lines), parse_mode="HTML")
        return True

    # Выполнение готовой или пользовательской РП-команды (в 1 строку)
    merged_rp = {**DEFAULT_RP_COMMANDS, **rp_commands.get(chat_id, {})}
    if text_lower in merged_rp:
        rp = merged_rp[text_lower]
        actor = f'<a href="tg://user?id={sender.id}">{html.escape(sender.first_name)}</a>'
        if message.reply_to_message and message.reply_to_message.from_user:
            target = message.reply_to_message.from_user
            target_link = f'<a href="tg://user?id={target.id}">{html.escape(target.first_name)}</a>'
            await message.reply(
                f"{rp['emoji']} | {actor} {html.escape(rp['action'])} {target_link}",
                parse_mode="HTML",
            )
        else:
            await message.reply(
                f"{rp['emoji']} | {actor} {html.escape(rp['action'])}",
                parse_mode="HTML",
            )
        return True

    return False
