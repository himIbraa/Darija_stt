"""Merge an EL-ANKA Algerian Darija LoRA into its Whisper base and convert it for faster-whisper.

    .venv\\Scripts\\python -m darija_stt.convert_elanka lite      (EL-ANKA-Lite, whisper-small base, ~1 GB download)
    .venv\\Scripts\\python -m darija_stt.convert_elanka medium    (EL-ANKA, whisper-medium base, ~3 GB download)

Why: EL-ANKA ships only a LoRA adapter, and its tokenizer_config.json breaks
WhisperProcessor.from_pretrained (known issue on its model card). We take the processor
from the untouched base model (the LoRA does not change the vocabulary), merge the adapter,
then convert to CTranslate2 so it gets the same fast pipeline (VAD, hotwords, int8) as large-v3.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from . import cuda_setup  # noqa: F401
from .engines import ELANKA_VARIANTS, _local


def convert(variant: str) -> Path:
    import torch
    from ctranslate2.converters import TransformersConverter
    from huggingface_hub import hf_hub_download
    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    base_repo, adapter_repo, out = ELANKA_VARIANTS[variant]
    base, adapter = _local(base_repo, base_repo), _local(adapter_repo, adapter_repo)
    tmp = Path(tempfile.mkdtemp(prefix="elanka_merged_"))
    try:
        print(f"1/3 loading {base} + LoRA {adapter}", flush=True)
        model = WhisperForConditionalGeneration.from_pretrained(base, dtype=torch.float32)
        model = PeftModel.from_pretrained(model, adapter).merge_and_unload()
        model.generation_config.forced_decoder_ids = None

        print(f"2/3 saving merged model to {tmp}", flush=True)
        model.save_pretrained(tmp, safe_serialization=True)
        WhisperProcessor.from_pretrained(base).save_pretrained(tmp)
        del model
        # transformers 5 writes a combined processor_config.json; CTranslate2 wants the classic files.
        for fn in ("preprocessor_config.json", "tokenizer.json"):
            if not (tmp / fn).exists():
                src = Path(base) / fn if Path(base).is_dir() else Path(hf_hub_download(base_repo, fn))
                shutil.copy(src, tmp / fn)

        print(f"3/3 converting to CTranslate2 (float16) -> {out}", flush=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        TransformersConverter(
            str(tmp), copy_files=["tokenizer.json", "preprocessor_config.json"]
        ).convert(str(out), quantization="float16", force=True)
        print("done.", flush=True)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for v in sys.argv[1:] or ["lite"]:
        convert(v)
