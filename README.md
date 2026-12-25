# Hybrid PC AI Agent (Windows • Offline + Online)

A lightweight desktop AI Agent built specifically for **Windows PCs with 8GB RAM (no dedicated GPU)**.
Toggle seamlessly between **Offline**, **Auto**, and **Online** modes with both **Chat** and **Voice**!

## Features
- **Offline / Auto / Online Toggle** — instant switch in the header or via voice/chat (`"go offline"`, `"go online"`, `"auto mode"`). In **Auto** mode, it automatically falls back to offline when internet drops.
- **Instant Local Router (0 RAM)** — opens apps, plays local music, adjusts volume, locks PC, checks CPU/RAM/battery, saves notes in 0 ms — supports English & Singlish commands!
- **Offline AI (Ollama)** — works with whatever Ollama model you already have installed! Click **⚙ Settings → Detect** to auto-pick your installed model (for 8GB RAM CPU-only, `qwen2.5:1.5b` or `llama3.2:1b` runs great).
- **Online AI (Gemini)** — uses `gemini-3.5-flash-lite` via the official `google-genai` SDK for smart chat, email composition, and tool routing.
- **Local Music Player** — offline MP3/WAV/OGG/FLAC playback (`play`, `pause`, `resume`, `next`, `previous`, `stop`, `list music`) via `pygame`.
- **Gmail Integration (Online)** — send emails and read unread inbox messages safely using a Google App Password.
- **Hybrid Voice** —
  - Offline TTS replies (`pyttsx3` / Windows SAPI5 — 0 extra RAM)
  - Online STT (Google Speech Recognition via `sounddevice`, supports `en-US` and Sinhala `si-LK`!)
  - Offline STT (Vosk small model ~40MB — fast on CPU, no PyAudio needed!)
- **Safety Confirmations** — asks for **Confirm / Cancel** before sending emails, shutting down/restarting, closing apps, or deleting notes.

---

## Quick Setup on Windows

1. **Install Python 3.10–3.12** (check *"Add Python to PATH"* during install).
2. Double-click **`setup_windows.bat`** — it creates `.venv`, installs dependencies, and creates `.env`.
3. **(Optional) Offline voice input (~40 MB):**
   ```bat
   .venv\Scripts\python.exe scripts\download_vosk.py
   ```
4. Double-click **`run.bat`** to launch the Desktop GUI (or run `run.bat --cli` for terminal mode).
5. Click **⚙ Settings**:
   - **Ollama Model:** Click **Detect** to automatically list the Ollama model(s) you already have installed (you can also check in CMD with `ollama list`).
   - **Gemini API Key:** Get a free key from [Google AI Studio](https://aistudio.google.com/apikey).
   - **Gmail App Password:** Google Account → Security → 2-Step Verification → App passwords (use the 16-character password, NOT your regular Gmail password).
   - **Music Folder:** Pick the folder containing your `.mp3` / `.wav` songs.

---

## Example Commands
| Category | Commands |
|---|---|
| Mode | `go offline`, `go online`, `auto mode`, `status`, `offline yanna`, `online enna` |
| Apps (Offline) | `open chrome`, `open notepad`, `open vscode`, `chrome open karanna`, `close notepad` |
| Music (Offline) | `play music`, `play <song name>`, `sinduwak danna`, `pause`, `resume`, `next`, `stop`, `list music` |
| System (Offline) | `volume up`, `volume down`, `mute`, `ram`, `battery`, `screenshot`, `lock pc`, `shutdown`, `restart` |
| Notes (Offline) | `note buy coffee`, `list notes` |
| Online Only | `search <query>`, `youtube <song>`, `check emails`, `send email to friend@gmail.com subject Hi body Hello!` |
| Voice (CLI) | Type `voice` to speak a 5-second command |

## Running Tests
```bat
python -m unittest discover -s tests -v
```
