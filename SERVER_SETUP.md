# Running the transcription app on a server

This guide puts the Darija + French transcription app on a company server. The server needs only a CPU, no graphics card. Every command is listed in order. More details are in `DEPLOY_COMMANDS.txt`.

---

## 0. What you need

| | |
|---|---|
| **Server** | Ubuntu 22.04 / 24.04 (recommended) or Windows Server |
| **Size** | 8 vCPU, 16 GB RAM, 20 GB disk, plus space for recordings (about 1 MB per minute of microphone audio) |
| **Network** | Users must reach port **7860**. Internet is only needed for the install and for YouTube links. |
| **Speed** | A 1-hour meeting takes about 15–25 minutes to transcribe on 6 CPU threads, plus about 10 minutes for its French summary |

---

## 1. On your PC: build the folder and copy it to the server

In PowerShell:

```powershell
cd path\to\Whisper          # the project folder
powershell -ExecutionPolicy Bypass -File .\package_for_server.ps1
```

This creates `dist\darija-stt` (about 3.1 GB). It contains:

- the app (`app.py`, the `web\` page, `darija_stt\`)
- the speech model (`models\ft\turbo-cafe-avg`)
- the AI model for French summaries (`models\hf\unsloth--Qwen3-4B-Instruct-2507-GGUF`)
- the glossary and the automatic French spellings (`config\`)

Copy it to the server, using WinSCP or a shared drive, or with:

```powershell
scp -r dist\darija-stt  USER@SERVER_IP:/opt/
```

> Without French summaries the folder is 0.8 GB: `.\package_for_server.ps1 -Models ft-turbo-cafe-avg`
>
> With the optional Cohere speech model: `.\package_for_server.ps1 -Models ft-turbo-cafe-avg,llm,cohere` (about 7.5 GB). It also needs PyTorch on the server: see [Adding the Cohere model](INSTALL.md#adding-the-cohere-model-optional). Its speed on a processor has not been measured.

If the server has internet access, you can skip this step and install from GitHub and Hugging Face directly: see [INSTALL.md](INSTALL.md#linux-server-ubuntu).

---

## 2. Linux server (Ubuntu): install, one time

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip ffmpeg build-essential

cd /opt/darija-stt
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-server.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu

sudo chown -R $USER /opt/darija-stt     # the app writes the recordings to /opt/darija-stt/library
```

- This downloads about 450 MB of Python packages. PyTorch is not needed for the Whisper model.
- The `--extra-index-url` gives a ready-made build of the summary engine, so nothing has to compile.

### Quick test from the command line

```bash
python transcribe.py --file test.m4a      # any audio file
```

---

## 3. Start the web page

```bash
chmod +x run_server.sh
DARIJA_STT_AUTH=equipe:MotDePasse ./run_server.sh
sudo ufw allow 7860/tcp                   # only if the firewall is on
```

From another PC, open **http://SERVER_IP:7860**. The browser asks for the login set in `DARIJA_STT_AUTH`, here `equipe` / `MotDePasse`. Choose your own.

---

## 4. HTTPS: needed for the microphone

Browsers allow the microphone only on `https://` pages. Importing files and YouTube links work over plain `http://`.

**Option A: self-signed certificate (quick).** Each user clicks "Advanced → Continue" once.

```bash
cd /opt/darija-stt
openssl req -x509 -newkey rsa:2048 -nodes -days 825 -keyout key.pem -out cert.pem \
  -subj "/CN=darija-stt" -addext "subjectAltName=IP:SERVER_IP"

DARIJA_STT_AUTH=equipe:MotDePasse ./run_server.sh --ssl-cert cert.pem --ssl-key key.pem
```

The address becomes **https://SERVER_IP:7860**.

**Option B: the company reverse proxy (cleanest).** IT puts nginx, IIS or Traefik with the company certificate in front of `http://127.0.0.1:7860`, with WebSocket upgrade enabled. Then start the app with `--host 127.0.0.1`.

---

## 5. Start automatically with the server (systemd)

```bash
sudo tee /etc/systemd/system/darija-stt.service >/dev/null <<'EOF'
[Unit]
Description=Darija STT web app
After=network.target

[Service]
User=YOUR_LINUX_USER
WorkingDirectory=/opt/darija-stt
Environment=DARIJA_STT_AUTH=equipe:MotDePasse
ExecStart=/opt/darija-stt/run_server.sh --ssl-cert /opt/darija-stt/cert.pem --ssl-key /opt/darija-stt/key.pem
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now darija-stt
sudo systemctl status darija-stt
journalctl -u darija-stt -f        # live logs
```

Replace `YOUR_LINUX_USER` with the account that owns `/opt/darija-stt`. Tonight's queue then runs by itself every night, at the time set in the page's **Settings** (22:00 by default).

---

## 6. Windows Server instead of Linux

1. Install **Python 3.12** from python.org, ticking "Add python.exe to PATH".
2. Copy `dist\darija-stt` to `C:\darija-stt`.
3. In a command prompt:

```bat
cd C:\darija-stt
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-server.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
.venv\Scripts\pip install imageio-ffmpeg
.venv\Scripts\python -c "import imageio_ffmpeg,shutil;shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), r'.venv\Scripts\ffmpeg.exe')"

set DARIJA_STT_AUTH=equipe:MotDePasse
.venv\Scripts\python app.py --host 0.0.0.0 --port 7860 --no-browser

netsh advfirewall firewall add rule name="Darija STT" dir=in action=allow protocol=TCP localport=7860
```

- **HTTPS:** add `--ssl-cert cert.pem --ssl-key key.pem`, creating the files with openssl as in step 4.
- **Start with Windows:** in Task Scheduler, choose Create Task and set:
  - **Trigger:** "When the computer starts", and tick "Run whether user is logged on or not".
  - **Program:** `C:\darija-stt\.venv\Scripts\python.exe`
  - **Arguments:** `app.py --host 0.0.0.0 --port 7860 --no-browser`
  - **Start in:** `C:\darija-stt`

---

## 7. Settings

**In the page (Settings):**
- English or French interface, and light, dark or system theme
- processor or graphics card
- tonight's start time, French summary by default, default transcription language

**For the administrator (environment variables):**

| Variable | Use |
|---|---|
| `DARIJA_STT_AUTH=user:password` | Login for the page |
| `DARIJA_STT_LIBRARY=/data/recordings` | Keep the recordings on another disk (default: `library/`) |
| `DARIJA_STT_CPU_THREADS=6` | Threads for transcription (default: half the vCPUs, max 6) |
| `DARIJA_STT_LLM_THREADS=8` | Threads for summaries and AI reviews |
| `DARIJA_STT_DEVICE=cpu` | Force the processor (overrides the page setting) |
| `PORT=7860` | Port used by `run_server.sh` |

---

## 8. Data and backups

- Every recording is kept in `library/<id>/`: the audio, the transcript with every correction and who made it, the metadata and the summary. **Back up this folder.**
- `config/glossary.json` holds the team's glossary, edited in the page.
- To export data for fine-tuning, use **Export** in the page, filtered or for all recordings.

---

## 9. Updating the server later

Copy only the code and the page. The models, recordings and glossary stay as they are.

1. On your PC: `.\package_for_server.ps1 -Models ft-turbo-cafe-avg`
2. On the server, replace these: `app.py`, `batch_worker.py`, `transcribe.py`, `web/`, `darija_stt/`, `config/auto_lexicon.json`, `config/darija_words.json`, `requirements-server.txt`.
3. **Never overwrite** `library/` (the recordings) or `config/glossary.json` (the team's glossary).

On Linux, all at once:

```bash
rsync -av --exclude models --exclude library --exclude .venv --exclude config/glossary.json \
  dist/darija-stt/ USER@SERVER_IP:/opt/darija-stt/
sudo systemctl restart darija-stt
```

---

## 10. If something goes wrong

| Problem | Fix |
|---|---|
| The page does not open from another PC | Check the firewall (`sudo ufw allow 7860/tcp`) and that the app runs with `--host 0.0.0.0` (`run_server.sh` does this) |
| The microphone button says it needs a secure address | Turn on HTTPS (step 4) |
| YouTube links fail | `pip install -U yt-dlp` (YouTube changes often) |
| A transcription is "In line" for a long time | Another job is running, since there is one at a time. Check the logs: `journalctl -u darija-stt -f` |
| French summaries fail with "illegal instruction" | Use the ready-made build from the extra index (step 2), or build it on the server: `pip install --force-reinstall --no-binary llama-cpp-python llama-cpp-python==0.3.19` |
