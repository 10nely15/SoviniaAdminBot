import os
import re
import asyncio
import sqlite3
import logging
from datetime import datetime, timedelta, timezone
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, ChatPermissions
from aiogram.exceptions import TelegramAPIError
---------- НАСТРОЙКИ ----------
TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
if not TOKEN or not OWNER_ID:
raise RuntimeError("Укажи BOT_TOKEN и OWNER_ID в переменных окружения!")
logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()
db = sqlite3.connect("sovinia.db")
db.execute("CREATE TABLE IF NOT EXISTS access (user_id INTEGER PRIMARY KEY)")
db.execute("CREATE TABLE IF NOT EXISTS roles (user_id INTEGER PRIMARY KEY, role TEXT)")
db.execute("""
CREATE TABLE IF NOT EXISTS permissions (
role TEXT, action TEXT, enabled INTEGER,
PRIMARY KEY(role, action)
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS warnings (
chat_id INTEGER, user_id INTEGER, count INTEGER,
PRIMARY KEY(chat_id, user_id)
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS logs (
id INTEGER PRIMARY KEY AUTOINCREMENT,
chat_id INTEGER, actor_id INTEGER, action TEXT,
target_id INTEGER, details TEXT, created_at TEXT
)
""")
db.execute("CREATE TABLE IF NOT EXISTS rules (chat_id INTEGER PRIMARY KEY, text TEXT)")
db.execute("INSERT OR IGNORE INTO access VALUES (?)", (OWNER_ID,))
ACTIONS = [
"ban", "unban", "kick", "mute", "unmute",
"warn", "unwarn", "view_warns", "logs", "setrules"
]
DEFAULTS = {
"admin": ACTIONS,
"moderator": [
"ban", "unban", "kick", "mute", "unmute",
"warn", "unwarn", "view_warns"
],
"helper": ["warn", "view_warns"]
}
for role, actions in DEFAULTS.items():
for action in ACTIONS:
db.execute(
"INSERT OR IGNORE INTO permissions VALUES (?, ?, ?)",
(role, action, int(action in actions))
)
db.commit()
---------- ПРОВЕРКИ ДОСТУПА ----------
def has_access(user_id):
if user_id == OWNER_ID:
return True
return db.execute(
"SELECT 1 FROM access WHERE user_id=?", (user_id,)
).fetchone() is not None
def get_role(user_id):
if user_id == OWNER_ID:
return "owner"
result = db.execute(
"SELECT role FROM roles WHERE user_id=?", (user_id,)
).fetchone()
return result[0] if result else "moderator"
def has_permission(user_id, action):
if user_id == OWNER_ID:
return True
role = get_role(user_id)
result = db.execute(
"SELECT enabled FROM permissions WHERE role=? AND action=?",
(role, action)
).fetchone()
return bool(result and result[0])
async def allowed(message, action):
if not message.from_user:
return False
if not has_access(message.from_user.id):
    await message.reply("⛔ У тебя нет разрешения пользоваться ботом.")
    return False

if not has_permission(message.from_user.id, action):
    await message.reply("⛔ Тебе запрещено выполнять это действие.")
    return False

if message.chat.type not in ("group", "supergroup"):
    await message.reply("Эту команду нужно использовать в группе.")
    return False

