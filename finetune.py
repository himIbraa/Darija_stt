"""LoRA fine-tuning of Whisper (turbo or large-v3) on pieces made by prepare_data.py, then export
to faster-whisper (CTranslate2), so the result runs in the app, the CLI and on servers without PyTorch.

    python finetune.py --base turbo    --data data/train/cafe --name turbo-cafe
    python finetune.py --base large-v3 --data data/train/cafe data/train/company --name large-v3-company
    python finetune.py --base turbo --name turbo-cafe --export-only      (re-export the best checkpoint)

Result: models/ft/<name>/ct2  -> shows up as engine "ft-<name>" in app.py, transcribe.py, evaluate.py.

What the training teaches, besides the data itself:
  * language token <|ar|> (the app's "Verbatim Darija" mode) with French kept in Latin letters;
  * half the examples carry a context prompt like the app's (an example sentence + hotwords, some
    spoken in the clip and some not), so the glossary/hotwords keep working after fine-tuning;
  * half the examples carry timestamps, so faster-whisper still cuts long audio into segments.
Needs: torch (CUDA), transformers, peft, ctranslate2. Measured on an RTX 3050 6 GB.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

# Everything is local: without this, saving a LoRA checkpoint waits minutes on Hugging Face Hub lookups.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from darija_stt import MODELS_DIR, cuda_setup  # noqa: F401
from darija_stt.glossary import Glossary

BASES = {"turbo": MODELS_DIR / "hf" / "openai--whisper-large-v3-turbo",
         "large-v3": MODELS_DIR / "hf" / "openai--whisper-large-v3"}
FT_DIR = MODELS_DIR / "ft"
LATIN = re.compile(r"[A-Za-zÀ-ÿ]")
PROMPT_SENTENCES = [
    "إيه c'est vrai، بصح le problème هو باللي les gens ما يفهموش، donc لازم نشرحو مليح.",
    "اليوم عندنا réunion على le projet، لازم نديرو la mise à jour تاع le serveur ونبعثو le rapport لل client.",
    "خويا شوف le planning تاع la semaine، عندنا la livraison نهار الخميس و le client راهو يستنى.",
    "صراحة l'application خدامة مليح، بصح كاين un problème في la base de données.",
    "ما نقدروش نكملو بلا la validation تاع le chef، donc نبعثولو un mail اليوم.",
]


# ---------------------------------------------------------------- data
def load_rows(dirs: list[str]) -> list[dict]:
    rows = []
    for d in dirs:
        for line in open(Path(d) / "manifest.jsonl", encoding="utf-8"):
            r = json.loads(line)
            r["path"] = str(Path(d) / r["audio"])
            rows.append(r)
    return rows


class Features:
    """Log-mel features of each piece: kept in RAM for small sets (0.75 MB a piece), computed when
    needed for big ones (pseudo-labelled hours would not fit in 16 GB of RAM)."""

    def __init__(self, rows, fe, max_cached: int = 1500):
        self.rows, self.fe = rows, fe
        self.cache = [self._make(i) for i in range(len(rows))] if len(rows) <= max_cached else None

    def _make(self, i: int):
        import torch

        audio, sr = sf.read(self.rows[i]["path"], dtype="float32")
        assert sr == 16000, self.rows[i]["path"]
        f = self.fe(audio, sampling_rate=16000, return_tensors="np").input_features[0]
        return torch.from_numpy(f).to(torch.float16)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        return self.cache[i] if self.cache is not None else self._make(i)


def features(rows, fe) -> Features:
    return Features(rows, fe)


class Encoder:
    """Turns one row into decoder input ids + labels, with random prompt / timestamps."""

    def __init__(self, tok, rows, glossary: Glossary, prompt_prob: float, ts_prob: float):
        ids = tok.convert_tokens_to_ids
        self.tok = tok
        self.sot, self.lang, self.task = ids("<|startoftranscript|>"), ids("<|ar|>"), ids("<|transcribe|>")
        self.notime, self.eot, self.prev, self.ts0 = (ids("<|notimestamps|>"), ids("<|endoftext|>"),
                                                     ids("<|startofprev|>"), ids("<|0.00|>"))
        self.prompt_prob, self.ts_prob = prompt_prob, ts_prob
        pool = set(glossary.hotwords) | {c["latin"] for c in glossary.corrections}
        pool |= {w.strip(".,،؟?!:;\"") for r in rows for w in r["text"].split() if LATIN.search(w)}
        self.term_pool = sorted(p for p in pool if len(p) > 1)
        self.sentences = PROMPT_SENTENCES + ([glossary.bilingual_prompt] if glossary.bilingual_prompt else [])
        self.texts = [r["text"] for r in rows]

    def text_ids(self, text: str) -> list[int]:
        return self.tok.encode(" " + text.strip(), add_special_tokens=False)

    def ts(self, t: float) -> int:
        return self.ts0 + min(1500, max(0, round(t / 0.02)))

    def prompt(self, row, rng) -> str:
        spoken = [w.strip(".,،؟?!:;\"") for w in row["text"].split() if LATIN.search(w)]
        terms = [w for w in dict.fromkeys(spoken) if rng.random() < 0.6]
        terms += rng.sample(self.term_pool, k=min(len(self.term_pool), rng.randint(2, 8)))
        rng.shuffle(terms)
        r = rng.random()
        if r < 0.5:
            lead = rng.choice(self.sentences)
        elif r < 0.8:   # some unrelated earlier speech, like Whisper's "previous text"
            lead = " ".join(rng.choice(self.texts).split()[:25])
        else:
            lead = ""
        return " ".join(p for p in (lead, " ".join(dict.fromkeys(terms))) if p)

    def __call__(self, row, rng, plain: bool = False) -> tuple[list[int], list[int]]:
        use_ts = not plain and row.get("segments") and rng.random() < self.ts_prob
        if use_ts:
            body = []
            for s, e, t in row["segments"]:
                body += [self.ts(s)] + self.text_ids(t) + [self.ts(e)]
        else:
            body = self.text_ids(row["text"])
        head = [self.sot, self.lang, self.task] + ([] if use_ts else [self.notime])
        prompt = []
        if not plain and rng.random() < self.prompt_prob:
            room = 448 - len(head) - len(body) - 2
            p_ids = self.text_ids(self.prompt(row, rng))[-min(room, 160):] if room > 8 else []
            prompt = [self.prev] + p_ids if p_ids else []
        seq = (prompt + head + body + [self.eot])[:448]
        inp, lab = seq[:-1], seq[1:]
        lab = [-100] * len(prompt) + lab[len(prompt):]   # never learn to produce the prompt itself
        return inp, lab


def batches(idx: list[int], size: int):
    for i in range(0, len(idx), size):
        yield idx[i:i + size]


# ---------------------------------------------------------------- train
def train(a) -> Path:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import (WhisperFeatureExtractor, WhisperForConditionalGeneration, WhisperTokenizerFast,
                              get_cosine_schedule_with_warmup)

    torch.manual_seed(a.seed)
    rng = random.Random(a.seed)
    base, out = BASES[a.base], FT_DIR / a.name
    if not (base / "model.safetensors").exists():
        raise SystemExit(f"{base} missing: python -m darija_stt.fast_download train-{a.base}")
    out.mkdir(parents=True, exist_ok=True)

    rows = load_rows(a.data)
    if a.exclude:   # test episodes (same rule as prepare_data.py --exclude)
        bad = {re.sub(r"_\d+$", "", Path(n).stem) for n in json.load(open(a.exclude, encoding="utf-8"))}
        rows = [r for r in rows if r["episode"] not in bad]
        print(f"left out {len(bad)} test episodes", flush=True)
    human = lambda r: not str(r.get("source", "")).endswith("-pl")     # pseudo-labelled rows end in -pl
    eps = sorted({r["episode"] for r in rows if human(r)})             # dev = human transcripts only
    dev_eps = set(random.Random(a.seed).sample(eps, k=min(a.dev_episodes, max(len(eps) - 1, 0))))
    tr = [r for r in rows if r["episode"] not in dev_eps]
    dv = [r for r in rows if r["episode"] in dev_eps]
    n_pl = sum(not human(r) for r in tr)
    if a.human_repeat > 1:          # keep the small human-transcribed set from drowning in pseudo-labels
        tr += [r for r in tr if human(r)] * (a.human_repeat - 1)
    hours = sum(r["duration"] for r in tr) / 3600
    print(f"train {len(tr)} pieces ({hours:.2f} h, {n_pl} pseudo-labelled) | dev {len(dv)} pieces "
          f"from {len(dev_eps)} episodes", flush=True)

    fe = WhisperFeatureExtractor.from_pretrained(base)
    tok = WhisperTokenizerFast.from_pretrained(base)
    t0 = time.perf_counter()
    f_tr, f_dv = features(tr, fe), features(dv, fe)
    print(f"features ready ({time.perf_counter() - t0:.0f} s)", flush=True)
    enc = Encoder(tok, tr, Glossary.load(), a.prompt_prob, a.ts_prob)

    model = WhisperForConditionalGeneration.from_pretrained(base, dtype=torch.bfloat16, attn_implementation="sdpa")
    model.config.use_cache = False
    model.config.apply_spec_augment, model.config.mask_time_prob, model.config.mask_time_length = True, 0.05, 10
    model.config.mask_feature_prob, model.config.mask_feature_length = 0.05, 10
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    lcfg = LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, bias="none",
                      target_modules=a.targets.split(","))
    model = get_peft_model(model, lcfg).cuda()
    if a.init_adapter:      # continue from a saved checkpoint (e.g. a run that was stopped)
        from peft import set_peft_model_state_dict
        from safetensors.torch import load_file

        set_peft_model_state_dict(model, load_file(str(Path(a.init_adapter) / "adapter_model.safetensors")))
        print(f"started from {a.init_adapter}", flush=True)
    model.print_trainable_parameters()

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=0.01)
    steps_per_epoch = math.ceil(len(tr) / (a.batch * a.accum))
    total = a.max_steps or a.epochs * steps_per_epoch
    sched = get_cosine_schedule_with_warmup(opt, min(a.warmup, total // 10 + 1), total)
    ce = torch.nn.CrossEntropyLoss(ignore_index=-100)

    def step_loss(feats, pairs):
        L = max(len(p[0]) for p in pairs)
        inp = torch.full((len(pairs), L), enc.eot, dtype=torch.long)
        lab = torch.full((len(pairs), L), -100, dtype=torch.long)
        for k, (i, l) in enumerate(pairs):
            inp[k, :len(i)], lab[k, :len(l)] = torch.tensor(i), torch.tensor(l)
        x = torch.stack(feats).cuda().to(torch.bfloat16)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(input_features=x, decoder_input_ids=inp.cuda()).logits
        return ce(logits.float().flatten(0, 1), lab.cuda().flatten())

    @torch.no_grad()
    def dev_loss() -> float:
        if not dv:
            return float("nan")
        model.eval()
        tot = n = 0.0
        for b in batches(list(range(len(dv))), a.batch):
            pairs = [enc(dv[i], rng, plain=True) for i in b]
            ntok = sum(sum(1 for t in p[1] if t != -100) for p in pairs)
            tot += step_loss([f_dv[i] for i in b], pairs).item() * ntok
            n += ntok
        model.train()
        return tot / max(n, 1)

    @torch.no_grad()
    def sample(k: int = 2) -> None:
        model.eval()
        for i in range(min(k, len(dv))):
            x = f_dv[i][None].cuda().to(torch.bfloat16)
            ids = model.generate(input_features=x, language="ar", task="transcribe", max_new_tokens=160)
            print(f"    ref: {dv[i]['text'][:160]}\n    out: {tok.decode(ids[0], skip_special_tokens=True)[:160]}",
                  flush=True)
        model.train()

    log = {"base": a.base, "data": a.data, "train_hours": round(hours, 2), "epochs": [], "args": vars(a)}
    best, step = dev_loss(), 0
    print(f"dev loss before training: {best:.4f}", flush=True)
    log["dev_loss_start"] = round(best, 4)
    model.save_pretrained(out / "adapter")      # until something better exists
    model.train()
    t0 = time.perf_counter()
    for epoch in range(1, a.epochs + 1):
        order = list(range(len(tr)))
        rng.shuffle(order)
        run, nb = 0.0, 0
        for bi, b in enumerate(batches(order, a.batch)):
            loss = step_loss([f_tr[i] for i in b], [enc(tr[i], rng) for i in b])
            (loss / a.accum).backward()
            run, nb = run + loss.item(), nb + 1
            if (bi + 1) % a.accum == 0 or bi == math.ceil(len(order) / a.batch) - 1:
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                opt.step()
                sched.step()
                opt.zero_grad(set_to_none=True)
                step += 1
                if step % 10 == 0 or step <= 3:
                    print(f"  step {step}/{total}  loss {run / nb:.4f}  lr {sched.get_last_lr()[0]:.2e}  "
                          f"{time.perf_counter() - t0:.0f} s  gpu {torch.cuda.max_memory_allocated() / 2**30:.1f} GB",
                          flush=True)
                if a.eval_every and step % a.eval_every == 0:     # big data: check dev more often than per epoch
                    d = dev_loss()
                    tag = ""
                    if d < best:
                        best, tag = d, "  <- best, saved"
                        model.save_pretrained(out / "adapter")
                        log["best_epoch"] = round(epoch - 1 + (bi + 1) / math.ceil(len(order) / a.batch), 2)
                    log.setdefault("evals", []).append({"step": step, "dev_loss": round(d, 4)})
                    print(f"  step {step}: dev loss {d:.4f}{tag}", flush=True)
                if a.max_steps and step >= a.max_steps:
                    break
        d = dev_loss()
        log["epochs"].append({"epoch": epoch, "train_loss": round(run / max(nb, 1), 4), "dev_loss": round(d, 4),
                              "minutes": round((time.perf_counter() - t0) / 60, 1)})
        tag = ""
        if d < best:
            best, tag = d, "  <- best, saved"
            model.save_pretrained(out / "adapter")
            log["best_epoch"] = epoch
        print(f"epoch {epoch}: train loss {run / max(nb, 1):.4f} | dev loss {d:.4f}{tag}  "
              f"({(time.perf_counter() - t0) / 60:.1f} min, GPU peak {torch.cuda.max_memory_allocated() / 2**30:.1f} GB)",
              flush=True)
        sample()
        (out / "train_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
        if a.max_steps and step >= a.max_steps:
            break
    log["dev_loss_best"] = round(best, 4)
    (out / "train_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    del model, opt
    torch.cuda.empty_cache()
    return out


# ---------------------------------------------------------------- export
def export(a) -> Path:
    import torch
    from ctranslate2.converters import TransformersConverter
    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration

    base, out = BASES[a.base], FT_DIR / a.name
    tmp = out / "merged"
    on_gpu = torch.cuda.is_available()
    print(f"export: merging LoRA into {base.name} ({'GPU fp16' if on_gpu else 'CPU fp32'})", flush=True)
    model = WhisperForConditionalGeneration.from_pretrained(
        base, dtype=torch.float16 if on_gpu else torch.float32, device_map="cuda" if on_gpu else None)
    model = PeftModel.from_pretrained(model, out / "adapter").merge_and_unload()
    model.generation_config.forced_decoder_ids = None
    model.config.apply_spec_augment = False
    model.half().save_pretrained(tmp, safe_serialization=True)
    del model
    torch.cuda.empty_cache()
    for f in base.iterdir():   # tokenizer / feature-extractor files, unchanged by LoRA
        if f.suffix in (".json", ".txt") and "index" not in f.name and                 f.name not in ("config.json", "generation_config.json"):
            shutil.copy(f, tmp / f.name)
    print("export: converting to CTranslate2 int8 (faster-whisper)", flush=True)
    TransformersConverter(str(tmp), copy_files=["tokenizer.json", "preprocessor_config.json"]).convert(
        str(out / "ct2"), quantization="int8_float16", force=True)
    shutil.rmtree(tmp, ignore_errors=True)
    log_f = out / "train_log.json"
    log = json.loads(log_f.read_text(encoding="utf-8")) if log_f.exists() else {}
    meta = {"base": f"whisper-{a.base}", "train_hours": log.get("train_hours"), "data": log.get("data"),
            "best_epoch": log.get("best_epoch"), "dev_loss": log.get("dev_loss_best"),
            "dev_loss_start": log.get("dev_loss_start"), "date": str(date.today())}
    (out / "ct2" / "finetune_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"done: {out / 'ct2'}  -> engine 'ft-{a.name}'", flush=True)
    return out / "ct2"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", choices=list(BASES), default="turbo")
    ap.add_argument("--data", nargs="+", default=["data/train/cafe"])
    ap.add_argument("--name", required=True)
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--targets", default="q_proj,k_proj,v_proj,out_proj,fc1,fc2")
    ap.add_argument("--batch", type=int, default=4, help="pieces per GPU step (lower it if out of memory)")
    ap.add_argument("--accum", type=int, default=4, help="steps per update (batch x accum = effective batch)")
    ap.add_argument("--warmup", type=int, default=20)
    ap.add_argument("--prompt-prob", type=float, default=0.5)
    ap.add_argument("--ts-prob", type=float, default=0.5)
    ap.add_argument("--exclude", help="json list of test files: their episodes are not trained on")
    ap.add_argument("--dev-episodes", type=int, default=2)
    ap.add_argument("--init-adapter", help="start from this saved LoRA adapter folder instead of from zero")
    ap.add_argument("--eval-every", type=int, default=0, help="also check the dev loss every N updates")
    ap.add_argument("--human-repeat", type=int, default=1,
                    help="repeat human-transcribed pieces N times when mixed with pseudo-labels")
    ap.add_argument("--max-steps", type=int, default=0, help="stop early (quick tests)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--no-export", action="store_true")
    a = ap.parse_args()
    if not a.export_only:
        train(a)
    if not a.no_export:
        export(a)


if __name__ == "__main__":
    main()
