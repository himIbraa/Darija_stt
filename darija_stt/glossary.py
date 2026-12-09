"""Company glossary: decoder context (prompt + hotwords) and Arabic->Latin French term correction."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import CONFIG_DIR

DEFAULT_GLOSSARY = CONFIG_DIR / "glossary.json"
# Automatic French lexicon (build_lexicon.py): everyday French the model writes in Arabic letters.
# Applied after the company glossary. DARIJA_STT_LEXICON overrides the path ("" = off).
DEFAULT_LEXICON = CONFIG_DIR / "auto_lexicon.json"
_EDGE_PUNCT = ".,;:!?،؛؟…\"'«»()"

ARABIC_RE = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
LATIN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]")

# Darija clitics that can be glued to a French loanword written in Arabic script:
#   و (and) ف (so) ب (with) ل (to) ك (like)  +  ال / لل (article)
_PREFIX = r"(?P<pre>[وفبلك]?)(?P<art>ال|لل|ل)?"
# ...optionally followed by the French article itself written in Arabic letters: "لا رينيون" = la réunion
_FART = r"(?:(?P<fart>لا|لو)[ \t]*)?"   # spaced or glued: "لا باج" / "لاباج"
_FART_LATIN = {"لا": "la", "لو": "le"}


@dataclass
class Glossary:
    bilingual_prompt: str = ""
    hotwords: list[str] = field(default_factory=list)
    corrections: list[dict] = field(default_factory=list)
    lexicon: dict = field(default_factory=dict, repr=False)     # one Arabic spelling -> Latin (fast lookup)
    _patterns: list[tuple[re.Pattern, str]] = field(default_factory=list, repr=False)

    @classmethod
    def load(cls, path: str | Path = DEFAULT_GLOSSARY, lexicon: str | Path | None = None) -> "Glossary":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        g = cls.from_dict(data)
        if lexicon is None:
            lexicon = os.environ.get("DARIJA_STT_LEXICON", str(DEFAULT_LEXICON))
        if lexicon and Path(lexicon).exists():
            g.add_lexicon(json.loads(Path(lexicon).read_text(encoding="utf-8")).get("corrections", []))
        return g

    def add_lexicon(self, entries: list[dict]) -> None:
        """Single-word spellings go to a dictionary (thousands stay fast), phrases become patterns.
        Company glossary entries win: spellings they already cover are skipped."""
        taken = {v for e in self.corrections for v in e.get("arabic", [])}
        phrases = []
        for e in entries:
            for v in e.get("arabic", []):
                if v in taken:
                    continue
                if " " in v:
                    phrases.append({"latin": e["latin"], "arabic": [v]})
                else:
                    self.lexicon.setdefault(v, e["latin"])
        self._compile(extra=phrases)

    @classmethod
    def from_dict(cls, data: dict) -> "Glossary":
        g = cls(
            bilingual_prompt=data.get("bilingual_prompt", "").strip(),
            hotwords=[h.strip() for h in data.get("hotwords", []) if h.strip()],
            corrections=data.get("corrections", []),
        )
        g._compile()
        return g

    def _compile(self, extra: list[dict] | None = None) -> None:
        self._patterns = []
        for entry in self.corrections + (extra or []):
            latin = entry["latin"]
            # Longest variants first so "باز دو دوني" wins over shorter overlaps.
            for variant in sorted(entry.get("arabic", []), key=len, reverse=True):
                body = r"[ \t]+".join(re.escape(part) for part in variant.split())
                pat = re.compile(rf"(?<![\w]){_PREFIX}{_FART}{body}(?![\w])")
                self._patterns.append((pat, latin))

    # ---- decoder context -------------------------------------------------
    def context_text(self, prompt: str | None = None, hotwords: list[str] | str | None = None) -> str:
        """One string fed to Whisper's previous-context slot (applied to every 30 s window)."""
        prompt = self.bilingual_prompt if prompt is None else prompt
        if hotwords is None:
            hotwords = self.hotwords
        if isinstance(hotwords, str):
            hotwords = [h.strip() for h in re.split(r"[,\n]", hotwords) if h.strip()]
        parts = [p for p in (prompt.strip(), " ".join(hotwords)) if p]
        return " ".join(parts)

    # ---- post-correction --------------------------------------------------
    def correct(self, text: str) -> tuple[str, list[str]]:
        """Replace Arabic-script transliterations of French terms by the Latin term."""
        fixes: list[str] = []

        for pat, latin in self._patterns:
            def _sub(m: re.Match, latin=latin) -> str:
                art = _FART_LATIN.get(m.group("fart") or "", "")
                term = (f"l'{latin}" if latin[:1].lower() in "aeiouéèêh" else f"{art} {latin}") if art else latin
                fixes.append(f"{m.group(0)} → {term}")
                pre = m.group("pre") or ""
                return f"{pre} {term}" if pre else term

            text = pat.sub(_sub, text)
        if self.lexicon:
            text = self._lexicon_words(text, fixes)
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text, fixes

    _CLITIC = re.compile(r"^(?P<pre>[وفبلك]?)(?P<art>ال|لل|ل)?(?P<w>.+)$")

    def _lexicon_words(self, text: str, fixes: list[str]) -> str:
        out = []
        for tok in text.split(" "):
            core = tok.strip(_EDGE_PUNCT)
            if not core or not ARABIC_RE.search(core):
                out.append(tok)
                continue
            latin, pre = self.lexicon.get(core), ""
            if latin is None:                       # "بالسيرفور" = ب + ال + سيرفور
                m = self._CLITIC.match(core)
                w = m.group("w") if m else ""
                if w != core and len(w) >= 3 and w in self.lexicon:
                    latin, pre = self.lexicon[w], m.group("pre") or ""
            if latin is None:
                out.append(tok)
                continue
            fixes.append(f"{core} → {latin}")
            out.append(tok.replace(core, f"{pre} {latin}" if pre else latin))
        return " ".join(out)


