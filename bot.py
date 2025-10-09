import asyncio, os
from dotenv import load_dotenv
load_dotenv()

from typing import Callable, Awaitable, Any, Optional
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.client.session.aiohttp import AiohttpSession
from rich.console import Console

from .prompts import system_prompt
from .llm_client import chat
from .profile import (
    get_profile_summary, set_profile,
    get_user_prefs, set_user_tone, set_emoji, set_sticker,
    log_mood, get_mood_stats,
    todo_add, todo_list, todo_done, todo_clear,
)
from .memory import search_memories, add_memory, maybe_extract_fact, forget_memories, add_pinned, list_pins, unpin
from .sentiment import score_text

console = Console()

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OWNER = os.environ.get("OWNER_USERNAME")
NUDGE_ENABLED = os.environ.get("NUDGE_ENABLED", "true").lower() == "true"
NUDGE_EVERY_HOURS = int(os.environ.get("NUDGE_EVERY_HOURS", "6"))
NAME = "Кир"

def _parse_whitelist() -> set[int]:
    raw = os.environ.get("WHITELIST_IDS", "").strip()
    ids = set()
    for part in raw.replace(" ", "").split(","):
        if not part: continue
        try: ids.add(int(part))
        except ValueError: pass
    return ids

WHITELIST_ENFORCE = os.environ.get("WHITELIST_ENFORCE", "true").lower() == "true"
WHITELIST_IDS = _parse_whitelist()

session = AiohttpSession(timeout=120)
bot = Bot(token=TOKEN, session=session)
dp = Dispatcher()

LAST = {}  # chat_id -> {"user": str, "system": str, "reply": str}

class WhitelistMiddleware(BaseMiddleware):
    def __init__(self, allowed: set[int], enforce: bool = True):
        self.allowed = allowed; self.enforce = enforce
    async def __call__(self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]) -> Optional[Any]:
        if not self.enforce or not self.allowed:
            return await handler(event, data)
        tg_user = getattr(event, "from_user", None)
        user_id = getattr(tg_user, "id", None)
        if user_id in self.allowed:
            return await handler(event, data)
        try: console.print(f"blocked user_id={user_id}")
        except Exception: pass
        return None

dp.message.middleware(WhitelistMiddleware(WHITELIST_IDS, WHITELIST_ENFORCE))
dp.callback_query.middleware(WhitelistMiddleware(WHITELIST_IDS, WHITELIST_ENFORCE))

MAX_TG = 4096

async def typing_loop(chat_id: int, stop: asyncio.Event):
    while not stop.is_set():
        try: await bot.send_chat_action(chat_id, "typing")
        except Exception: pass
        await asyncio.sleep(4)

# -------- список команд ----------
COMMANDS = {
    "/start": "Приветствие и краткая помощь.",
    "/commands": "Показать список команд с описаниями.",
    "/ping": "Проверка, что я на связи.",
    "/myid": "Показать твой Telegram ID.",
    "/name <имя>": "Запомнить, как к тебе обращаться.",
    "/style <тон>": "Тон: warm|sweet|direct|neutral|playful|serious|sad.",
    "/emoji on|off": "Включить/выключить эмодзи для тебя.",
    "/sticker on|off": "Включить/выключить стикеры для тебя.",
    "/remember <текст>": "Сохранить факт в твою память.",
    "/forget <слово>": "Удалить записи, содержащие слово (у тебя).",
    "/mem [запрос]": "Показать релевантные воспоминания.",
    "/pin <текст>": "Закрепить важный факт (показывается в приоритете).",
    "/pins": "Список закреплённых фактов.",
    "/unpin <слово>": "Убрать закрепы по ключевому слову.",
    "/todo add <текст>": "Добавить задачу.",
    "/todo list": "Список задач (твои).",
    "/todo done <id>": "Отметить задачу выполненной.",
    "/todo clear": "Очистить список задач.",
    "/good": "Отметить, что последний ответ был удачным.",
    "/bad": "Отметить, что последний ответ был неудачным.",
    "/mood [дней]": "Эмо-дневник: средний тон за N дней (по умолчанию 7).",
}

@dp.message(Command("commands"))
async def cmd_commands(m: Message):
    text = "Доступные команды:\n" + "\n".join(f"{k} — {v}" for k, v in COMMANDS.items())
    await m.answer(text)

