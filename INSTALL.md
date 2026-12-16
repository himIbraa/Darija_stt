# Installing from GitHub

These steps install the app from this repository and its release. The repository holds the code. The models are downloaded separately:

| What | Size | Where it comes from |
|---|---|---|
| Speech model `turbo-cafe-avg-ct2.zip`, in 7 parts (`.001` to `.007`) | 659 MB in total | This repository's **Releases** page, release **v1.0** |
| French summary model (Qwen3-4B) | 2.5 GB | Hugging Face, downloaded by a command below (no login needed) |

- [Windows PC](#windows-pc)
- [Linux server (Ubuntu)](#linux-server-ubuntu)
- [Private repository](#if-the-repository-is-private)
- [Updating later](#updating-later)

The speech model is split into 7 parts of about 95 MB, so a dropped connection only costs one part.
You join them back into `turbo-cafe-avg-ct2.zip` with one command, shown in each section below.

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

On GitHub, open the repository → **Releases** → **v1.0** and download the 7 files `turbo-cafe-avg-ct2.zip.001` to `turbo-cafe-avg-ct2.zip.007` into your Downloads folder. Each one must be there exactly once: delete any copy the browser renamed with "(1)". Then join and unzip them:

```powershell
cmd /c copy /b "%USERPROFILE%\Downloads\turbo-cafe-avg-ct2.zip.0*" "%USERPROFILE%\Downloads\turbo-cafe-avg-ct2.zip"
Expand-Archive $env:USERPROFILE\Downloads\turbo-cafe-avg-ct2.zip -DestinationPath models\ft\turbo-cafe-avg\
```

Run these in the project folder (`C:\darija-stt`). If you use the GitHub CLI, `gh release download v1.0 -R himIbraa/Darija_stt -D $env:USERPROFILE\Downloads` fetches all the files at once.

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
for i in 1 2 3 4 5 6 7; do
  wget -c https://github.com/himIbraa/Darija_stt/releases/download/v1.0/turbo-cafe-avg-ct2.zip.00$i
done
wget -q https://github.com/himIbraa/Darija_stt/releases/download/v1.0/SHA256SUMS.txt
cat turbo-cafe-avg-ct2.zip.00? > turbo-cafe-avg-ct2.zip
sha256sum -c SHA256SUMS.txt          # every line must say OK
mkdir -p models/ft/turbo-cafe-avg
unzip turbo-cafe-avg-ct2.zip -d models/ft/turbo-cafe-avg/
rm turbo-cafe-avg-ct2.zip turbo-cafe-avg-ct2.zip.00? SHA256SUMS.txt
```

`wget -c` resumes a part that was cut off: if the loop stops, run it again.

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
- **Speech model on a server:** `wget` can't download a private release. Download the 7 parts and `SHA256SUMS.txt` in your browser and copy them over, then run step 3 from the `cat` line:

  ```powershell
  scp turbo-cafe-avg-ct2.zip.00* SHA256SUMS.txt USER@SERVER_IP:/opt/darija-stt/
  ```

---

## Checking the installation

- **Settings** in the page shows the model `ft-turbo-cafe-avg`.
- Record or import a short clip and transcribe it.
- If the speech model is missing, the transcription stops with a message saying where to unzip it. Unzip it there and transcribe again; no restart is needed.

Optional on Windows: check that the joined zip was not damaged on the way. Its SHA256 is
`3fca861e31e0a59585aa17bd3ab27c19d73df56a97b6555aa3ff7b4ab1540cb0`, and every part is listed in
`SHA256SUMS.txt` in the release. Check it with `Get-FileHash $env:USERPROFILE\Downloads\turbo-cafe-avg-ct2.zip`.
On Linux, the `sha256sum -c` line in step 3 already checks every part and the joined zip.

---

## Updating later

Linux server:

```bash
cd /opt/darija-stt && git pull && sudo systemctl restart darija-stt
```

Windows PC: `git pull`, then start the app again.

- **Never touched by `git pull`:** the recordings (`library/`), the settings and the models.
- **The one exception: the glossary.** `config/glossary.json` is in the repository. If the team edits it on the server and it also changes on GitHub, `git pull` refuses. If that happens, copy the server's glossary somewhere safe first.
- **A new speech model** comes as a new release: download its parts, join them and unzip the result over the old one.
