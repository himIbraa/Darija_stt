# Installing from GitHub

These steps install the app from this repository and its release. The repository holds the code. The models are downloaded separately:

| What | Size | Where it comes from |
|---|---|---|
| Speech model `turbo-cafe-avg-ct2.zip` | 659 MB | This repository's **Releases** page, release **v1.0** |
| French summary model (Qwen3-4B) | 2.5 GB | Hugging Face, downloaded by a command below (no login needed) |

- [Windows PC](#windows-pc)
- [Linux server (Ubuntu)](#linux-server-ubuntu)
- [Private repository](#if-the-repository-is-private)
- [Updating later](#updating-later)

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

**2. Add the speech model**

On GitHub, open the repository → **Releases** → **v1.0** and download `turbo-cafe-avg-ct2.zip`. Then:

```powershell
Expand-Archive $env:USERPROFILE\Downloads\turbo-cafe-avg-ct2.zip -DestinationPath models\ft\turbo-cafe-avg\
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
sudo apt install -y git python3 python3-venv python3-pip ffmpeg build-essential unzip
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

**3. Speech model (from the release)**

```bash
wget https://github.com/himIbraa/Darija_stt/releases/download/v1.0/turbo-cafe-avg-ct2.zip
unzip turbo-cafe-avg-ct2.zip -d models/ft/turbo-cafe-avg/ && rm turbo-cafe-avg-ct2.zip
```

**4. French summary model**

```bash
python -m darija_stt.fast_download llm
```

**5. Start**

```bash
chmod +x run_server.sh
DARIJA_STT_AUTH=equipe:MotDePasse ./run_server.sh
sudo ufw allow 7860/tcp        # only if the firewall is on
```

Open **http://SERVER_IP:7860** from another PC and sign in with the login set in `DARIJA_STT_AUTH`. Choose your own.

**6. HTTPS and automatic start**

- The microphone needs HTTPS when the page is opened from another PC. Importing files and YouTube links work without it.
- To set up HTTPS and start the app automatically with the server, follow steps 4 and 5 of [SERVER_SETUP.md](SERVER_SETUP.md).

---

## If the repository is private

- **Cloning:** `git clone` asks for a username and password. The password must be a **personal access token**, not your GitHub password. Create one on GitHub: Settings → Developer settings → Personal access tokens → Fine-grained, give it access to this repository only, with **Contents: Read**.
- **Speech model on a server:** `wget` can't download a private release. Download the zip in your browser and copy it over, then run the `unzip` line from step 3:

  ```powershell
  scp turbo-cafe-avg-ct2.zip USER@SERVER_IP:/opt/darija-stt/
  ```

---

## Checking the installation

- **Settings** in the page shows the model `ft-turbo-cafe-avg`.
- Record or import a short clip and transcribe it.
- If the speech model is missing, the transcription stops with a message saying where to unzip it. Unzip it there and transcribe again; no restart is needed.

Optional: check that the zip was not damaged on the way. Its SHA256 is
`3fca861e31e0a59585aa17bd3ab27c19d73df56a97b6555aa3ff7b4ab1540cb0`.

- Windows: `Get-FileHash turbo-cafe-avg-ct2.zip`
- Linux: `sha256sum turbo-cafe-avg-ct2.zip`

---

## Updating later

Linux server:

```bash
cd /opt/darija-stt && git pull && sudo systemctl restart darija-stt
```

Windows PC: `git pull`, then start the app again.

- **Never touched by `git pull`:** the recordings (`library/`), the settings and the models.
- **The one exception: the glossary.** `config/glossary.json` is in the repository. If the team edits it on the server and it also changes on GitHub, `git pull` refuses. If that happens, copy the server's glossary somewhere safe first.
- **A new speech model** comes as a new release: download its zip and unzip it over the old one.
