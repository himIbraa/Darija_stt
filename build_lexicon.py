"""Build the automatic French lexicon: French words the model writes in Arabic letters -> Latin.

    .venv\\Scripts\\python build_lexicon.py --exclude data\\cafe\\eval_subset_fr.json   (version to test)
    .venv\\Scripts\\python build_lexicon.py                                           (all data: production)

1. The models transcribe the CAFE clips that have a human transcript (cached in data/lexicon/).
2. Model output and human transcript are lined up word by word. Where the human wrote French in
   Latin letters and the model wrote Arabic letters (e.g. "des fois" <-> "ديفوت"), the pair is kept
   if the two SOUND alike (consonant skeletons compared, so misalignments are dropped).
3. A spelling is never turned into French if humans also write it as an Arabic word (it is Darija).
4. Result: config/auto_lexicon.json, same format as the company glossary, applied after it.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from darija_stt import MODELS_DIR  # noqa: F401
from darija_stt.glossary import ARABIC_RE, LATIN_RE
from darija_stt.phonetics import sounds_alike

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "lexicon"
OUT = ROOT / "config" / "auto_lexicon.json"
ENGINES = ["whisper-large-v3-turbo", "ft-turbo-cafe-exp", "ft-turbo-cafe-pl-exp", "ft-turbo-cafe-avg"]


# ------------------------------------------------------------------ data
def norm(t: str) -> str:
    t = t.lower().replace("’", "'")
    t = re.sub(r"[ً-ْٰـ]", "", t)
    t = re.sub("[أإآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    t = re.sub(r"[^\w\s']", " ", t)
    return " ".join(t.split())


def clips(exclude: str | None):
    from prepare_data import episode_of, load_cafe

    bad = set()
    if exclude:
        bad = {episode_of(n) for n in json.load(open(exclude, encoding="utf-8"))}
    for name, path, text, ep in load_cafe(str(ROOT / "data" / "cafe")):
        if ep not in bad:
            yield name, path, text


def hypotheses(engine: str, items) -> dict:
    """Plain model output (no prompt, no corrections) for every clip, cached per engine."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"hyps_{engine}.json"
    done = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    todo = [(n, p) for n, p, _ in items if n not in done]
    if todo:
        from darija_stt.audio import load_audio
        from darija_stt.engines import get_engine, release

        eng = get_engine(engine)
        for k, (n, p) in enumerate(todo, 1):
            res = eng.transcribe(load_audio(p), language="ar", context="")
            done[n] = " ".join(s.text for s in res.segments)
            if k % 20 == 0:
                print(f"  {engine}: {k}/{len(todo)}", flush=True)
                f.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
        f.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
        release()
    return done


# ------------------------------------------------------------------ mining
def _best_subspan(hs: list[str], fr: str) -> tuple[float, list[str]]:
    """Model spans often carry a neighbouring Darija word: keep the part that sounds like the French."""
    best = (0.0, hs)
    for i in range(len(hs)):
        for j in range(i + 1, len(hs) + 1):
            sc = sounds_alike(" ".join(hs[i:j]), fr)
            if sc > best[0] + 1e-9 or (abs(sc - best[0]) < 1e-9 and j - i > len(best[1])):
                best = (sc, hs[i:j])
    return best