# ---- English "translation" hallucinations ---------------------------------
# On code-switched audio Whisper sometimes appends an English translation of the sentence
# ("... مع le client We have to make an update today on our server ..."). The company speaks
# Darija + French, so a run of 4+ Latin words that is clearly English (not French) is dropped.
_EN = set("""the we have to make our before with will and it i you they is are was were this that of for from
today hope an going would should could there their them what which who been has had do does don't can
not all about just very also when how my your his her its us me be into over after up out so if but then
than because these those here where why some any more most other such only own same too great""".split())
_FR = set("""le la les de des du un une et est c'est qui que pour avec pas dans sur on il elle nous vous je
ce cette au aux en à ne se sa son ses mais ou donc après avant très plus tout tous bien comme ça""".split())
_LATIN_RUN = re.compile(r"(?<!\S)[A-Za-zÀ-ÖØ-öø-ÿŒœ'’\-]+[.,!?;:]*(?:\s+[A-Za-zÀ-ÖØ-öø-ÿŒœ'’\-]+[.,!?;:]*){3,}")


def _is_en(w: str) -> bool:
    return w.lower().strip(".,!?;:'’") in _EN


def drop_english(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []

    def _sub(m: re.Match) -> str:
        toks = m.group(0).split()
        first = next((i for i, w in enumerate(toks) if _is_en(w)), None)
        if first is None:
            return m.group(0)
        keep, tail = toks[:first], toks[first:]          # "le client | We have to make ..." keeps "le client"
        words = [w.lower().strip(".,!?;:") for w in tail]
        en = sum(_is_en(w) for w in words)
        fr = sum(w in _FR or bool(re.search(r"[éèêàçùâîôû]", w)) or w[:2] in ("l'", "d'", "j'", "n'", "c'", "s'")
                 or w.startswith("qu'") for w in words)
        if len(tail) >= 4 and en >= 2 and en >= 0.3 * len(words) and en > 2 * fr:
            removed.append(f"removed English translation: «{' '.join(tail)}»")
            return " ".join(keep) + " "
        return m.group(0)

    text = _LATIN_RUN.sub(_sub, text)
    return re.sub(r"[ \t]{2,}", " ", text).strip(), removed


# ---- words that mix alphabets ----------------------------------------------
# Whisper occasionally glues scripts inside one word: "Lازم" (Latin L + Arabic), "للسرвер" (Cyrillic).
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                ["ا", "ب", "ف", "غ", "د", "ي", "يو", "ج", "ز", "ي", "ي", "ك", "ل", "م", "ن", "و", "ب", "ر", "س",
                 "ت", "و", "ف", "خ", "تس", "تش", "ش", "ش", "", "ي", "", "ي", "يو", "يا"]))
_LAT1 = dict(zip("abdfhijklmnorstuvwyz", "ابدفهيجكلمنورستوڤويز"))
_CYR_RE = re.compile(r"[\u0400-\u04FF]")
_MIXED = re.compile(r"\S*[\u0600-\u06FF]\S*")


def fix_mixed_scripts(text: str) -> tuple[str, list[str]]:
    fixes: list[str] = []

    def _word(m: re.Match) -> str:
        w = m.group(0)
        new = "".join(_CYR.get(c.lower(), c) for c in w) if _CYR_RE.search(w) else w
        latin = re.findall(r"[A-Za-zÀ-ÿ]+", new)
        if latin:
            if all(len(x) <= 2 for x in latin):           # stray letter(s): "Lازم" -> "لازم"
                new = "".join(_LAT1.get(c.lower(), "") if LATIN_RE.match(c) else c for c in new)
            else:                                          # Arabic clitic glued to a French word: "للserveur"
                new = re.sub(r"(?<=[\u0600-\u06FF])(?=[A-Za-zÀ-ÿ])|(?<=[A-Za-zÀ-ÿ])(?=[\u0600-\u06FF])", " ", new)
        if new != w:
            fixes.append(f"mixed script: {w} → {new}")
        return new

    return _MIXED.sub(_word, text), fixes


# ---- metrics --------------------------------------------------------------
def script_mix(text: str) -> dict:
    """How many words are in Arabic vs Latin script (Latin ≈ French/English kept as such)."""
    words = text.split()
    ar = sum(1 for w in words if ARABIC_RE.search(w))
    la = sum(1 for w in words if LATIN_RE.search(w) and not ARABIC_RE.search(w))
    total = max(len(words), 1)
    return {"words": len(words), "arabic": ar, "latin": la, "latin_pct": round(100 * la / total, 1)}


def glossary_hits(text: str, terms: list[str]) -> list[str]:
    """Glossary terms present in the text as whole words ('système' does not match 'écosystème')."""
    low = text.lower()
    return sorted({t for t in terms if re.search(rf"(?<!\w){re.escape(t.lower())}(?!\w)", low)})
