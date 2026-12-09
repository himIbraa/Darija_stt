"""Small CPU LLM for the overnight jobs (never used for live transcription).

* clean-up: rewrites French words that came out in Arabic letters in Latin letters. The LLM only
  PROPOSES: a change is kept only if Arabic-script words become Latin words that sound the same
  (phonetics.sounds_alike). Anything else it changes (Darija words, translation, added or removed
  words) is ignored, so the Darija text cannot be rewritten.
* minutes: French meeting minutes from the transcript (summary, points, decisions, actions),
  written chunk by chunk then merged, so a one-hour meeting fits a small model.

Model: Qwen3-4B-Instruct-2507, Q4_K_M GGUF (Apache-2.0, 2.5 GB), run by llama.cpp on the CPU.
    .venv\\Scripts\\python -m darija_stt.fast_download llm
Settings: DARIJA_STT_LLM (path of another .gguf), DARIJA_STT_LLM_THREADS.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import time
from pathlib import Path

from . import CONFIG_DIR, MODELS_DIR
from .glossary import ARABIC_RE, LATIN_RE
from .phonetics import sounds_alike

DEFAULT_GGUF = MODELS_DIR / "hf" / "unsloth--Qwen3-4B-Instruct-2507-GGUF" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

CLEAN_SYSTEM = (
    "You correct automatic transcripts of Algerian Darija (Arabic script) mixed with French. "
    "The speech recognizer sometimes writes FRENCH words with Arabic letters, for example "
    "ديفوت = des fois, كونديداتور = candidature, لابليكاسيون = l'application, سيرفور = serveur, "
    "ميبون = mais bon. Your only job: write those French words in normal French spelling with Latin "
    "letters. Keep every Darija or Arabic word exactly as it is. Do not translate. Do not add, remove "
    "or reorder words. Do not add punctuation or comments. Answer with the corrected line only.")
CLEAN_SHOTS = [
    ("كاين ديه ميتاسيون هاذو الطفرات لي يصراو في لي جان تاع البنادم",
     "كاين des mutations هاذو الطفرات لي يصراو في les gènes تاع البنادم"),
    ("لازم نديرو لا ميز أ جور تاع السيرفور قبل لا رينيون تاع غدوة",
     "لازم نديرو la mise à jour تاع le serveur قبل la réunion تاع غدوة"),
]

REVIEW_DARIJA = (
    "You proofread an automatic transcript of Algerian Darija (written in Arabic letters) mixed with French "
    "(written in Latin letters). Fix only these mistakes: (1) French words or phrases that were written with "
    "Arabic letters: write them in correct French with Latin letters (ديفوت -> des fois, سيرفور -> serveur, "
    "لابليكاسيون -> l'application); (2) French words with a wrong spelling; (3) a word repeated by mistake. "
    "Keep every Darija word in Arabic letters exactly as it is. Never translate. Keep the word order. "
    "If nothing needs fixing, repeat the line unchanged. Answer with the corrected line only.")
REVIEW_FRENCH = (
    "Tu relis la transcription automatique d'une phrase en français parlé. Corrige seulement les erreurs de "
    "reconnaissance évidentes : orthographe, mots mal entendus quand le contexte rend la correction certaine, "
    "accords, mots répétés par erreur. Ne reformule pas, n'ajoute rien, garde le style oral. Si tout est "
    "correct, recopie la phrase telle quelle. Réponds uniquement par la phrase corrigée.")
REVIEW_SHOTS = [
    ("لازم نديرو لا ميز أ جور تاع السيرفور قبل لا رينيون تاع غدوة",
     "لازم نديرو la mise à jour تاع le serveur قبل la réunion تاع غدوة"),
    ("صافي نبعثلك le rapport تاع اليوم", "صافي نبعثلك le rapport تاع اليوم"),
]

MINUTES_CHUNK = (
    "Voici un extrait de la transcription automatique d'une réunion d'entreprise, en darija algérienne "
    "mélangée de français (la transcription peut contenir des erreurs). Fais des notes en français : "
    "sujets abordés, informations importantes, décisions, actions (qui, quoi, échéance si elles sont "
    "dites). N'invente rien : si ce n'est pas dit, ne l'écris pas. Réponds par une liste à puces courte.")
MINUTES_FINAL = (
    "Voici les notes, dans l'ordre, des parties d'une réunion. Rédige le compte rendu final en français, "
    "en Markdown, avec exactement ces sections : ## Résumé (3 à 5 phrases), ## Points abordés, "
    "## Décisions, ## Actions (responsable, action, échéance si connue), ## Questions ouvertes. "
    "N'invente rien ; écris « Aucune » dans une section vide.")


class LLM:
    def __init__(self, path: str | Path | None = None, n_ctx: int = 8192):
        from llama_cpp import Llama

        path = Path(path or os.environ.get("DARIJA_STT_LLM") or DEFAULT_GGUF)
        if not path.exists():
            raise FileNotFoundError(f"{path} missing: .venv\\Scripts\\python -m darija_stt.fast_download llm")
        threads = int(os.environ.get("DARIJA_STT_LLM_THREADS", "0")) or max(2, (os.cpu_count() or 4) // 2)
        self.model = Llama(model_path=str(path), n_ctx=n_ctx, n_threads=threads, verbose=False)
        self.name = path.stem

    def chat(self, system: str, user: str, shots=(), max_tokens: int = 512, temperature: float = 0.1) -> str:
        msgs = [{"role": "system", "content": system}]
        for q, a in shots:
            msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        msgs.append({"role": "user", "content": user})
        out = self.model.create_chat_completion(messages=msgs, max_tokens=max_tokens, temperature=temperature,
                                                top_p=0.9, repeat_penalty=1.05)
        return out["choices"][0]["message"]["content"].strip()

    # ---- clean-up -----------------------------------------------------------
    def clean_line(self, line: str) -> tuple[str, list[str]]:
        if not ARABIC_RE.search(line):
            return line, []
        n_tok = len(self.model.tokenize(line.encode("utf-8")))
        proposal = self.chat(CLEAN_SYSTEM, line, CLEAN_SHOTS, max_tokens=int(n_tok * 1.6) + 32)
        return apply_safe_changes(line, proposal.splitlines()[0] if proposal else "")

    # ---- review: suggestions a person accepts or rejects in the page -------------
    def review_line(self, line: str, lang: str = "ar") -> str:
        """The LLM's corrected version of one transcript line (shown as a suggestion, never applied alone)."""
        if not line.strip():
            return line
        n_tok = len(self.model.tokenize(line.encode("utf-8")))
        if lang == "fr":
            out = self.chat(REVIEW_FRENCH, line, max_tokens=int(n_tok * 1.5) + 32)
        else:
            out = self.chat(REVIEW_DARIJA, line, REVIEW_SHOTS, max_tokens=int(n_tok * 1.6) + 32)
        out = (out.splitlines() or [""])[0].strip().strip('"«»')
        return " ".join(out.split())

    # ---- minutes ------------------------------------------------------------
    def minutes(self, lines: list[str], chunk_words: int = 1200, progress=None) -> str:
        chunks, cur, n = [], [], 0
        for ln in lines:
            cur.append(ln)
            n += len(ln.split())
            if n >= chunk_words:
                chunks.append("\n".join(cur))
                cur, n = [], 0
        if cur:
            chunks.append("\n".join(cur))
        notes = []
        for i, c in enumerate(chunks, 1):
            if progress:
                progress(f"minutes: part {i}/{len(chunks)}")
            notes.append(f"Partie {i} :\n" + self.chat(MINUTES_CHUNK, c, max_tokens=500, temperature=0.2))
        if progress:
            progress("minutes: final document")
        return self.chat(MINUTES_FINAL, "\n\n".join(notes), max_tokens=1200, temperature=0.2)


