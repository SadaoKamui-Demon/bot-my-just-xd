import os
from datetime import datetime, timedelta
from sqlmodel import SQLModel, Field, Session, create_engine, select, col

DB_URL = os.environ.get("PROFILE_DB_URL", "sqlite:///./data/profile.db")
engine = create_engine(DB_URL, connect_args={"check_same_thread": False})

class Profile(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    key: str
    value: str

class UserPrefs(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    tg_user_id: int
    tone: str = "neutral"
    emoji_ok: bool = True
    sticker_ok: bool = True
    notes: str = ""

class MoodLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    tg_user_id: int
    ts: datetime = Field(default_factory=datetime.utcnow)  # UTC
    score: float
    label: str

class Todo(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    tg_user_id: int
    text: str
    done: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)

SQLModel.metadata.create_all(engine)

DEFAULT_PROFILE_SUMMARY = "Имя: {name}. Язык: ru-RU."

def set_profile(key: str, value: str):
    with Session(engine) as s:
        row = s.exec(select(Profile).where(Profile.key == key)).first()
        if row: row.value = value
        else: s.add(Profile(key=key, value=value))
        s.commit()

def get_profile_summary(username: str | None = None) -> str:
    with Session(engine) as s:
        rows = s.exec(select(Profile)).all()
    data = {r.key: r.value for r in rows}
    name = data.get("name", username or "Друг")
    return DEFAULT_PROFILE_SUMMARY.format(name=name)

def get_user_prefs(tg_user_id: int) -> UserPrefs:
    with Session(engine) as s:
        row = s.exec(select(UserPrefs).where(UserPrefs.tg_user_id == tg_user_id)).first()
        if not row:
            row = UserPrefs(tg_user_id=tg_user_id)
            s.add(row); s.commit(); s.refresh(row)
        return row

def set_user_tone(tg_user_id: int, tone: str):
    with Session(engine) as s:
        row = s.exec(select(UserPrefs).where(UserPrefs.tg_user_id == tg_user_id)).first()
        if not row: s.add(UserPrefs(tg_user_id=tg_user_id, tone=tone))
        else: row.tone = tone
        s.commit()

def set_emoji(tg_user_id: int, ok: bool):
    with Session(engine) as s:
        row = s.exec(select(UserPrefs).where(UserPrefs.tg_user_id == tg_user_id)).first()
        if not row: s.add(UserPrefs(tg_user_id=tg_user_id, emoji_ok=ok))
        else: row.emoji_ok = ok
        s.commit()

def set_sticker(tg_user_id: int, ok: bool):
    with Session(engine) as s:
        row = s.exec(select(UserPrefs).where(UserPrefs.tg_user_id == tg_user_id)).first()
        if not row: s.add(UserPrefs(tg_user_id=tg_user_id, sticker_ok=ok))
        else: row.sticker_ok = ok
        s.commit()

# ---------- ЭМО-ДНЕВНИК ----------
def log_mood(tg_user_id: int, score: float, label: str):
    with Session(engine) as s:
        s.add(MoodLog(tg_user_id=tg_user_id, score=score, label=label))
        s.commit()

def get_mood_stats(tg_user_id: int, days: int = 7):
    days = max(1, int(days))
    since = datetime.utcnow() - timedelta(days=days-1)
    with Session(engine) as s:
        rows = s.exec(
            select(MoodLog).where(
                (col(MoodLog.tg_user_id) == tg_user_id) & (col(MoodLog.ts) >= since)
            )
        ).all()
    bucket = {}
    for r in rows:
        key = r.ts.strftime("%Y-%m-%d")
        bucket.setdefault(key, []).append(r.score)
    out = []
    cur = since
    for _ in range(days):
        k = cur.strftime("%Y-%m-%d")
        vals = bucket.get(k, [])
        avg = sum(vals)/len(vals) if vals else 0.0
        out.append((k, avg, len(vals)))
        cur += timedelta(days=1)
    all_scores = [s for r in rows for s in [r.score]]
    overall = (sum(all_scores)/len(all_scores)) if all_scores else 0.0
    return out, overall

# ---------- TODO ----------
def todo_add(tg_user_id: int, text: str) -> int:
    with Session(engine) as s:
        row = Todo(tg_user_id=tg_user_id, text=text.strip())
        s.add(row); s.commit(); s.refresh(row)
        return row.id

def todo_list(tg_user_id: int) -> list[Todo]:
    with Session(engine) as s:
        return s.exec(select(Todo).where(col(Todo.tg_user_id) == tg_user_id).order_by(Todo.done, Todo.id)).all()

def todo_done(tg_user_id: int, todo_id: int) -> bool:
    with Session(engine) as s:
        row = s.exec(select(Todo).where((col(Todo.tg_user_id) == tg_user_id) & (col(Todo.id) == todo_id))).first()
        if not row: return False
        row.done = True; s.commit(); return True

def todo_clear(tg_user_id: int) -> int:
    with Session(engine) as s:
        rows = s.exec(select(Todo).where(col(Todo.tg_user_id) == tg_user_id)).all()
        n = len(rows)
        for r in rows: s.delete(r)
        s.commit()
        return n
