# bot/sentiment.py
# Лёгкий русскоязычный сентимент-анализ без внешних моделей.
# Возвращает score в диапазоне [-1..1] и label: negative|neutral|positive.
import re

POS = {
    "люблю","нравится","круто","класс","супер","отлично","счастлив","рад","огонь",
    "топ","кайф","мило","прикольно","хорошо","удобно","спасибо","спс","спасибооо",
}
NEG = {
    "ненавижу","не люблю","плохо","ужас","дерьмо","грусть","печаль","злюсь","злая","злой",
    "бля","блин","сука","тоска","тошно","херово","херня","жопа","бесит","раздражает","страшно",
}

EMO_PLUS = { "🙂","😊","😄","😁","😎","✨","👍","❤️","🥰","🤩","🔥","💪" }
EMO_MINUS= { "😞","😢","😭","😠","🤬","💔","☹️","🥲","👿","💀" }

def score_text(text: str) -> tuple[float, str]:
    t = text.lower()
    words = set(re.findall(r"[а-яa-zё]+", t, flags=re.I))
    p = len(words & POS)
    n = len(words & NEG)
    # эмодзи
    for ch in text:
        if ch in EMO_PLUS: p += 1
        if ch in EMO_MINUS: n += 1
    raw = p - n
    # нормируем грубо в [-1..1]
    if raw == 0:
        score = 0.0
    else:
        score = max(-1.0, min(1.0, raw / 5.0))
    label = "positive" if score > 0.2 else "negative" if score < -0.2 else "neutral"
    return score, label
