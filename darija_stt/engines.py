"""Speech-to-text engines behind one interface. Only one model is kept in GPU memory at a time."""
from __future__ import annotations

import gc
import json
import os
import re
import time
from dataclasses import dataclass, field

import numpy as np

from . import MODELS_DIR, cuda_setup  # noqa: F401  (cuda_setup must run before faster_whisper)
from .audio import SAMPLE_RATE

# variant -> (whisper base repo, LoRA repo, converted CTranslate2 dir)
ELANKA_VARIANTS = {
    "medium": ("openai/whisper-medium", "algerian-nlp/EL-ANKA", MODELS_DIR / "el-anka-medium-ct2"),
    "lite": ("openai/whisper-small", "algerian-nlp/EL-ANKA-Lite", MODELS_DIR / "el-anka-lite-ct2"),
}


def _local(repo: str, fallback: str) -> str:
    """Use the copy fetched by darija_stt.fast_download if present, else let the library download it."""
    p = MODELS_DIR / "hf" / repo.replace("/", "--")
    complete = p.is_dir() and not any(p.glob("*.part")) and (
        (p / "model.bin").exists() or any(p.glob("*.safetensors")))
    return str(p) if complete else fallback


# name -> how to load it. "notes" is shown in the UI.
ENGINES: dict[str, dict] = {
    "whisper-large-v3": dict(
        kind="whisper", model=_local("Systran/faster-whisper-large-v3", "large-v3"),
        notes="OpenAI Whisper large-v3 (MIT). Best multilingual base; keeps French in Latin when guided.",
    ),
    "el-anka-algerian-lite": dict(
        kind="whisper", model=str(ELANKA_VARIANTS["lite"][2]), convert="lite",
        notes="Whisper-small + EL-ANKA-Lite Algerian Darija LoRA (merged). Trained on Algerian speech; "
              "tends to write French in Arabic letters (fixed partly by the glossary).",
    ),
    "el-anka-algerian-medium": dict(
        kind="whisper", model=str(ELANKA_VARIANTS["medium"][2]), convert="medium",
        notes="Whisper-medium + EL-ANKA LoRA: the larger, slightly more accurate Algerian variant.",
    ),
    "qwen3-asr-1.7b": dict(
        kind="qwen", model=_local("Qwen/Qwen3-ASR-1.7B", "Qwen/Qwen3-ASR-1.7B"),
        notes="Qwen3-ASR 1.7B (Apache-2.0). Audio-LLM, strong on Arabic + French; uses the glossary as context.",
    ),
    "whisper-large-v3-turbo": dict(
        kind="whisper", model=_local("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "large-v3-turbo"),
        notes="Whisper large-v3 turbo (MIT): 3.5x faster, a bit less accurate. The Whisper choice for CPU "
              "servers (60 s of audio in ~27 s on 6 CPU cores).",
    ),
}


# Cohere Transcribe 2.0 (Apache-2.0) + our LoRA (CAFE x3 + CAFE-large pseudo-labels, 2026-12-17):
# WER 39.5 % on the CAFE test against 48.5 % for ft-turbo-cafe-avg. It needs PyTorch, so it runs in a
# separate process (darija_stt/cohere_worker.py) with a Python that has PyTorch: see torch_python().
# The adapter is published at https://huggingface.co/himibraa/darija-stt-cohere
COHERE_ENGINE = "cohere-2.0-darija"
ENGINES[COHERE_ENGINE] = dict(
    kind="cohere", model=str(MODELS_DIR / "hf" / "CohereLabs--cohere-transcribe-2.0"),
    adapter=str(MODELS_DIR / "cohere" / "cohere2-pl" / "adapter"),
    notes="Cohere Transcribe 2.0 (Apache-2.0, 2B) fine-tuned on Algerian Darija + French (CAFE). The most "
          "accurate on the CAFE test (WER 39.5 %); best on a graphics card.",
)


def torch_python() -> str | None:
    """A Python with PyTorch for Cohere: DARIJA_STT_TORCH_PYTHON, else the .venv-torch environment."""
    from pathlib import Path

    root = MODELS_DIR.parent
    cands = [os.environ.get("DARIJA_STT_TORCH_PYTHON", ""), str(root / ".venv-torch" / "Scripts" / "python.exe"),
             str(root / ".venv-torch" / "bin" / "python")]
    return next((c for c in cands if c and Path(c).is_file()), None)


def _add_finetuned() -> None:
    """Models made by finetune.py (models/ft/<name>/ct2) appear as engine 'ft-<name>'."""
    import json

    for d in sorted((MODELS_DIR / "ft").glob("*/ct2")):
        try:
            meta = json.loads((d / "finetune_meta.json").read_text(encoding="utf-8"))
        except Exception:
            meta = {}
        ENGINES[f"ft-{d.parent.name}"] = dict(
            kind="whisper", model=str(d),
            notes=f"{meta.get('base', 'Whisper')} fine-tuned on {meta.get('train_hours', '?')} h of Algerian "
                  f"Darija + French ({meta.get('date', '')}). Writes French in Latin letters.")


_add_finetuned()


def _cuda_usable() -> bool:
    """A GPU is used only if CTranslate2 sees one AND the cuBLAS library it needs can be loaded
    (from PyTorch or the nvidia-* wheels): otherwise the model would load and then fail at the
    first transcription."""
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() == 0:
            return False
    except Exception:
        return False
    import ctypes
    import sys

    try:
        ctypes.WinDLL("cublas64_12.dll") if sys.platform == "win32" else ctypes.CDLL("libcublas.so.12")
        return True
    except OSError:
        return False


def device_setting() -> str:
    """auto | cpu | cuda: the --device flag / DARIJA_STT_DEVICE wins, else the page's Settings."""
    env = os.environ.get("DARIJA_STT_DEVICE", "").lower()
    if env in ("auto", "cpu", "cuda"):
        return env
    try:
        import json

        return json.loads((MODELS_DIR.parent / "config" / "settings.json").read_text(encoding="utf-8")).get("device", "auto")
    except Exception:
        return "auto"


def pick_device() -> tuple[str, str]:
    """(device, compute_type). A graphics card is used only if it is usable (driver + cuBLAS)."""
    want = device_setting()
    if want in ("auto", "cuda"):
        want = "cuda" if _cuda_usable() else "cpu"
    return (want, "int8_float16") if want == "cuda" else ("cpu", "int8")


PRODUCT_DEFAULT = "ft-turbo-cafe-avg"   # best on the CAFE test (WER 48.5 %), turbo size: runs on CPU
MISSING_MODEL = ("The speech model is missing. Request access at https://huggingface.co/himibraa/darija-stt-whisper-turbo, "
                 "sign in with: hf auth login, then run: python -m darija_stt.fast_download speech. "
                 "No restart needed: transcribe again.")


def product_engine() -> str:
    """The one model the app and the overnight jobs use. DARIJA_STT_ENGINE overrides it; otherwise
    ft-turbo-cafe-avg, else the newest fine-tuned model, else Whisper turbo."""
    avail = available_engines()
    want = os.environ.get("DARIJA_STT_ENGINE", "")
    if want in avail:
        return want
    if PRODUCT_DEFAULT in avail:
        return PRODUCT_DEFAULT
    ft = sorted((e for e in avail if e.startswith("ft-")),
                key=lambda e: (MODELS_DIR / "ft" / e[3:] / "ct2").stat().st_mtime, reverse=True)
    return (ft or [e for e in ("whisper-large-v3-turbo", "whisper-large-v3") if e in avail] or [PRODUCT_DEFAULT])[0]


# What a person chooses in the page: "whisper" (our fine-tuned Whisper turbo) or "cohere".
MODEL_CHOICES = ("whisper", "cohere")
MODEL_LABELS = {"whisper": "Whisper", "cohere": "Cohere"}


def engine_for(choice: str | None) -> str:
    return COHERE_ENGINE if choice == "cohere" else product_engine()


def choice_of(engine: str | None) -> str:
    return "cohere" if engine and ENGINES.get(engine, {}).get("kind") == "cohere" else "whisper"


def models_info() -> list[dict]:
    """The two choices for the page: which engine each one is, and whether it can run here."""
    avail = available_engines()
    out = []
    for c in MODEL_CHOICES:
        eng = engine_for(c)
        ok = eng in avail
        why = ""
        if not ok and c == "cohere":
            why = ("The PyTorch environment for Cohere is not installed (see INSTALL.md)." if not torch_python() else
                   "The Cohere model is not downloaded (see INSTALL.md).")
        out.append({"id": c, "label": MODEL_LABELS[c], "engine": eng, "available": ok, "why": why})
    return out


def available_engines() -> list[str]:
    """Engines whose weights are already on disk (so the UI never triggers a surprise multi-GB download)."""
    from pathlib import Path

    out = []
    for name, spec in ENGINES.items():
        if not Path(spec["model"]).is_dir():
            continue
        if spec["kind"] == "cohere":
            if any(Path(spec["model"]).glob("*.safetensors")) and Path(spec["adapter"]).is_dir() and torch_python():
                out.append(name)
            continue
        if spec["kind"] == "qwen":
            try:
                import qwen_asr  # noqa: F401
            except ImportError:
                continue
        elif not (Path(spec["model"]) / "model.bin").exists():
            continue
        out.append(name)
    return out


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Result:
    engine: str
    text: str
    segments: list[Segment]
    seconds: float
    audio_seconds: float
    language: str | None = None
    info: dict = field(default_factory=dict)

    @property
    def rtf(self) -> float:
        return self.seconds / max(self.audio_seconds, 1e-6)


class _Engine:
    name: str

    def transcribe(self, audio: np.ndarray, *, language: str | None, context: str) -> Result:
        raise NotImplementedError

    def unload(self) -> None:
        pass


class WhisperEngine(_Engine):
    def __init__(self, name: str, model: str, device: str | None = None, compute_type: str | None = None):
        from faster_whisper import WhisperModel

        if device is None:
            device, compute_type = pick_device()
        compute_type = compute_type or ("int8_float16" if device == "cuda" else "int8")
        # CPU threads: DARIJA_STT_CPU_THREADS. Default = half the logical CPUs (physical cores), max 6:
        # measured on an i7-13620H, 4-6 threads were faster than 16 (hyper-threads / E-cores slow it down).
        threads = int(os.environ.get("DARIJA_STT_CPU_THREADS", "0")) or max(2, min(6, (os.cpu_count() or 4) // 2))

        variant = ENGINES[name].get("convert")
        if variant and not (ELANKA_VARIANTS[variant][2] / "model.bin").exists():
            raise RuntimeError(
                f"{name} is not built yet. Run:\n  .venv\\Scripts\\python -m darija_stt.fast_download el-anka"
                f"{'-lite' if variant == 'lite' else ''}\n  .venv\\Scripts\\python -m darija_stt.convert_elanka {variant}"
            )
        self.name = name
        try:
            self.model = WhisperModel(model, device=device, compute_type=compute_type, cpu_threads=threads)
        except Exception as exc:  # CUDA libraries missing / GPU problem -> CPU fallback
            if device == "cpu":
                raise
            print(f"[{name}] GPU load failed ({exc}); falling back to CPU int8")
            device = "cpu"
            self.model = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
        self.device = device
        print(f"[{name}] running on {device}" + (f" ({threads} threads)" if device == "cpu" else ""))

    def detect_language(self, audio) -> str:
        """"fr" only if the first 45 s are clearly French, else "ar" (Darija + French)."""
        code, prob, _ = self.model.detect_language(audio=audio[: SAMPLE_RATE * 45], vad_filter=True,
                                                   language_detection_segments=2)
        return "fr" if code == "fr" and prob >= 0.6 else "ar"

    def count_tokens(self, text: str) -> int:
        return len(self.model.hf_tokenizer.encode(" " + text, add_special_tokens=False).ids)

    def transcribe(self, audio, *, language, context, beam_size: int = 5, multilingual: bool | None = None,
                   chunk_length: int | None = None, progress=None) -> Result:
        """language=None: detect the language again for every window (multilingual), which suits
        Darija/French switching better than one detection for the whole file."""
        t0 = time.perf_counter()
        if multilingual is None:
            multilingual = not language
        # faster-whisper re-injects `hotwords` into EVERY 30 s window (initial_prompt only reaches
        # the first one when condition_on_previous_text=False), so the whole glossary context goes there.
        segs, info = self.model.transcribe(
            audio,
            language=language or None,
            task="transcribe",
            beam_size=beam_size,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=300),
            condition_on_previous_text=False,  # avoids repetition loops / error propagation
            hotwords=context or None,
            temperature=[0.0, 0.2, 0.4, 0.6],
            compression_ratio_threshold=2.4,
            no_speech_threshold=0.6,
            repetition_penalty=1.1,      # discourages "word word word…" hallucination loops
            no_repeat_ngram_size=0,
            multilingual=multilingual,
            chunk_length=chunk_length,
        )
        segments, total = [], max(len(audio) / SAMPLE_RATE, 1e-6)
        for s in segs:                      # generator: one 30 s window at a time
            segments.append(Segment(s.start, s.end, collapse_repeats(s.text.strip())))
            if progress:
                progress(min(s.end / total, 1.0))
        return Result(
            engine=self.name,
            text="\n".join(s.text for s in segments),
            segments=segments,
            seconds=time.perf_counter() - t0,
            audio_seconds=len(audio) / SAMPLE_RATE,
            language=info.language,
            info={"language_probability": round(info.language_probability, 2),
                  "context_tokens": self.count_tokens(context) if context else 0},
        )

    def unload(self) -> None:
        del self.model


class QwenEngine(_Engine):
    # Qwen3-ASR language names (None = auto-detect)
    LANG = {"ar": "Arabic", "fr": "French", None: None}

    def __init__(self, name: str, model: str):
        import torch
        from qwen_asr import Qwen3ASRModel

        self.name = name
        self.model = Qwen3ASRModel.from_pretrained(
            model,
            dtype=torch.bfloat16,
            device_map="cuda:0" if torch.cuda.is_available() else "cpu",
            max_inference_batch_size=4,
            max_new_tokens=512,
        )

    def transcribe(self, audio, *, language, context, chunk_s: float = 25.0) -> Result:
        t0 = time.perf_counter()
        chunks = _split_on_silence(audio, chunk_s)
        kwargs = {"language": [self.LANG.get(language)] * len(chunks)}
        if context:
            kwargs["context"] = [context] * len(chunks)
        outs = self.model.transcribe(audio=[(c, SAMPLE_RATE) for _, c in chunks], **kwargs)
        segments = [
            Segment(off, off + len(c) / SAMPLE_RATE, o.text.strip())
            for (off, c), o in zip(chunks, outs) if o.text.strip()
        ]
        return Result(
            engine=self.name,
            text="\n".join(s.text for s in segments),
            segments=segments,
            seconds=time.perf_counter() - t0,
            audio_seconds=len(audio) / SAMPLE_RATE,
            language=outs[0].language if outs else None,
        )

    def unload(self) -> None:
        del self.model


class CohereEngine(_Engine):
    """Cohere Transcribe 2.0 + LoRA, run by darija_stt/cohere_worker.py in a Python that has PyTorch.
    The model stays loaded in that process until unload() (the single-slot cache below)."""

    def __init__(self, name: str, spec: dict):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        py = torch_python()
        if not py:
            raise RuntimeError("Cohere needs a Python environment with PyTorch. Set DARIJA_STT_TORCH_PYTHON "
                               "to its python executable (see requirements-cohere.txt).")
        self.name = name
        self.log = Path(tempfile.gettempdir()) / "darija-stt-cohere.log"
        env = {**os.environ, "USE_HUB_KERNELS": "0", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1",
               "TRANSFORMERS_VERBOSITY": "error"}
        worker = Path(__file__).with_name("cohere_worker.py")
        print(f"[{name}] starting {py}")
        self._logf = open(self.log, "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [py, "-I", str(worker), "--model", spec["model"], "--adapter", spec["adapter"], "--device", device_setting()],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._logf, text=True, encoding="utf-8",
            env=env, cwd=str(MODELS_DIR.parent),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
        msg = self._read()
        self.device = msg.get("device", "cpu")
        print(f"[{name}] running on {self.device} ({msg.get('dtype')}), loaded in {msg.get('load_s')} s")

    def alive(self) -> bool:
        return self.proc.poll() is None

    def _read(self) -> dict:
        while True:
            line = self.proc.stdout.readline()
            if not line:                                   # the process ended: say why
                self.proc.wait(timeout=10)
                tail = ""
                try:
                    tail = self.log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1]
                except Exception:
                    pass
                raise RuntimeError(f"Cohere stopped ({tail or 'exit code ' + str(self.proc.returncode)}). Log: {self.log}")
            if line.startswith("@@"):
                msg = json.loads(line[2:])
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg

    def detect_language(self, audio) -> None:
        return None                                      # Cohere detects it itself (automatic mode)

    def transcribe(self, audio, *, language, context="", progress=None) -> Result:
        import tempfile

        from .glossary import ARABIC_RE, LATIN_RE

        t0 = time.perf_counter()
        fd, tmp = tempfile.mkstemp(suffix=".npy")
        os.close(fd)
        try:
            np.save(tmp, np.asarray(audio, dtype=np.float32))
            # Darija: automatic mode, as the adapter was trained (it keeps French words in Latin letters)
            self.proc.stdin.write(json.dumps({"audio": tmp, "language": "fr" if language == "fr" else None}) + "\n")
            self.proc.stdin.flush()
            while True:
                msg = self._read()
                if "progress" in msg:
                    if progress:
                        progress(msg["progress"])
                    continue
                res = msg["result"]
                break
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        segments = [Segment(s, e, collapse_repeats(t)) for s, e, t in res["segments"]]
        text = "\n".join(s.text for s in segments)
        if language:
            lang = language
        else:                    # automatic: French only when there is almost no Arabic script (Darija
            # with many French terms still has Arabic words, and "fr" would make Whisper translate them)
            ar, la = len(ARABIC_RE.findall(text)), len(LATIN_RE.findall(text))
            lang = "fr" if la and ar < 0.05 * (ar + la) else "ar"
        return Result(engine=self.name, text=text, segments=segments, seconds=time.perf_counter() - t0,
                      audio_seconds=len(audio) / SAMPLE_RATE, language=lang, info={"fallbacks": res.get("fallbacks", 0)})

    def unload(self) -> None:
        try:
            self.proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=20)
        except Exception:
            self.proc.kill()
        finally:
            self._logf.close()


_REPEAT = re.compile(r"(?<!\S)((?:\S+\s+){0,3}?\S+)(?:\s+\1(?!\S)){2,}")


def collapse_repeats(text: str) -> str:
    """Safety net for Whisper loops: 'a b a b a b a b' -> 'a b' (3+ consecutive repeats of 1-4 words)."""
    prev = None
    while prev != text:
        prev, text = text, _REPEAT.sub(r"\1", text)
    return text


def _split_on_silence(audio: np.ndarray, max_s: float) -> list[tuple[float, np.ndarray]]:
    """Cut long audio into <= max_s chunks at the quietest point near each boundary."""
    max_n, out, pos = int(max_s * SAMPLE_RATE), [], 0
    win = int(0.05 * SAMPLE_RATE)
    while pos < len(audio):
        end = min(pos + max_n, len(audio))
        if end < len(audio):
            lo = pos + int(max_n * 0.6)
            region = audio[lo:end]
            n = len(region) // win
            if n > 0:
                energy = (region[: n * win].reshape(n, win) ** 2).mean(axis=1)
                end = lo + int(energy.argmin()) * win + win // 2
        out.append((pos / SAMPLE_RATE, audio[pos:end]))
        pos = end
    return out


# ---- single-slot model cache (6 GB GPU friendly) ----------------------------
_current: _Engine | None = None


def get_engine(name: str) -> _Engine:
    global _current
    if _current is not None and _current.name == name and getattr(_current, "alive", lambda: True)():
        return _current
    if name not in ENGINES or not os.path.isdir(ENGINES[name]["model"]):
        _add_finetuned()                     # the model may have been unzipped while the app was running
    if name not in ENGINES:
        raise RuntimeError(MISSING_MODEL if name == PRODUCT_DEFAULT else f"Model {name} is not installed.")
    if name == COHERE_ENGINE and name not in available_engines():
        raise RuntimeError(next(m["why"] for m in models_info() if m["id"] == "cohere"))
    release()
    spec = ENGINES[name]
    print(f"Loading {name} ...")
    kind = spec["kind"]
    _current = (WhisperEngine(name, spec["model"]) if kind == "whisper" else CohereEngine(name, spec)
                if kind == "cohere" else QwenEngine(name, spec["model"]))
    return _current


def release() -> None:
    global _current
    if _current is not None:
        _current.unload()
        _current = None
    gc.collect()
    try:
        import torch

        torch.cuda.empty_cache()
    except Exception:
        pass