def mine(pairs_src: list[tuple[str, str]], min_sound: float):
    """Pairs from human transcripts vs model output (lined up word by word)."""
    found: dict[str, Counter] = defaultdict(Counter)
    for ref, hyp in pairs_src:
        r, h = norm(ref).split(), norm(hyp).split()
        sm = difflib.SequenceMatcher(None, h, r, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op != "replace":
                continue
            hs, rs = h[i1:i2], r[j1:j2]
            while rs and not LATIN_RE.search(rs[0]):
                rs = rs[1:]
            while rs and not LATIN_RE.search(rs[-1]):
                rs = rs[:-1]
            if not rs or not hs or any(not LATIN_RE.search(w) for w in rs) or any(not ARABIC_RE.search(w) for w in hs):
                continue
            if len(hs) > 3 or len(rs) > 3:
                continue
            fr = " ".join(rs)
            sc, sub = _best_subspan(hs, fr)
            if sc >= min_sound and len(sub) <= len(rs) + 1:
                found[" ".join(sub)][fr] += 1
    return found


_CLITIC = re.compile(r"^(?:[وفبلك]?(?:ال|لل)|[وفبلك])(?=.{3,})")


def phonetic_pairs(pl_dir: Path, banned: set, darija: Counter, fr_vocab: Counter, min_count: int = 3) -> dict:
    """Spellings the model writes often (CAFE-large transcripts) that humans never write in Arabic and
    whose consonants match a French word the model or the humans wrote in Latin letters."""
    from darija_stt.phonetics import ar_skel, fr_skel

    cnt = Counter()
    for f in pl_dir.glob("*.json"):
        if re.sub(r"_\d+$", "", f.stem) in banned:
            continue
        for seg in json.loads(f.read_text(encoding="utf-8"))["segments"]:
            cnt.update(w for w in norm(seg["text"]).split() if ARABIC_RE.search(w) and not LATIN_RE.search(w))
    exact, near = defaultdict(list), defaultdict(list)
    for w, n in fr_vocab.items():
        for drop in (False, True):
            sk = fr_skel(w, drop)
            if len(sk) >= 4:
                exact[sk].append((n, w))
                for i in range(len(sk)):
                    near[sk[:i] + sk[i + 1:]].append((n, w))
    out = {}
    for tok, n in cnt.items():
        if n < min_count or darija[tok]:
            continue
        stem = _CLITIC.sub("", tok)
        if darija[stem]:
            continue
        sk = ar_skel(stem)
        if len(sk) < 4:
            continue
        cands = exact.get(sk, [])
        if not cands and len(sk) >= 5:                      # one consonant more or less
            cands = near.get(sk, []) + [c for i in range(len(sk)) for c in exact.get(sk[:i] + sk[i + 1:], [])]
        if not cands:
            continue
        cands = sorted(set(cands), reverse=True)
        if len(cands) > 1 and cands[1][0] * 2 > cands[0][0]:   # two French words equally likely: skip
            continue
        out[stem] = cands[0][1]
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", help="json list of test clips: their podcasts are not used")
    ap.add_argument("--engines", nargs="+", default=ENGINES)
    ap.add_argument("--min-sound", type=float, default=0.6)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--phonetic", default="",
                    help="experimental: model transcripts (pseudo_label.py cache) for sound matching. Off by "
                         "default: on the CAFE test it turned real Darija words into French (lower precision)")
    a = ap.parse_args()

    items = list(clips(a.exclude))
    print(f"{len(items)} clips with a human transcript" + (" (test podcasts left out)" if a.exclude else ""))
    refs = {n: t for n, _, t in items}
    src = []
    for e in a.engines:
        hyps = hypotheses(e, items)
        src += [(refs[n], hyps[n]) for n in refs if n in hyps]
    found = mine(src, a.min_sound)

    # Darija vocabulary = every Arabic-script word humans wrote (they wrote French in Latin letters)
    darija = Counter(w for t in refs.values() for w in norm(t).split() if ARABIC_RE.search(w))
    if not a.exclude:      # production build: also save the Darija word list used by the overnight AI check
        (ROOT / "config" / "darija_words.json").write_text(
            json.dumps(sorted(w for w in darija if not LATIN_RE.search(w)), ensure_ascii=False), encoding="utf-8")
    by_fr: dict[str, set] = defaultdict(set)
    dropped = 0
    for ar, frs in found.items():
        fr, n = frs.most_common(1)[0]
        if len(ar.split()) == 1 and darija[ar]:          # humans also write it in Arabic: ordinary Darija
            dropped += 1
            continue
        if n < 2 and sounds_alike(ar, fr) < 0.75:      # seen once: only if it clearly sounds the same
            continue
        by_fr[fr].add(ar)
    n_aligned = sum(len(v) for v in by_fr.values())

    if a.phonetic:
        banned = set()
        if a.exclude:      # podcasts that hold the test clips (found by pseudo_label.py build --exclude)
            st = ROOT / "data" / "train" / "cafe-large-pl" / "stats.json"
            banned = set(json.loads(st.read_text(encoding="utf-8")).get("banned_podcasts", []))
        fr_vocab = Counter(w for t in refs.values() for w in norm(t).split()
                           if LATIN_RE.search(w) and w.isalpha() and len(w) >= 3)
        for f in Path(a.phonetic).glob("*.json"):
            if re.sub(r"_\d+$", "", f.stem) in banned:
                continue
            for seg in json.loads(f.read_text(encoding="utf-8"))["segments"]:
                fr_vocab.update(w for w in norm(seg["text"]).split()
                                if LATIN_RE.search(w) and w.isalpha() and len(w) >= 3)
        taken = {v for vs in by_fr.values() for v in vs}
        for ar, fr in phonetic_pairs(Path(a.phonetic), banned, darija, fr_vocab).items():
            if ar not in taken:
                by_fr[fr].add(ar)
    print(f"{n_aligned} spellings from aligned transcripts, "
          f"{sum(len(v) for v in by_fr.values()) - n_aligned} from sound matching")

    company = json.loads((ROOT / "config" / "glossary.json").read_text(encoding="utf-8"))
    known = {c["latin"].lower() for c in company.get("corrections", [])}
    entries = [{"latin": fr, "arabic": sorted(v)} for fr, v in sorted(by_fr.items()) if fr.lower() not in known]
    Path(a.out).write_text(json.dumps({
        "note": "Built by build_lexicon.py from CAFE (human transcripts vs model output). "
                "Applied after config/glossary.json; company entries win.",
        "test_podcasts_excluded": bool(a.exclude), "corrections": entries}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"{len(entries)} French words/phrases, {sum(len(e['arabic']) for e in entries)} Arabic spellings "
          f"({dropped} spellings skipped: also ordinary Darija) -> {a.out}")
    for e in entries[:40]:
        print("  ", e["latin"], "<-", ", ".join(e["arabic"][:4]))


if __name__ == "__main__":
    main()
