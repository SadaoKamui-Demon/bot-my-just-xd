from fastapi import FastAPI
from pydantic import BaseModel
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import PeftModel
import torch, os

BASE = os.environ.get("KIR_BASE_MODEL", "Qwen/Qwen2.5-7B-Instruct")
ADAPTER = os.environ.get("KIR_LORA_DIR", "./lora-qwen2.5-7b-kir")

tok = AutoTokenizer.from_pretrained(BASE, use_fast=True)
base = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float16, device_map="auto")
model = PeftModel.from_pretrained(base, ADAPTER)

app = FastAPI(title="Kir LoRA Server")

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    model: str = "kir-lora"
    messages: list[Message]
    temperature: float = 0.4
    max_tokens: int = 400

@app.post("/v1/chat/completions")
def chat(req: ChatRequest):
    sys = "\n".join(m.content for m in req.messages if m.role == "system")
    usr = "\n".join(m.content for m in req.messages if m.role == "user")
    prompt = (sys + "\n\n" + usr).strip()
    ids = tok(prompt, return_tensors="pt").to(model.device)
    out = model.generate(**ids, do_sample=True, temperature=req.temperature,
                         max_new_tokens=req.max_tokens)
    text = tok.decode(out[0], skip_special_tokens=True)
    if text.startswith(prompt):
        text = text[len(prompt):].lstrip()
    return {"choices":[{"message":{"role":"assistant","content":text}}]}
