#!/usr/bin/env python3
"""
LoRA fine-tune a small open model on the synthetic ARXML dataset.

This is the "goes beyond prompting" track. It is written to run for free on a
Colab/Kaggle T4 (or any modest GPU). It does NOT run in the project's test
sandbox (no GPU / weights), so it is kept dependency-isolated: install the ML
extras only when you actually fine-tune.

    pip install "transformers>=4.44" "peft>=0.12" "trl>=0.9" "datasets>=2.20" \
                "accelerate>=0.33" bitsandbytes
    python scripts/finetune_lora.py --data data/train_arxml.jsonl \
           --base Qwen/Qwen2.5-1.5B-Instruct --out out/arxml-lora

After training, export to GGUF and run the adapter-merged model in Ollama, or
load base+adapter with peft for evaluation against the validator
(scripts/make_dataset.py labels are validated, so you can score generated ARXML
with src.arxml_validator for an objective accuracy metric).
"""
import argparse


def main() -> None:
    p = argparse.ArgumentParser(description="LoRA SFT for the AUTOSAR copilot")
    p.add_argument("--data", default="data/train_arxml.jsonl")
    p.add_argument("--base", default="Qwen/Qwen2.5-1.5B-Instruct")
    p.add_argument("--out", default="out/arxml-lora")
    p.add_argument("--epochs", type=float, default=2.0)
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--grad-accum", type=int, default=8)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--max-seq", type=int, default=2048)
    p.add_argument("--4bit", dest="four_bit", action="store_true",
                   help="QLoRA 4-bit base (needs bitsandbytes; fits a T4)")
    args = p.parse_args()

    # Imports are inside main so the file is importable without the ML stack.
    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model_kwargs = {"torch_dtype": torch.bfloat16, "device_map": "auto"}
    if args.four_bit:
        from transformers import BitsAndBytesConfig
        model_kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(args.base, **model_kwargs)

    dataset = load_dataset("json", data_files=args.data, split="train")

    def format_chat(batch):
        # TRL applies the chat template; we just expose the "messages" field.
        return {"text": tokenizer.apply_chat_template(
            batch["messages"], tokenize=False, add_generation_prompt=False)}

    dataset = dataset.map(format_chat, remove_columns=dataset.column_names)

    peft_config = LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"])

    sft_config = SFTConfig(
        output_dir=args.out, num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr, max_seq_length=args.max_seq,
        logging_steps=10, save_strategy="epoch", bf16=True,
        warmup_ratio=0.03, lr_scheduler_type="cosine",
        gradient_checkpointing=True, report_to="none", dataset_text_field="text")

    trainer = SFTTrainer(model=model, args=sft_config,
                         train_dataset=dataset, peft_config=peft_config,
                         tokenizer=tokenizer)
    trainer.train()
    trainer.save_model(args.out)
    tokenizer.save_pretrained(args.out)
    print(f"Saved LoRA adapter to {args.out}")


if __name__ == "__main__":
    main()
