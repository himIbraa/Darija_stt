# Darija STT: Algerian Darija + French speech-to-text

Speech-to-text for **Algerian Darija mixed with French**: meetings, calls, voice notes and site reports. Darija comes out in Arabic script and French in Latin script, the way people actually write it.

- **Two speech models:** fine-tuned Whisper, which runs on an ordinary CPU, and fine-tuned Cohere Transcribe 2.0, which is more accurate and works best with a graphics card. Choose one for each recording, or compare the two side by side.
- **Fully local:** no audio or text leaves your network. The only outside connection is YouTube, and only when you paste a YouTube link.
- **A complete web app:** recording, transcript correction, French meeting summaries, an overnight queue, a glossary, and export of corrected data for retraining.

![New recording page](docs/screenshot.png)

**Install:** see **[INSTALL.md](INSTALL.md)** (Windows and Linux).

**Speech models on Hugging Face** (access on request):
- Whisper: **[himibraa/darija-stt-whisper-turbo](https://huggingface.co/himibraa/darija-stt-whisper-turbo)**
- Cohere: **[himibraa/darija-stt-cohere](https://huggingface.co/himibraa/darija-stt-cohere)**

---

## Features

| | |
|---|---|
| **New recording** | Two areas side by side: **Record** (microphone, live waveform, pause / resume / finish / cancel) and **Import a file** (drop it anywhere on the page, or browse). You can also paste a YouTube link. Then choose **Transcribe now** or **Tonight**, optionally with a French summary and an AI review. |
| **Transcript** | Darija in Arabic script and French in Latin script, right-to-left, with French phrases kept intact. A waveform player sits at the bottom: click to jump, ±5 s, restart, speeds from 0.5× to 2×, and keyboard shortcuts. The line being played is highlighted. |
| **Choice of model** | Whisper or Cohere, for each recording. **Settings** holds the default, and **Transcribe again** redoes a recording with the other model. |
| **Compare models** | **Compare Whisper and Cohere** shows both transcripts side by side, lined up by time, with the words that differ highlighted. Click a time to listen, then keep the transcript you prefer. |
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

![Whisper and Cohere side by side](docs/compare.png)

---

## Accuracy and speed

Measured on 23 minutes of spontaneous Algerian Darija + French podcasts that the models never heard, against human transcripts (from the CAFE test material):

| | WER | CER | French words written in Latin script |
|---|---|---|---|
| **Cohere Transcribe 2.0, fine-tuned** | **39.5 %** | **18.6 %** | **66.8 %** |
| **Whisper turbo, fine-tuned** (default) | 48.5 % | 24.0 % | 52.5 % |
| Whisper turbo, fine-tuned, with the app's corrections | 48.4 % | 23.8 % | 53.7 % |
| Whisper large-v3, not fine-tuned | 63.6 % | 41.1 % | 17 % |

- **Reading the numbers:** WER counts wrong words and CER wrong letters; lower is better. Spontaneous, code-switched Darija is hard, and part of the WER is spelling, since Darija has no fixed spelling (`هذك` vs `هاذيك`).
- **Whisper on a CPU (6 threads, laptop):** 99 s of audio in about 27 s, so a 1-hour meeting takes about 15–25 minutes. A French summary of a 1-hour meeting takes about 10 minutes more.
- **On a graphics card (RTX 3050 laptop, 6 GB):** Whisper runs about 20× faster than real time, Cohere about 15×.
- **Cohere on a CPU:** not measured.

---

## How it works

1. **Speech models:**
   - **Whisper (`ft-turbo-cafe-avg`)**, the default: Whisper large-v3-turbo fine-tuned with LoRA on Algerian Darija + French (CAFE, CC-BY-4.0). It is the weight average of two training runs, served by faster-whisper / CTranslate2 in int8.
   - **Cohere (`cohere-2.0-darija`)**, optional: Cohere Transcribe 2.0 with a LoRA adapter trained on the same podcasts. It needs PyTorch, so it runs in a separate process with its own environment (`darija_stt/cohere_worker.py`), and the app itself stays light.
2. **Corrections**, in order:
   - filters for accidental English "translations", mixed-script words and repeated phrases
   - your glossary
   - an **automatic French lexicon** (`config/auto_lexicon.json`, built by `build_lexicon.py` from human transcripts), which turns French written in Arabic letters back into Latin script
3. **French summaries and AI review** (`darija_stt/llm.py`): Qwen3-4B-Instruct-2507 (Apache-2.0) run by llama.cpp on the CPU, chunk by chunk, so a 1-hour meeting fits a small model.
4. **Web app:** `app.py` (FastAPI) serves the page in `web/`, written in plain HTML, CSS and JavaScript with no external resources. Recordings are kept in `library/` (`darija_stt/library.py`), and one background worker runs the jobs.

An automatic AI clean-up of French words is also in the code but switched off: on the test set it gave no measurable gain. The AI review, where a person accepts or rejects each suggestion, replaces it.

---

## Quick start

Request access to the [Whisper model](https://huggingface.co/himibraa/darija-stt-whisper-turbo) first (a free Hugging Face account is enough). Full steps, with Linux servers and the Cohere model: **[INSTALL.md](INSTALL.md)**.

```powershell
git clone https://github.com/himIbraa/Darija_stt.git
cd Darija_stt
powershell -ExecutionPolicy Bypass -File setup.ps1        # Python packages + summary model (2.5 GB)
.venv\Scripts\hf auth login                                # once your access is accepted: paste a read token
.venv\Scripts\python -m darija_stt.fast_download speech   # the speech model (0.8 GB)
.\run_app.ps1                                              # http://127.0.0.1:7860
```

Command line, without the page: `.venv\Scripts\python transcribe.py --file meeting.m4a`

**Server (CPU, Linux or Windows):** **[SERVER_SETUP.md](SERVER_SETUP.md)** covers the login, HTTPS for the microphone, starting automatically, backups and updates. `DEPLOY_COMMANDS.txt` has every command in one place.

---

## Models

The models are not in Git, because GitHub refuses files over 100 MB. One command downloads each of them to the right folder.

| Model | Folder | Size | Where to get it |
|---|---|---|---|
| Whisper `ft-turbo-cafe-avg` (default) | `models/ft/turbo-cafe-avg/ct2/` | 0.8 GB | [himibraa/darija-stt-whisper-turbo](https://huggingface.co/himibraa/darija-stt-whisper-turbo), on request: `python -m darija_stt.fast_download speech` |
| Cohere `cohere-2.0-darija` (optional) | `models/cohere/cohere2-pl/adapter/` and `models/hf/CohereLabs--cohere-transcribe-2.0/` | 4.4 GB | [himibraa/darija-stt-cohere](https://huggingface.co/himibraa/darija-stt-cohere), on request, and its base model [CohereLabs/cohere-transcribe-2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0): `python -m darija_stt.fast_download cohere` |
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
| `requirements-server.txt`, `requirements-cohere.txt`, `requirements.txt` | Python packages: the app, the Cohere model, training |
| `docs/` | Screenshots |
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
| [Cohere Transcribe 2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) (Cohere Labs), the base of the second speech model | Apache-2.0 |
| [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (GGUF by Unsloth), summaries and AI review | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [llama.cpp](https://github.com/ggml-org/llama.cpp) via llama-cpp-python, [FastAPI](https://fastapi.tiangolo.com/) | MIT |

Both fine-tuned speech models are under CC-BY-4.0. When you share them, credit the CAFE authors, whose podcasts they were trained on.