return True
def log_action(chat_id, actor_id, action, target_id, details=""):
db.execute(
"""INSERT INTO logs
(chat_id, actor_id, action, target_id, details, created_at)
VALUES (?, ?, ?, ?, ?, ?)""",
(
chat_id, actor_id, action, target_id, details,
datetime.now(timezone.utc).isoformat()
)
)
db.commit()
def reply_target(message):
if message.reply_to_message and message.reply_to_message.from_user:
return message.reply_to_message.from_user
return None
---------- ОСНОВНЫЕ КОМАНДЫ ----------
@dp.message(Command("start"))
async def start(message: Message):
if not message.from_user or not has_access(message.from_user.id):
await message.answer("⛔ Доступ закрыт. Обратись к владельцу бота.")
return
await message.answer(
    "🦉 Sovinia Admin Bot\n"
    f"Твоя роль: {get_role(message.from_user.id)}\n"
    "Напиши /help для списка команд."
)
@dp.message(Command("help"))
async def help_command(message: Message):
if not message.from_user or not has_access(message.from_user.id):
await message.answer("⛔ Доступ закрыт.")
return
await message.answer(
    "🦉 КОМАНДЫ SOVINIA ADMIN BOT\n\n"
    "Модерация (ответом на сообщение):\n"
    "/ban — забанить\n"
    "/unban ID — разбанить\n"
    "/kick — исключить\n"
    "/mute 10m — мут\n"
    "/unmute — снять мут\n"
    "/warn — предупреждение\n"
    "/unwarn — убрать предупреждение\n"
    "/warns — посмотреть предупреждения\n"
    "/rules — правила чата\n"
    "/logs — журнал действий\n"
    "/myrole — моя роль\n\n"
    "Управление владельца:\n"
    "/allow ID — разрешить доступ\n"
    "/deny ID — закрыть доступ\n"
    "/access — список пользователей\n"
    "/role ID ROLE — назначить роль\n"
    "/perm ROLE ACTION on/off — разрешения\n"
    "/setrules ТЕКСТ — установить правила"
)
@dp.message(Command("myrole"))
async def myrole(message: Message):
if not message.from_user or not has_access(message.from_user.id):
await message.answer("⛔ Доступ закрыт.")
return
await message.answer(f"Твоя роль: {get_role(message.from_user.id)}")
---------- УПРАВЛЕНИЕ ДОСТУПОМ ----------
def is_owner(message):
return bool(message.from_user and message.from_user.id == OWNER_ID)
@dp.message(Command("allow"))
async def allow_user(message: Message, command: CommandObject):
if not is_owner(message):
return await message.reply("⛔ Только владелец может выдавать доступ.")
try:
    user_id = int(command.args.strip())
except (ValueError, AttributeError):
    return await message.reply("Использование: /allow ID")

db.execute("INSERT OR IGNORE INTO access VALUES (?)", (user_id,))
db.execute(
    "INSERT OR IGNORE INTO roles VALUES (?, 'moderator')", (user_id,)
)
db.commit()
await message.reply(f"✅ Пользователю {user_id} выдан доступ.")
@dp.message(Command("deny"))
async def deny_user(message: Message, command: CommandObject):
if not is_owner(message):
return await message.reply("⛔ Только владелец может закрывать доступ.")
try:
    user_id = int(command.args.strip())
except (ValueError, AttributeError):
    return await message.reply("Использование: /deny ID")

if user_id == OWNER_ID:
    return await message.reply("Нельзя закрыть доступ самому владельцу.")

db.execute("DELETE FROM access WHERE user_id=?", (user_id,))
db.execute("DELETE FROM roles WHERE user_id=?", (user_id,))
db.commit()
await message.reply(f"✅ Доступ пользователя {user_id} закрыт.")
@dp.message(Command("access"))
async def access_list(message: Message):
if not is_owner(message):
return await message.reply("⛔ Только владелец.")
users = db.execute("SELECT user_id FROM access ORDER BY user_id").fetchall()
result = "\n".join(str(row[0]) for row in users)
await message.reply("👥 Разрешённые пользователи:\n" + (result or "Список пуст."))
@dp.message(Command("role"))
async def set_role(message: Message, command: CommandObject):
if not is_owner(message):
return await message.reply("⛔ Только владелец.")
try:
    user_id, role = command.args.split()
    user_id = int(user_id)
except (ValueError, AttributeError):
    return await message.reply("Использование: /role ID admin/moderator/helper")

if role not in DEFAULTS:
    return await message.reply("Роли: admin, moderator, helper.")

if not has_access(user_id):
    return await message.reply("Сначала выдай пользователю доступ через /allow ID.")