_DARIJA: set[str] | None = None


def darija_words() -> set[str]:
    """Words humans write in Arabic letters (config/darija_words.json, from the CAFE transcripts):
    ordinary Darija, never turned into French."""
    global _DARIJA
    if _DARIJA is None:
        f = CONFIG_DIR / "darija_words.json"
        _DARIJA = set(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else set()
    return _DARIJA


def _norm_ar(w: str) -> str:
    w = re.sub(r"[ً-ْٰـ]", "", w)
    return re.sub("[أإآٱ]", "ا", w).replace("ى", "ي").replace("ة", "ه")


def apply_safe_changes(original: str, proposal: str, min_sound: float = 0.75) -> tuple[str, list[str]]:
    """Keep only the LLM's Arabic-letters -> Latin-letters changes that sound alike; ignore the rest.
    A kept change: 1-2 Arabic words that are not ordinary Darija -> at most 3 Latin words, with
    closely matching consonants. This blocks romanised Darija ("rah yastrebou") and translations
    ("كبيرة" -> "grande"), which the LLM sometimes proposes."""
    src, dst = original.split(), proposal.split()
    if not dst:
        return original, []
    strip = lambda w: w.strip(".,;:!?،؛؟…\"'«»()")
    darija = darija_words()
    sm = difflib.SequenceMatcher(None, [strip(w) for w in src], [strip(w) for w in dst], autojunk=False)
    out, kept = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        a, b = src[i1:i2], dst[j1:j2]
        ok = (op == "replace" and len(a) <= 2 and len(b) <= 3
              and all(ARABIC_RE.search(w) and not LATIN_RE.search(w) for w in a)
              and all(LATIN_RE.search(w) and not ARABIC_RE.search(w) for w in b)
              and not any(_norm_ar(strip(w)) in darija for w in a)
              and sounds_alike(" ".join(map(strip, a)), " ".join(map(strip, b))) >= min_sound)
        if ok:
            out += b
            kept.append(f"{' '.join(a)} → {' '.join(b)}")
        else:
            out += a                     # equal, deletions, insertions, Darija rewrites: keep the original
    return " ".join(out), kept


def timed(fn, *args, **kw):
    t0 = time.perf_counter()
    r = fn(*args, **kw)
    return r, time.perf_counter() - t0
