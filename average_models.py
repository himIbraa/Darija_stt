"""Average fine-tuned models (weight averaging): one model, same speed, often a little better.

    .venv\\Scripts\\python average_models.py --models turbo-cafe-exp turbo-cafe-pl-exp --weights 0.5 0.5 ^
        --name turbo-cafe-avg

Each fine-tuned model is the base + a LoRA change. The changes are added with the given weights
(exactly: PEFT "cat" combination), saved as models/ft/<name>/adapter and exported like finetune.py
does, so the result shows up as engine ft-<name>.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import date

os.environ.setdefault("HF_HUB_OFFLINE", "1")

from finetune import BASES, FT_DIR, export  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True, help="names under models/ft/")
    ap.add_argument("--weights", nargs="+", type=float, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--base", choices=list(BASES), default="turbo")
    a = ap.parse_args()
    assert len(a.models) == len(a.weights)

    import torch
    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration

    out = FT_DIR / a.name
    tmp = out / "_avg"
    shutil.rmtree(tmp, ignore_errors=True)
    model = WhisperForConditionalGeneration.from_pretrained(BASES[a.base], dtype=torch.float32)
    names = [f"m{i}" for i in range(len(a.models))]
    model = PeftModel.from_pretrained(model, FT_DIR / a.models[0] / "adapter", adapter_name=names[0])
    for n, m in zip(names[1:], a.models[1:]):
        model.load_adapter(FT_DIR / m / "adapter", adapter_name=n)
    model.add_weighted_adapter(names, a.weights, adapter_name="avg", combination_type="cat")
    model.set_adapter("avg")
    model.save_pretrained(tmp, selected_adapters=["avg"])
    src = tmp / "avg" if (tmp / "avg").exists() else tmp
    shutil.rmtree(out / "adapter", ignore_errors=True)
    shutil.copytree(src, out / "adapter")
    shutil.rmtree(tmp, ignore_errors=True)
    del model

    logs = [json.loads((FT_DIR / m / "train_log.json").read_text(encoding="utf-8"))
            for m in a.models if (FT_DIR / m / "train_log.json").exists()]
    (out / "train_log.json").write_text(json.dumps({
        "averaged": dict(zip(a.models, a.weights)), "date": str(date.today()),
        "train_hours": max((l.get("train_hours") or 0 for l in logs), default=None),
        "data": sorted({d for l in logs for d in (l.get("data") or [])})}, indent=2), encoding="utf-8")
    print(f"averaged {dict(zip(a.models, a.weights))} -> {out / 'adapter'}", flush=True)
    export(argparse.Namespace(base=a.base, name=a.name))


if __name__ == "__main__":
    main()
