"""Does an Arabic-script word sound like a French word? (e.g. ديفوت ~ "des fois", سيرفور ~ "serveur")

Both are reduced to a consonant skeleton with merged sound classes (b/p, f/v, s/z, ch/j, k/q/g...),
vowels dropped, French silent endings optionally dropped, then compared. Used to mine the automatic
lexicon and to check every change the overnight LLM clean-up proposes.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

_AR = {**dict.fromkeys("بپ", "B"), **dict.fromkeys("تطث", "T"), **dict.fromkeys("دضذظ", "D"),
       **dict.fromkeys("فڤﭪ", "F"), **dict.fromkeys("كقڨگ", "K"), **dict.fromkeys("سصز", "S"),
       **dict.fromkeys("شجچ", "J"), "ل": "L", "م": "M", "ن": "N", **dict.fromkeys("رغ", "R")}
_FR_RULES = [("eau", "o"), ("au", "o"), ("ou", "u"), ("oi", "wa"), ("ph", "F"), ("th", "T"), ("qu", "K"),
             ("gu", "K"), ("ch", "J"), ("sh", "J"), ("gn", "N"), ("ss", "S"), ("ll", "L"), ("tt", "T"),
             ("pp", "B"), ("mm", "M"), ("nn", "N"), ("rr", "R"), ("ff", "F"), ("cc", "K")]
_FR_MAP = {"b": "B", "p": "B", "t": "T", "d": "D", "f": "F", "v": "F", "k": "K", "c": "K", "q": "K",
           "g": "K", "s": "S", "z": "S", "x": "KS", "j": "J", "l": "L", "m": "M", "n": "N", "r": "R"}


def ar_skel(word: str) -> str:
    return "".join(_AR.get(c, "") for c in word)


def fr_skel(word: str, drop_silent: bool = False) -> str:
    w = unicodedata.normalize("NFD", word.lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn").replace("'", " ").replace("’", " ")
    out = []
    for tok in w.split():
        if drop_silent:
            tok = re.sub(r"(ent|es|e|s|t|d|x|z)$", "", tok) or tok
        tok = re.sub(r"c(?=[eiy])", "S", tok)
        tok = re.sub(r"g(?=[eiy])", "J", tok)
        for a, b in _FR_RULES:
            tok = tok.replace(a, b)
        out.append("".join(_FR_MAP.get(c, c if c.isupper() else "") for c in tok))
    return "".join(out)


def sounds_alike(arabic: str, french: str) -> float:
    """0..1 similarity of the consonant skeletons (best of with / without French silent endings)."""
    a = ar_skel(arabic.replace(" ", ""))
    best = 0.0
    for drop in (False, True):
        f = fr_skel(french, drop)
        if a and f:
            best = max(best, difflib.SequenceMatcher(None, a, f).ratio())
    return best
