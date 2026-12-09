# Darija STT: Algerian Darija + French speech-to-text

Speech-to-text for **Algerian Darija mixed with French**: meetings, calls, voice notes and site reports. Darija comes out in Arabic script and French in Latin script, the way people actually write it.

- **Runs on a CPU:** no graphics card needed. A graphics card is used automatically when there is one.
- **Fully local:** no audio or text leaves your network. The only outside connection is YouTube, and only when you paste a YouTube link.
- **A complete web app:** recording, transcript correction, French meeting summaries, an overnight queue, a glossary, and export of corrected data for retraining.

![New recording page](docs/screenshot.png)

**Install:** see **[INSTALL.md](INSTALL.md)** (Windows and Linux). The speech model is in the **[v1.0 release](https://github.com/himIbraa/Darija_stt/releases/tag/v1.0)**.

---

## Features

| | |
|---|---|
| **New recording** | Two areas side by side: **Record** (microphone, live waveform, pause / resume / finish / cancel) and **Import a file** (drop it anywhere on the page, or browse). You can also paste a YouTube link. Then choose **Transcribe now** or **Tonight**, optionally with a French summary and an AI review. |
| **Transcript** | Darija in Arabic script and French in Latin script, right-to-left, with French phrases kept intact. A waveform player sits at the bottom: click to jump, ±5 s, restart, speeds from 0.5× to 2×, and keyboard shortcuts. The line being played is highlighted. |
| **Corrections** | **Correct transcript** edits lines in place. Each line records whether a person changed it, an accepted AI fix changed it, or both. The model's original text is always kept. |
| **AI review** | A local LLM proposes fixes, and the page shows each change (removed words struck out, added words highlighted). Only the changes you accept are applied. |
| **French summary** | Summary, points discussed, decisions, actions and open questions, in French, now or overnight. |
| **Overnight queue** | Long meetings wait until a set time (22:00 by default) and are processed one at a time. |
| **Library** | Search plus a filter panel with counts: edited by a person, AI fixes, both, untouched, language, status, summary, AI review. Rename a recording from its "⋯" menu, by double-clicking it, by clicking the title, or with F2. |
| **Export** | Filtered or all recordings, either as a **fine-tuning set** (clips of 30 s or less plus `manifest.jsonl`, read directly by `finetune.py`) or as the **original files**. |
| **Glossary** | Your own terms with their Arabic-letter spellings, plus suggestions learned from corrections. Changes apply to the next transcription. |
| **Interface** | English or French, light, dark or system theme, phone-friendly layout. |

French audio works too: with **Detect French or Darija**, French recordings are recognised and transcribed as clean French.

---

## Accuracy and speed

Measured on 23 minutes of spontaneous Algerian Darija + French podcasts that the model never heard, against human transcripts (from the CAFE test material):

| | WER | CER | French words written in Latin script |
|---|---|---|---|
| **Darija STT** (fine-tuned model + corrections) | **48.4 %** | **23.8 %** | **53.7 %** |
| Whisper large-v3, not fine-tuned | 63.6 % | 41.1 % | 17 % |

- **Reading the numbers:** WER counts wrong words and CER wrong letters; lower is better. Spontaneous, code-switched Darija is hard, and part of the WER is spelling, since Darija has no fixed spelling (`هذك` vs `هاذيك`). The CAFE authors report 53.8 % WER for their own fine-tuned Whisper.
- **CPU speed (6 threads, laptop):** 99 s of audio in about 27 s, so a 1-hour meeting takes about 15–25 minutes. A French summary of a 1-hour meeting takes about 10 minutes more.
- **Graphics card (RTX 3050 laptop):** about 20× faster than real time.

---

## How it works

1. **Speech model `ft-turbo-cafe-avg`:** Whisper large-v3-turbo fine-tuned with LoRA on Algerian Darija + French (CAFE, CC-BY-4.0). It is the weight average of two training runs, served by faster-whisper / CTranslate2 in int8.
2. **Corrections**, in order:
   - filters for accidental English "translations", mixed-script words and repeated phrases
   - your glossary
   - an **automatic French lexicon** (`config/auto_lexicon.json`, built by `build_lexicon.py` from human transcripts), which turns French written in Arabic letters back into Latin script
3. **French summaries and AI review** (`darija_stt/llm.py`): Qwen3-4B-Instruct-2507 (Apache-2.0) run by llama.cpp on the CPU, chunk by chunk, so a 1-hour meeting fits a small model.
4. **Web app:** `app.py` (FastAPI) serves the page in `web/`, written in plain HTML, CSS and JavaScript with no external resources. Recordings are kept in `library/` (`darija_stt/library.py`), and one background worker runs the jobs.

An automatic AI clean-up of French words is also in the code but switched off: on the test set it gave no measurable gain. The AI review, where a person accepts or rejects each suggestion, replaces it.

---

## Quick start

Full steps, including Linux servers and private repositories: **[INSTALL.md](INSTALL.md)**.

```powershell
git clone https://github.com/himIbraa/Darija_stt.git
cd Darija_stt
powershell -ExecutionPolicy Bypass -File setup.ps1        # Python packages + summary model (2.5 GB)
# download the 7 parts turbo-cafe-avg-ct2.zip.001 ... .007 from the v1.0 release into Downloads, then:
cmd /c copy /b "%USERPROFILE%\Downloads\turbo-cafe-avg-ct2.zip.0*" "%USERPROFILE%\Downloads\turbo-cafe-avg-ct2.zip"
Expand-Archive $env:USERPROFILE\Downloads\turbo-cafe-avg-ct2.zip -DestinationPath models\ft\turbo-cafe-avg\
.\run_app.ps1                                              # http://127.0.0.1:7860
```

Command line, without the page: `.venv\Scripts\python transcribe.py --file meeting.m4a`

**Server (CPU, Linux or Windows):** **[SERVER_SETUP.md](SERVER_SETUP.md)** covers the login, HTTPS for the microphone, starting automatically, backups and updates. `DEPLOY_COMMANDS.txt` has every command in one place.

---

## Models

The models are not in Git, because GitHub refuses files over 100 MB.

| Model | Folder | Size | Where to get it |
|---|---|---|---|
| Speech model `ft-turbo-cafe-avg` | `models/ft/turbo-cafe-avg/ct2/` | 659 MB zip in 7 parts (781 MB unzipped) | [Release v1.0](https://github.com/himIbraa/Darija_stt/releases/tag/v1.0): `turbo-cafe-avg-ct2.zip.001` to `.007`, joined as shown in [INSTALL.md](INSTALL.md) |
| Summaries and AI review (Qwen3-4B-Instruct-2507, Q4_K_M) | `models/hf/unsloth--Qwen3-4B-Instruct-2507-GGUF/` | 2.5 GB | `python -m darija_stt.fast_download llm` (done by `setup.ps1`) |

Also kept out of the repository: `library/` (recordings), `data/` (datasets), `outputs/`, `dist/` and `config/settings.json`.

---

## Repository layout

| Path | What it is |
|---|---|
| `app.py` | Web server (FastAPI): the page and its API |
| `web/` | The page: `index.html`, `app.css`, `app.js`, `i18n.js` (French texts) |
| `darija_stt/` | Engine: speech model, corrections, glossary, recordings library, LLM, right-to-left rendering |
| `config/` | `glossary.json` (your terms), `auto_lexicon.json`, `darija_words.json` |
| `assets/brand/` | App icon |
| `transcribe.py`, `batch_worker.py` | Command line: one file, or the overnight queue without the page |
| `setup.ps1`, `run_app.ps1`, `run_server.sh`, `package_for_server.ps1` | Setup, start and packaging scripts |
| `docs/` | Screenshot |
| `Algerian Darija Enterprise ASR Models.md` | Background research on Darija speech models |

---

## Improving the model (graphics card needed)

1. Install the training tools: `setup.ps1 -Training` (PyTorch with CUDA plus `requirements.txt`).
2. Gather data: the CAFE dataset, plus your corrected recordings exported from the page (**Export → Fine-tuning set**).
3. Run the scripts below.

| Script | Purpose |
|---|---|
| `prepare_data.py` | Cut transcribed recordings into training pieces of 28 s or less |
| `finetune.py` | LoRA fine-tuning, then export to the CPU format |
| `pseudo_label.py` | Transcribe unlabelled audio and keep the confident parts (self-training) |
| `average_models.py` | Weight-average fine-tuned models |
| `build_lexicon.py` | Rebuild the automatic French lexicon |
| `evaluate.py` | WER, CER and French-in-Latin on a test set |

On a 6 GB laptop graphics card, a LoRA run on turbo takes about 35 minutes for 1.2 hours of audio.

---

## Credits and licences

| Component | Licence |
|---|---|
| [Whisper](https://github.com/openai/whisper) large-v3-turbo (OpenAI), the base speech model | MIT |
| [CAFE](https://arxiv.org/abs/2411.13424) dataset, Algerian Darija + French podcasts ([Zenodo](https://zenodo.org/records/16964503)), the fine-tuning data | CC-BY-4.0 |
| [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (GGUF by Unsloth), summaries and AI review | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [llama.cpp](https://github.com/ggml-org/llama.cpp) via llama-cpp-python, [FastAPI](https://fastapi.tiangolo.com/) | MIT |

The speech model in the release is derived from Whisper and from CAFE. When you share it, credit the CAFE authors (CC-BY-4.0).
