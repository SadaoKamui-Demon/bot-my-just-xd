
#!/usr/bin/env bash
set -e
BASE_MODEL=${BASE_MODEL:-"Qwen/Qwen2.5-7B-Instruct"}
DATA_DIR=${DATA_DIR:-"data/datasets"}
OUT_DIR=${OUT_DIR:-"./lora-qwen2.5-7b-kir"}

EPOCHS=${EPOCHS:-2}
LR=${LR:-1e-4}
BATCH=${BATCH:-1}
GA=${GA:-16}
SEQ=${SEQ:-2048}
LORA_R=${LORA_R:-16}
LORA_A=${LORA_A:-32}
LORA_D=${LORA_D:-0.05}

echo "Model: $BASE_MODEL"
echo "Data : $DATA_DIR/train.jsonl"
echo "Out : $OUT_DIR"

unsloth train
--model "$BASE_MODEL"
--dataset "$DATA_DIR/train.jsonl"
--eval_dataset "$DATA_DIR/val.jsonl"
--output_dir "$OUT_DIR"
--lora_r $LORA_R --lora_alpha $LORA_A --lora_dropout $LORA_D
--quantize 4bit
--epochs $EPOCHS
--learning_rate $LR
--batch_size $BATCH --gradient_accumulation $GA
--save_steps 200
--warmup_ratio 0.03
--max_seq_length $SEQ
