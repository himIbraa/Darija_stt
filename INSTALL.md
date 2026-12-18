# Installing from GitHub

This repository holds the code. The models are on Hugging Face and are downloaded by one command:

| What | Size | Where it comes from |
|---|---|---|
| **Whisper speech model** (default, runs on a CPU) | 0.8 GB | [himibraa/darija-stt-whisper-turbo](https://huggingface.co/himibraa/darija-stt-whisper-turbo), access on request |
| **Cohere speech model** (optional, more accurate, best with a graphics card) | 4.4 GB | [himibraa/darija-stt-cohere](https://huggingface.co/himibraa/darija-stt-cohere), access on request, plus its base model from [Cohere](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) |
| French summary model (Qwen3-4B) | 2.5 GB | Hugging Face, no login needed |

- [Get access to the speech models](#get-access-to-the-speech-models)
- [Windows PC](#windows-pc)
- [Linux server (Ubuntu)](#linux-server-ubuntu)
- [Adding the Cohere model](#adding-the-cohere-model-optional)
- [Server without internet access](#server-without-internet-access)
- [Updating later](#updating-later)

---

## Get access to the speech models

Do this first, because requests are accepted by hand.

1. Create a free account on [huggingface.co](https://huggingface.co/join).
2. Open the page of the [Whisper model](https://huggingface.co/himibraa/darija-stt-whisper-turbo), and the page of the [Cohere model](https://huggingface.co/himibraa/darija-stt-cohere) if you want it too. Fill in the form and send the request.
3. Create a token of type **Read** at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens). You will paste it once, during the installation.

You can install the app while you wait.

---

## Windows PC

You need **Git** and **Python 3.12** (python.org, tick "Add python.exe to PATH").

**1. Get the code and install the packages**

```powershell
cd C:\
git clone https://github.com/himIbraa/Darija_stt.git darija-stt
cd darija-stt
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`setup.ps1` installs the Python packages and downloads the French summary model. On a slow connection this takes a while. If it's interrupted, run it again and it resumes.

**2. Download the speech model**

Once your request is accepted:

```powershell
.venv\Scripts\hf auth login                              # paste your token (nothing shows while you paste)
.venv\Scripts\python -m darija_stt.fast_download speech
```

The file `models\ft\turbo-cafe-avg\ct2\model.bin` must now exist.

**3. Start**

```powershell
.\run_app.ps1
```

The page opens at **http://127.0.0.1:7860**.

---

## Linux server (Ubuntu)

Ubuntu 22.04 or 24.04, with Python 3.10 to 3.12. No graphics card needed.

**1. System packages**

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip ffmpeg build-essential
```

**2. Get the code and install the packages**

```bash
sudo mkdir -p /opt/darija-stt && sudo chown $USER /opt/darija-stt
git clone https://github.com/himIbraa/Darija_stt.git /opt/darija-stt
cd /opt/darija-stt
python3 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-server.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
```

The `--extra-index-url` gives a ready-made build of the summary engine, so nothing has to compile.

**3. Download the models**

Once your request is accepted:

```bash
hf auth login                                 # paste your token
python -m darija_stt.fast_download speech llm
```

If a download is cut off, run the same command again and it resumes.

**4. Start**

```bash
chmod +x run_server.sh
DARIJA_STT_AUTH=equipe:MotDePasse ./run_server.sh
sudo ufw allow 7860/tcp        # only if the firewall is on
```

Open **http://SERVER_IP:7860** from another PC and sign in with the login set in `DARIJA_STT_AUTH`. Choose your own.

**5. HTTPS and automatic start**

- The microphone needs HTTPS when the page is opened from another PC. Importing files and YouTube links work without it.
- To set up HTTPS and start the app automatically with the server, follow steps 4 and 5 of [SERVER_SETUP.md](SERVER_SETUP.md).

---

## Adding the Cohere model (optional)

With both models installed, you can choose Whisper or Cohere for each recording and compare their transcripts side by side. Cohere makes fewer mistakes (see the [accuracy table](README.md#accuracy-and-speed)) but it is a bigger model:

- **Graphics card:** it runs on an NVIDIA card with 6 GB of memory.
- **Processor only:** it should run, with about 4.5 GB of free RAM, but its speed on a processor has not been measured. Try a short recording first.
- **Disk:** 4.4 GB for the model and about 5 GB for PyTorch, which goes into its own environment (`.venv-torch`).

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1 -Cohere
.venv\Scripts\python -m darija_stt.fast_download cohere
```

Linux:

```bash
cd /opt/darija-stt
python3 -m venv .venv-torch
.venv-torch/bin/pip install torch==2.11.0 --index-url https://download.pytorch.org/whl/cu128   # no graphics card: replace cu128 with cpu
.venv-torch/bin/pip install -r requirements-cohere.txt
source .venv/bin/activate
python -m darija_stt.fast_download cohere
```

Then start the app again. **Settings → Speech model** now offers Cohere, and each recording has a **Compare Whisper and Cohere** button. The first Cohere transcription after a start takes longer, up to a minute or two, because the model has to load.

---

## Server without internet access

Download the models on a PC that has internet, then build one folder with everything and copy it to the server:

```powershell
.\package_for_server.ps1                                          # Whisper + summaries
.\package_for_server.ps1 -Models ft-turbo-cafe-avg,llm,cohere     # with Cohere
```

[SERVER_SETUP.md](SERVER_SETUP.md) explains the next steps.

---

## Checking the installation

- **Settings**, at the bottom of the page, lists the installed speech models: `ft-turbo-cafe-avg` for Whisper and `cohere-2.0-darija` for Cohere.
- Record or import a short clip and transcribe it.
- If the speech model is missing, the transcription stops with a message that gives the download command. Run it and transcribe again; no restart is needed.
- **"No access to himibraa/..."** during a download means that the request is not accepted yet, or that this computer is not signed in (`hf auth login`).

---

## Updating later

Linux server:

```bash
cd /opt/darija-stt && git pull && sudo systemctl restart darija-stt
```

Windows PC: `git pull`, then start the app again.

- **Cloned before 18 December 2026?** The history of this repository was rewritten on that day, so `git pull` fails once. Run `git fetch` then `git reset --hard origin/main`. This replaces `config/glossary.json` too, so copy it somewhere safe first if you edited your glossary. Recordings, settings and models are not touched.
- **Never touched by `git pull`:** the recordings (`library/`), the settings and the models.
- **The one exception: the glossary.** `config/glossary.json` is in the repository. If the team edits it on the server and it also changes on GitHub, `git pull` refuses. If that happens, copy the server's glossary somewhere safe first.
- **A new version of a speech model:** run the `fast_download` command again. It downloads only the files that changed.
