import os
import chromadb
from chromadb.config import Settings

# на всякий выключим телеметрию
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")
os.environ.setdefault("CHROMA_TELEMETRY", "0")

CHROMA_PATH = os.environ.get("CHROMA_PATH", "./data/chroma")
client = chromadb.PersistentClient(path=CHROMA_PATH, settings=Settings(anonymized_telemetry=False))

try:
    col = client.get_collection("memories")
except Exception as e:
    print("collection 'memories' not found or empty.", e)
    raise SystemExit(0)

# ids всегда возвращаются автоматически; указывать 'ids' в include нельзя
data = col.get(include=["metadatas", "documents"])
ids = data.get("ids") or []
metas = data.get("metadatas") or []

# выравнивание возможных списков списков
if ids and isinstance(ids[0], list): ids = ids[0]
if metas and isinstance(metas[0], list): metas = metas[0]

to_delete = [i for i, m in zip(ids, metas) if not m or "user" not in m]
print(f"Found {len(to_delete)} legacy records without 'user'.")
if to_delete:
    col.delete(ids=to_delete)
    print("Deleted.")
else:
    print("Nothing to delete.")