db.execute(
    "INSERT OR REPLACE INTO roles VALUES (?, ?)", (user_id, role)
)
db.commit()
await message.reply(f"✅ Роль пользователя {user_id}: {role}")
@dp.message(Command("perm"))
async def set_permission(message: Message, command: CommandObject):
if not is_owner(message):
return await message.reply("⛔ Только владелец.")
try:
    role, action, value = command.args.split()
except (ValueError, AttributeError):
    return await message.reply(
        "Использование: /perm moderator ban on\n"
        "Действия: " + ", ".join(ACTIONS)
    )

if role not in DEFAULTS or action not in ACTIONS or value not in ("on", "off"):
    return await message.reply("Проверь роль, действие и значение on/off.")

db.execute(
    "INSERT OR REPLACE INTO permissions VALUES (?, ?, ?)",
    (role, action, int(value == "on"))
)
db.commit()
await message.reply(f"✅ {role}: {action} = {value}")
---------- БАН И КИК ----------
@dp.message(Command("ban"))
async def ban_user(message: Message, command: CommandObject):
if not await allowed(message, "ban"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /ban.")
try:
    await bot.ban_chat_member(message.chat.id, target.id)
    reason = command.args or "Причина не указана"
    log_action(message.chat.id, message.from_user.id, "ban", target.id, reason)
    await message.reply(f"🔨 Пользователь {target.id} забанен.\nПричина: {reason}")
except TelegramAPIError as error:
    await message.reply(f"Не удалось выполнить бан: {error}")
@dp.message(Command("unban"))
async def unban_user(message: Message, command: CommandObject):
if not await allowed(message, "unban"):
return
try:
user_id = int(command.args.strip())
await bot.unban_chat_member(message.chat.id, user_id)
log_action(message.chat.id, message.from_user.id, "unban", user_id)
await message.reply(f"✅ Пользователь {user_id} разбанен.")
except (ValueError, AttributeError):
await message.reply("Использование: /unban ID")
except TelegramAPIError as error:
await message.reply(f"Не удалось выполнить разбан: {error}")
@dp.message(Command("kick"))
async def kick_user(message: Message):
if not await allowed(message, "kick"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /kick.")
try:
    await bot.ban_chat_member(message.chat.id, target.id)
    await bot.unban_chat_member(message.chat.id, target.id)
    log_action(message.chat.id, message.from_user.id, "kick", target.id)
    await message.reply(f"👢 Пользователь {target.id} исключён.")
except TelegramAPIError as error:
    await message.reply(f"Не удалось исключить: {error}")
---------- МУТ И РАЗМУТ ----------
def parse_duration(value):
match = re.fullmatch(r"(\d+)(m|h|d)", value.lower())
if not match:
return None
amount = int(match.group(1))
unit = match.group(2)
if amount < 1:
return None
if unit == "m":
return timedelta(minutes=amount)
if unit == "h":
return timedelta(hours=amount)
return timedelta(days=amount)
@dp.message(Command("mute"))
async def mute_user(message: Message, command: CommandObject):
if not await allowed(message, "mute"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя: /mute 10m")
args = (command.args or "10m").split()
duration = parse_duration(args[0])
if not duration or duration > timedelta(days=30):
    return await message.reply("Укажи время: 10m, 2h или 1d (максимум 30d).")

until = datetime.now(timezone.utc) + duration
permissions = ChatPermissions(can_send_messages=False)

try:
    await bot.restrict_chat_member(
        message.chat.id, target.id,
        permissions=permissions, until_date=until
    )
    log_action(message.chat.id, message.from_user.id, "mute", target.id, args[0])
    await message.reply(f"🔇 Пользователь {target.id} получил мут на {args[0]}.")
except TelegramAPIError as error:
    await message.reply(f"Не удалось выдать мут: {error}")
@dp.message(Command("unmute"))
async def unmute_user(message: Message):
if not await allowed(message, "unmute"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /unmute.")
permissions = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True
)

try:
    await bot.restrict_chat_member(
        message.chat.id, target.id, permissions=permissions
    )
    log_action(message.chat.id, message.from_user.id, "unmute", target.id)
    await message.reply(f"🔊 Мут пользователя {target.id} снят.")
except TelegramAPIError as error:
    await message.reply(f"Не удалось снять мут: {error}")
---------- ПРЕДУПРЕЖДЕНИЯ ----------
@dp.message(Command("warn"))
async def warn_user(message: Message, command: CommandObject):
if not await allowed(message, "warn"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /warn.")
row = db.execute(
    "SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
    (message.chat.id, target.id)
).fetchone()
count = (row[0] if row else 0) + 1

db.execute(
    "INSERT OR REPLACE INTO warnings VALUES (?, ?, ?)",
    (message.chat.id, target.id, count)
)
db.commit()

reason = command.args or "Причина не указана"
log_action(message.chat.id, message.from_user.id, "warn", target.id, reason)
await message.reply(
    f"⚠️ Пользователь {target.id} получил предупреждение.\n"
    f"Всего предупреждений: {count}\nПричина: {reason}"
)
@dp.message(Command("warns"))
async def show_warns(message: Message):
if not await allowed(message, "view_warns"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /warns.")
row = db.execute(
    "SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
    (message.chat.id, target.id)
).fetchone()
count = row[0] if row else 0
await message.reply(f"⚠️ Предупреждений пользователя {target.id}: {count}")
@dp.message(Command("unwarn"))
async def unwarn_user(message: Message):
if not await allowed(message, "unwarn"):
return
target = reply_target(message)
if not target:
return await message.reply("Ответь на сообщение пользователя командой /unwarn.")
row = db.execute(
    "SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
    (message.chat.id, target.id)
).fetchone()
count = max(0, (row[0] if row else 0) - 1)

db.execute(
    "INSERT OR REPLACE INTO warnings VALUES (?, ?, ?)",
    (message.chat.id, target.id, count)
)
db.commit()
log_action(message.chat.id, message.from_user.id, "unwarn", target.id)
await message.reply(f"✅ Предупреждений осталось: {count}")
---------- ПРАВИЛА И ЖУРНАЛ ----------
@dp.message(Command("setrules"))
async def set_rules(message: Message, command: CommandObject):
if not await allowed(message, "setrules"):
return
rules_text = command.args
if not rules_text:
return await message.reply("Напиши: /setrules текст правил")
db.execute(
    "INSERT OR REPLACE INTO rules VALUES (?, ?)",
    (message.chat.id, rules_text)
)
db.commit()
log_action(message.chat.id, message.from_user.id, "setrules", 0)
await message.reply("✅ Правила чата сохранены.")
@dp.message(Command("rules"))
async def show_rules(message: Message):
if not message.from_user or not has_access(message.from_user.id):
return await message.reply("⛔ Доступ закрыт.")
row = db.execute(
    "SELECT text FROM rules WHERE chat_id=?", (message.chat.id,)
).fetchone()
await message.reply("📜 ПРАВИЛА ЧАТА\n\n" + (row[0] if row else "Правила пока не установлены."))
@dp.message(Command("logs"))
async def show_logs(message: Message):
if not await allowed(message, "logs"):
return
rows = db.execute(
    """SELECT actor_id, action, target_id, details, created_at
    FROM logs WHERE chat_id=? ORDER BY id DESC LIMIT 10""",
    (message.chat.id,)
).fetchall()

if not rows:
    return await message.reply("Журнал пока пуст.")

result = ["📋 ПОСЛЕДНИЕ ДЕЙСТВИЯ"]
for actor, action, target, details, date in rows:
    result.append(
        f"{action}: {actor} → {target} | {details} | {date[:16]}"
    )
await message.reply("\n".join(result))
---------- ЗАПУСК ----------
async def main():
print("Sovinia Admin Bot запущен!")
await dp.start_polling(bot)
if name == "main":
asyncio.run(main())
