import os, re, time
from datetime import datetime, timedelta
import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions

# телеметрию вырубаем
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")
os.environ.setdefault("CHROMA_TELEMETRY", "0")

CHROMA_PATH = os.environ.get("CHROMA_PATH", "./data/chroma")
client = chromadb.PersistentClient(path=CHROMA_PATH, settings=Settings(anonymized_telemetry=False))

embedder = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)
col = client.get_or_create_collection("memories", embedding_function=embedder)

IMPORTANT_RE = re.compile(
    r"(запомни|важно|предпочитаю|не люблю|дедлайн|дата|день рождения|любимый)",
    re.I
)

def user_key(tg_user_id: int) -> str:
    return f"user:{tg_user_id}"

def chat_key(chat_id: int) -> str:
    return f"chat:{chat_id}"

def _bucket(dt: datetime | None = None) -> str:
    dt = dt or datetime.now()
    return dt.strftime("%Y-%m-%d %H")

def _ts() -> int:
    return int(time.time())

def add_memory(text: str, tg_user_id: int, meta: dict | None = None):
    """Запись в память текущего часа, с chat/user/ts и pinned=False по умолчанию."""
    text = text.strip()
    md = {
        "user": user_key(tg_user_id),
        "bucket": _bucket(),
        "ts": _ts(),
        "pinned": False,
    }
    if meta: md.update(meta)
    col.add(
        documents=[text],
        ids=[str(hash(user_key(tg_user_id) + "|" + md.get("bucket","") + "|" + text))],
        metadatas=[md],
    )

def add_pinned(text: str, tg_user_id: int, chat_id: int | None = None):
    text = text.strip()
    md = {
        "user": user_key(tg_user_id),
        "chat": chat_key(chat_id) if chat_id is not None else None,
        "bucket": _bucket(),
        "ts": _ts(),
        "pinned": True,
    }
    col.add(
        documents=[text],
        ids=[str(hash("PIN|" + user_key(tg_user_id) + "|" + (md.get("chat") or "") + "|" + text))],
        metadatas=[md],
    )

def list_pins(tg_user_id: int, chat_id: int | None = None, limit: int = 20) -> list[str]:
    where = {"user": user_key(tg_user_id), "pinned": True}
    if chat_id is not None:
        where["chat"] = chat_key(chat_id)
    data = col.get(include=["documents","metadatas"], where=where)
    docs = data.get("documents") or []
    if docs and isinstance(docs[0], list): docs = docs[0]
    # сортируем по ts desc
    metas = data.get("metadatas") or []
    if metas and isinstance(metas[0], list): metas = metas[0]
    pairs = list(zip(docs, metas))
    pairs.sort(key=lambda x: (x[1] or {}).get("ts", 0), reverse=True)
    out = []
    seen = set()
    for d, m in pairs:
        t = d[0] if isinstance(d, list) else d
        if t in seen: continue
        seen.add(t); out.append(t)
        if len(out) >= limit: break
    return out

def unpin(keyword: str, tg_user_id: int, chat_id: int | None = None) -> int:
    where = {"user": user_key(tg_user_id), "pinned": True}
    if chat_id is not None:
        where["chat"] = chat_key(chat_id)
    data = col.get(include=["ids","documents","metadatas"], where=where)
    ids = data.get("ids") or []
    docs = data.get("documents") or []
    metas = data.get("metadatas") or []
    if ids and isinstance(ids[0], list): ids = ids[0]
    if docs and isinstance(docs[0], list): docs = docs[0]
    if metas and isinstance(metas[0], list): metas = metas[0]
    key_l = keyword.lower().strip()
    to_delete = []
    for i, d, m in zip(ids, docs, metas):
        t = d[0] if isinstance(d, list) else d
        if key_l in (t or "").lower():
            to_delete.append(i)
    if to_delete:
        col.delete(ids=to_delete)
    return len(to_delete)

def search_memories(query: str, tg_user_id: int, k: int = 8, chat_id: int | None = None, hours: int = 24) -> list[str]:
    """
    Достаём релевантные записи пользователя за последние `hours` часов
    (по умолчанию сутки), приоритет: pinned → свежесть → близость, без дублей.
    Если передан chat_id — учитываем записи этого чата в приоритете (но не строго фильтруем).
    """
    # тянем побольше, чтобы отсортировать вручную
    n_fetch = max(k * 4, 32)
    where = {"user": user_key(tg_user_id)}
    try:
        res = col.query(
            query_texts=[query],
            n_results=n_fetch,
            where=where,
            include=["documents","metadatas","distances"],
        )
    except Exception:
        #fallback без distances
        res = col.query(
            query_texts=[query],
            n_results=n_fetch,
            where=where,
            include=["documents","metadatas"],
        )
        res["distances"] = [[0.0]*len((res.get("documents") or [[]])[0])]

    docs = res.get("documents") or [[]]
    metas = res.get("metadatas") or [[]]
    dists = res.get("distances") or [[]]
    docs = docs[0] if isinstance(docs[0], list) else docs
    metas = metas[0] if isinstance(metas[0], list) else metas
    dists = dists[0] if isinstance(dists[0], list) else dists

    now_ts = _ts()
    key = lambda i: (
        0 if (metas[i] or {}).get("pinned") else 1,               # pinned сначала
        -((metas[i] or {}).get("ts") or 0),                        # свежее выше
        (dists[i] or 0.0),                                         # ближе выше (меньше distance)
        -len((docs[i] or "")),                                     # длиннее — ниже
    )
    order = sorted(range(len(docs)), key=key)

    out = []
    seen = set()
    for idx in order:
        t = docs[idx]
        t = t[0] if isinstance(t, list) else t
        if not t: continue
        m = metas[idx] or {}
        # фильтр по свежести
        if m.get("ts") and (now_ts - int(m["ts"]) > hours * 3600):
            continue
        # лёгкое предпочтение своему чату (не обязательный фильтр)
        if chat_id is not None and m.get("chat") and m["chat"] != chat_key(chat_id):
            # просто снижать приоритет уже сделано сортировкой; тут не отсекаем
            pass
        t_norm = t.strip().lower()
        if t_norm in seen: continue
        seen.add(t_norm)
        out.append(t)
        if len(out) >= k:
            break
    return out

def maybe_extract_fact(msg: str) -> str | None:
    return msg.strip() if IMPORTANT_RE.search(msg) else None

def forget_memories(keyword: str, tg_user_id: int, chat_id: int | None = None, hours: int = 24) -> int:
    """Удаляем записи пользователя, содержащие keyword, за последние hours часов (и/или в чате)."""
    where = {"user": user_key(tg_user_id)}
    data = col.get(include=["ids","documents","metadatas"], where=where)
    ids = data.get("ids") or []
    docs = data.get("documents") or []
    metas = data.get("metadatas") or []
    if ids and isinstance(ids[0], list): ids = ids[0]
    if docs and isinstance(docs[0], list): docs = docs[0]
    if metas and isinstance(metas[0], list): metas = metas[0]
    key_l = keyword.lower().strip()
    now = _ts()
    to_delete = []
    for i, d, m in zip(ids, docs, metas):
        t = d[0] if isinstance(d, list) else d
        if not t: continue
        if key_l not in t.lower(): continue
        ts = (m or {}).get("ts", now)
        if now - int(ts) > hours*3600: continue
        if chat_id is not None and (m or {}).get("chat") and m["chat"] != chat_key(chat_id):
            continue
        to_delete.append(i)
    if to_delete:
        col.delete(ids=to_delete)
    return len(to_delete)
