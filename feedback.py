import os, json
from datetime import datetime

DATASET_PATH = os.environ.get("FEEDBACK_DATASET", "./data/datasets/feedback.jsonl")

def log_example(user_msg: str, system_prompt: str, reply: str, label: int | None):
    os.makedirs(os.path.dirname(DATASET_PATH), exist_ok=True)
    rec = {
        "ts": datetime.utcnow().isoformat(),
        "user": user_msg,
        "system": system_prompt,
        "reply": reply,
        "label": label,
    }
    with open(DATASET_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
