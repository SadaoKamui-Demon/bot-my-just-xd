# Telegram-компаньон (локально, Ollama)

## Шаги
1) Установи Ollama и модель: ollama pull qwen2.5:7b-instruct-q4_0
2) Создай и активируй venv:
   - python -m venv .venv && source .venv/bin/activate  (или используй .env)
3) Установи зависимости: pip install -r requirements.txt
4) Скопируй .env.example → .env, впиши TELEGRAM_BOT_TOKEN
5) Запусти: python -m bot.bot

## Команды
- /name <имя> — сохранить имя
- /remember <текст> — добавить факт в память
- /forget <слово> — удалить записи, где встречается слово
- /mem [запрос] — показать, что достанется из памяти
- обычный текст — диалог

Генерация идёт через локальный Ollama (OPENAI_BASE_URL=http://localhost:11434/v1). Платные ключи не нужны.