@dp.message(Command("start"))
async def cmd_start(m: Message):
    await m.answer(f"Привет. Я {NAME}. Пиши — отвечу.\nПодсказка: /commands — список команд.")

@dp.message(Command("myid"))
async def cmd_myid(m: Message):
    await m.answer(f"Твой Telegram ID: {m.from_user.id}")

@dp.message(Command("ping"))
async def cmd_ping(m: Message): await m.answer("Я на связи.")

@dp.message(Command("name"))
async def cmd_name(m: Message):
    from .profile import set_profile
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Используй: /name <твоё имя>")
    set_profile("name", parts[1].strip())
    await m.answer(f"Понял. Буду обращаться: {parts[1].strip()}.")

@dp.message(Command("style"))
async def cmd_style(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2:
        return await m.answer("Используй: /style warm|sweet|direct|neutral|playful|serious|sad")
    from .profile import set_user_tone
    tone = parts[1].strip().lower()
    set_user_tone(m.from_user.id, tone)
    await m.answer(f"Ок, стиль для тебя теперь: {tone}")

@dp.message(Command("emoji"))
async def cmd_emoji(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Используй: /emoji on|off")
    from .profile import set_emoji
    ok = parts[1].strip().lower() in {"on","yes","+","true","1","да"}
    set_emoji(m.from_user.id, ok)
    await m.answer("Эмодзи включены." if ok else "Эмодзи выключены.")

@dp.message(Command("sticker"))
async def cmd_sticker(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Используй: /sticker on|off")
    from .profile import set_sticker
    ok = parts[1].strip().lower() in {"on","yes","+","true","1","да"}
    set_sticker(m.from_user.id, ok)
    await m.answer("Стикеры включены." if ok else "Стикеры выключены.")

# ----- ПАМЯТЬ -----
@dp.message(Command("remember"))
async def cmd_remember(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Пример: /remember я люблю тёмное фэнтези")
    add_memory(parts[1].strip(), m.from_user.id, {"source":"user","chat": f"chat:{m.chat.id}", "chat_id": m.chat.id})
    await m.answer("Запомнил.")

@dp.message(Command("forget"))
async def cmd_forget(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Пример: /forget фэнтези")
    n = forget_memories(parts[1].strip(), m.from_user.id, chat_id=m.chat.id)
    await m.answer(f"Удалено записей: {n}.")

@dp.message(Command("mem"))
async def cmd_mem(m: Message):
    q = " ".join(m.text.split()[1:]) or "профиль"
    top = search_memories(q, m.from_user.id, k=7, chat_id=m.chat.id)
    if not top: return await m.answer("Подходящих записей нет.")
    await m.answer("Считаю важным:\n" + "\n".join(f"- {t}" for t in top))

# ----- ЗАКРЕПЫ -----
@dp.message(Command("pin"))
async def cmd_pin(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Пример: /pin не звонить утром до 10")
    add_pinned(parts[1].strip(), m.from_user.id, chat_id=m.chat.id)
    await m.answer("Закрепил.")

@dp.message(Command("pins"))
async def cmd_pins(m: Message):
    items = list_pins(m.from_user.id, chat_id=m.chat.id, limit=20)
    if not items: return await m.answer("Закрепов нет.")
    await m.answer("Мои закрепы:\n" + "\n".join(f"• {t}" for t in items))

@dp.message(Command("unpin"))
async def cmd_unpin(m: Message):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2: return await m.answer("Пример: /unpin утром")
    n = unpin(parts[1].strip(), m.from_user.id, chat_id=m.chat.id)
    await m.answer(f"Снято закрепов: {n}")

# ----- TODO -----
@dp.message(Command("todo"))
async def cmd_todo(m: Message):
    parts = m.text.split(maxsplit=2)
    if len(parts) == 1:
        return await m.answer("Используй: /todo add <текст> | /todo list | /todo done <id> | /todo clear")
    sub = parts[1].lower()
    if sub == "add":
        if len(parts) < 3: return await m.answer("Пример: /todo add поменять термопасту")
        tid = todo_add(m.from_user.id, parts[2])
        return await m.answer(f"Добавил задачу #{tid}.")
    if sub == "list":
        rows = todo_list(m.from_user.id)
        if not rows: return await m.answer("Список пуст.")
        lines = []
        for r in rows:
            mark = "✅" if r.done else "•"
            lines.append(f"{mark} #{r.id} {r.text}")
        return await m.answer("\n".join(lines))
    if sub == "done":
        if len(parts) < 3 or not parts[2].isdigit():
            return await m.answer("Пример: /todo done 3")
        ok = todo_done(m.from_user.id, int(parts[2]))
        return await m.answer("Готово." if ok else "Не нашёл такую задачу.")
    if sub == "clear":
        n = todo_clear(m.from_user.id)
        return await m.answer(f"Удалил {n} задач.")
    return await m.answer("Не понял. /todo add|list|done|clear")

# ----- ОЦЕНКИ -----
@dp.message(Command("good"))
async def cmd_good(m: Message):
    rec = LAST.get(m.chat.id)
    if not rec: return await m.answer("Нет последнего ответа для оценки.")
    from .feedback import log_example
    log_example(rec["user"], rec["system"], rec["reply"], label=1)
    await m.answer("Принято ✅")

@dp.message(Command("bad"))
async def cmd_bad(m: Message):
    rec = LAST.get(m.chat.id)
    if not rec: return await m.answer("Нет последнего ответа для оценки.")
    from .feedback import log_example
    log_example(rec["user"], rec["system"], rec["reply"], label=0)
    await m.answer("Ок ❌")

# ----- ЭМО-ДНЕВНИК -----
def _bar(v: float) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    idx = int(round((v + 1) / 2 * (len(blocks)-1)))
    return blocks[max(0, min(idx, len(blocks)-1))]

@dp.message(Command("mood"))
async def cmd_mood(m: Message):
    parts = m.text.split()
    days = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 7
    rows, overall = get_mood_stats(m.from_user.id, days=days)
    if not rows:
        return await m.answer("Пока недостаточно данных для статистики.")
    lines = [f"Эмо-дневник за {days} дн.  Средний тон: {overall:+.2f}"]
    for day, avg, cnt in rows:
        lines.append(f"{day}: {avg:+.2f} { _bar(avg) } (сообщений: {cnt})")
    await m.answer("\n".join(lines))

# ----- ДИАЛОГ -----
@dp.message(F.text)
async def handle_text(m: Message):
    user_text = m.text.strip()
    tg_uid = m.from_user.id

    # лог настроения пользователя
    s, label = score_text(user_text)
    try:
        log_mood(tg_uid, s, label)
    except Exception as e:
        console.print(f"mood log error: {e}")

    # персональный контекст
    profile = get_profile_summary(username=m.from_user.username)
    memories = search_memories(user_text, tg_uid, k=8, chat_id=m.chat.id)
    prefs = get_user_prefs(tg_uid)
    sys_prompt = system_prompt(profile, memories, prefs.tone, prefs.emoji_ok, prefs.sticker_ok)

    # typing...
    stop = asyncio.Event()
    typing_task = asyncio.create_task(typing_loop(m.chat.id, stop))
    try:
        reply = await asyncio.get_event_loop().run_in_executor(None, chat, sys_prompt, user_text)
    finally:
        stop.set()
        await typing_task

    LAST[m.chat.id] = {"user": user_text, "system": sys_prompt, "reply": reply}

    fact = maybe_extract_fact(user_text)
    if fact:
        add_memory(fact, tg_uid, {"source":"auto","chat": f"chat:{m.chat.id}", "chat_id": m.chat.id})

    # делим по абзацам и отправляем
    first = True
    for part in (reply or "").split("\n\n"):
        text = part[:MAX_TG]
        if not text: continue
        if first:
            await m.answer(text, disable_web_page_preview=True, request_timeout=120)
            first = False
        else:
            await bot.send_message(m.chat.id, text, disable_web_page_preview=True, request_timeout=120)

async def periodic_nudge():
    if not OWNER or not NUDGE_ENABLED: return
    while True:
        try:
            await bot.send_message(chat_id=f"@{OWNER}", text="Как ты? Составим план или разберём задачи?")
        except Exception as e:
            console.print(f"nudge error: {e}")
        await asyncio.sleep(60 * 60 * max(1, NUDGE_EVERY_HOURS))

async def main():
    if NUDGE_ENABLED:
        asyncio.create_task(periodic_nudge())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
