"""Right-to-left rendering of mixed Darija (Arabic script) + French (Latin script) lines as HTML.

* A line is right-to-left when at least 20 % of its letters are Arabic. Counting words instead would
  flip Darija lines to left-to-right because of French function words (la, le, de, un...).
* Each run of the other script is wrapped in <bdi>, so "la mise à jour" stays one left-to-right
  phrase inside the Darija sentence. Numbers right after a French phrase stay inside it.
* French words are wrapped in <mark class="fr"> (highlighted on the page).
"""
from __future__ import annotations

import html
import re

from .glossary import ARABIC_RE, LATIN_RE

_PUNCT = ".,;:!?،؛؟…\"'«»()[]{}-–—"
_NUM = re.compile(r"^(?=.*[\d٠-٩])[\d٠-٩.,:/%+\-]+$")
RTL_MIN_ARABIC = 0.2


def _kind(word: str) -> str:
    if ARABIC_RE.search(word):
        return "a"
    if LATIN_RE.search(word):
        return "l"
    return "n"


def base_dir(text: str) -> str:
    ar, la = len(ARABIC_RE.findall(text)), len(LATIN_RE.findall(text))
    return "rtl" if ar and ar >= RTL_MIN_ARABIC * (ar + la) else "ltr"


def _marked(words: list[str], mark_latin: bool) -> str:
    """Neighbouring French words share one <mark>: "la page web" is one highlight, not three."""
    out, group, cur = [], [], None
    for w in words + [None]:
        c = None if w is None else ("fr" if mark_latin and LATIN_RE.search(w) else "")
        if group and c != cur:
            txt = html.escape(" ".join(group))
            out.append(f'<mark class="{cur}">{txt}</mark>' if cur else txt)
            group = []
        if w is not None:
            group.append(w)
            cur = c
    return " ".join(out)


def render_line(line: str, ldir: str | None = None, mark_latin: bool = True) -> tuple[str, str]:
    """(direction, html) of one transcript line."""
    ldir = ldir or base_dir(line)
    words = line.split()
    kinds = [_kind(w) for w in words]
    minority = "l" if ldir == "rtl" else "a"
    mark = mark_latin and ldir == "rtl"           # an all-French line is not highlighted word by word
    out, i = [], 0
    while i < len(words):
        if kinds[i] != minority:
            k = i
            while k < len(words) and kinds[k] != minority:
                k += 1
            out.append(_marked(words[i:k], mark))
            i = k
            continue
        j, k = i, i + 1
        while k < len(words) and kinds[k] in (minority, "n"):
            if kinds[k] == minority:
                j = k
            k += 1
        if minority == "l":
            while j + 1 < len(words) and kinds[j + 1] == "n" and _NUM.match(words[j + 1].strip(_PUNCT)):
                j += 1
        run = words[i:j + 1]
        lead = run[0][: len(run[0]) - len(run[0].lstrip(_PUNCT))]
        run[0] = run[0][len(lead):]
        trail = run[-1][len(run[-1].rstrip(_PUNCT)):]
        if trail:
            run[-1] = run[-1][: -len(trail)]
        inner = _marked([w for w in run if w], mark and minority == "l")
        d = "ltr" if minority == "l" else "rtl"
        nw = ' class="nw"' if len(run) <= 6 else ""
        out.append(f'{html.escape(lead)}<bdi dir="{d}"{nw}>{inner}</bdi>{html.escape(trail)}')
        i = j + 1
    return ldir, " ".join(out)


def clock(t: float) -> str:
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
