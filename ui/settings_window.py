"""Settings dialog for configuring Gemini API, Ollama, Gmail, Music folder, and Voice."""

from __future__ import annotations

import threading
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from agent.llm_offline import OfflineLLM
from config import AgentConfig
from ui.clipboard import enable_entry_clipboard


class SettingsWindow(ctk.CTkToplevel):
    def __init__(
        self,
        master,
        config: AgentConfig,
        on_save: Callable[[AgentConfig], None],
    ) -> None:
        super().__init__(master)
        self.title("Agent Settings")
        self.geometry("520x640")
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        self._config = config
        self._on_save = on_save

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=(12, 6))

        ctk.CTkLabel(
            scroll,
            text="Online AI (Gemini)",
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(4, 2))
        self.gemini_key_entry = self._add_field(scroll, "Gemini API Key", config.gemini_api_key, show="*")
        self.gemini_model_entry = self._add_field(scroll, "Gemini Model", config.gemini_model)

        ctk.CTkLabel(
            scroll,
            text="Offline AI (Ollama — best for 8GB RAM CPU)",
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(14, 2))
        self.ollama_url_entry = self._add_field(scroll, "Ollama URL", config.ollama_url)
        ctk.CTkLabel(scroll, text="Ollama Model (pick your installed model)", anchor="w").pack(fill="x", pady=(4, 0))
        ollama_row = ctk.CTkFrame(scroll, fg_color="transparent")
        ollama_row.pack(fill="x", pady=(2, 4))
        self.ollama_model_entry = ctk.CTkComboBox(
            ollama_row,
            values=[config.ollama_model or "qwen2.5:1.5b"],
        )
        self.ollama_model_entry.set(config.ollama_model)
        self.ollama_model_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.detect_btn = ctk.CTkButton(ollama_row, text="Detect", width=72, command=self._detect_ollama_models)
        self.detect_btn.pack(side="right")
        self.ollama_status = ctk.CTkLabel(scroll, text="", font=ctk.CTkFont(size=11), text_color="#9ca3af", anchor="w")
        self.ollama_status.pack(fill="x", pady=(0, 2))

        ctk.CTkLabel(
            scroll,
            text="Gmail (App Password)",
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(14, 2))
        self.gmail_entry = self._add_field(scroll, "Gmail Address", config.gmail_address)
        self.gmail_pw_entry = self._add_field(
            scroll, "16-char Google App Password", config.gmail_app_password, show="*"
        )

        ctk.CTkLabel(
            scroll,
            text="Music & Voice",
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(14, 2))

        ctk.CTkLabel(scroll, text="Local Music Folder", anchor="w").pack(fill="x", pady=(4, 0))
        folder_row = ctk.CTkFrame(scroll, fg_color="transparent")
        folder_row.pack(fill="x", pady=(2, 6))
        self.music_dir_entry = ctk.CTkEntry(folder_row)
        self.music_dir_entry.insert(0, config.music_dir)
        self.music_dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        enable_entry_clipboard(self.music_dir_entry)
        ctk.CTkButton(folder_row, text="Browse", width=72, command=self._pick_music_dir).pack(side="right")

        ctk.CTkLabel(scroll, text="Movies Folder (optional — blank scans all drives)", anchor="w").pack(fill="x", pady=(4, 0))
        movies_row = ctk.CTkFrame(scroll, fg_color="transparent")
        movies_row.pack(fill="x", pady=(2, 6))
        self.movies_dir_entry = ctk.CTkEntry(movies_row)
        self.movies_dir_entry.insert(0, config.movies_dir)
        self.movies_dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        enable_entry_clipboard(self.movies_dir_entry)
        ctk.CTkButton(movies_row, text="Browse", width=72, command=self._pick_movies_dir).pack(side="right")

        ctk.CTkLabel(scroll, text="KMPlayer Path (optional — blank auto-detects)", anchor="w").pack(fill="x", pady=(4, 0))
        kmp_row = ctk.CTkFrame(scroll, fg_color="transparent")
        kmp_row.pack(fill="x", pady=(2, 6))
        self.kmplayer_entry = ctk.CTkEntry(kmp_row)
        self.kmplayer_entry.insert(0, config.kmplayer_path)
        self.kmplayer_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        enable_entry_clipboard(self.kmplayer_entry)
        ctk.CTkButton(kmp_row, text="Browse", width=72, command=self._pick_kmplayer).pack(side="right")

        self.vosk_entry = self._add_field(scroll, "Vosk Offline Model Path", config.vosk_model_path)

        ctk.CTkLabel(scroll, text="Online Voice Language (Mic STT)", anchor="w").pack(fill="x", pady=(4, 0))
        self.lang_menu = ctk.CTkOptionMenu(scroll, values=["en-US", "si-LK"])
        self.lang_menu.set(config.voice_lang if config.voice_lang in {"en-US", "si-LK"} else "en-US")
        self.lang_menu.pack(fill="x", pady=(2, 6))

        ctk.CTkLabel(scroll, text="Sinhala Voice Reply (Online edge-tts)", anchor="w").pack(fill="x", pady=(4, 0))
        self.sinhala_voice_menu = ctk.CTkOptionMenu(
            scroll, values=["si-LK-SameeraNeural", "si-LK-ThiliniNeural"]
        )
        self.sinhala_voice_menu.set(
            config.sinhala_voice
            if config.sinhala_voice in {"si-LK-SameeraNeural", "si-LK-ThiliniNeural"}
            else "si-LK-SameeraNeural"
        )
        self.sinhala_voice_menu.pack(fill="x", pady=(2, 6))

        self.piper_entry = self._add_field(
            scroll, "Optional Offline Sinhala Piper Model (.onnx)", config.piper_model_path
        )

        self.tts_var = ctk.BooleanVar(value=config.tts_enabled)
        ctk.CTkCheckBox(scroll, text="Enable Voice Replies (TTS)", variable=self.tts_var).pack(
            anchor="w", pady=(6, 4)
        )

        ctk.CTkLabel(
            scroll,
            text="Telegram Bot Remote (Phone control over any network)",
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(14, 2))
        self.tg_token_entry = self._add_field(
            scroll, "Telegram Bot Token (from @BotFather)", config.telegram_bot_token, show="*"
        )
        self.tg_user_id_entry = self._add_field(
            scroll, "Telegram Allowed User ID (blank first to get your ID)", config.telegram_allowed_user_id
        )
        self.tg_autostart_var = ctk.BooleanVar(value=config.telegram_autostart)
        ctk.CTkCheckBox(scroll, text="Auto-start Telegram Bot on launch", variable=self.tg_autostart_var).pack(
            anchor="w", pady=(6, 4)
        )

        self.save_status = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=11), text_color="#f59e0b")
        self.save_status.pack(fill="x", padx=16, pady=(0, 2))

        btn_bar = ctk.CTkFrame(self, fg_color="transparent")
        btn_bar.pack(fill="x", padx=16, pady=(4, 14))
        ctk.CTkButton(btn_bar, text="Cancel", fg_color="#444b58", width=100, command=self.destroy).pack(
            side="right", padx=(8, 0)
        )
        ctk.CTkButton(btn_bar, text="Save Settings", fg_color="#1f8a70", width=140, command=self._save).pack(
            side="right"
        )

    def _add_field(self, parent, label: str, value: str, show: str = "") -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=label, anchor="w").pack(fill="x", pady=(4, 0))
        entry = ctk.CTkEntry(parent, show=show)
        entry.insert(0, value or "")
        entry.pack(fill="x", pady=(2, 4))
        enable_entry_clipboard(entry)
        return entry

    def _detect_ollama_models(self) -> None:
        url = self.ollama_url_entry.get().strip().rstrip("/") or "http://localhost:11434"
        self.detect_btn.configure(state="disabled", text="...")
        self.ollama_status.configure(text="Checking local Ollama...", text_color="#9ca3af")

        def _worker() -> None:
            models = OfflineLLM(base_url=url).list_models(timeout=3.0)
            self.after(0, lambda: self._on_models_detected(models))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_models_detected(self, models: list[str]) -> None:
        self.detect_btn.configure(state="normal", text="Detect")
        if not models:
            self.ollama_status.configure(
                text="Ollama not reachable or no models installed. Make sure Ollama is running.",
                text_color="#f59e0b",
            )
            return
        self.ollama_model_entry.configure(values=models)
        if self.ollama_model_entry.get() not in models:
            self.ollama_model_entry.set(models[0])
        self.ollama_status.configure(
            text=f"Found {len(models)} installed model(s): {', '.join(models)}",
            text_color="#22c55e",
        )

    def _pick_music_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.music_dir_entry.get() or None)
        if chosen:
            self.music_dir_entry.delete(0, "end")
            self.music_dir_entry.insert(0, chosen)

    def _pick_movies_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.movies_dir_entry.get() or None)
        if chosen:
            self.movies_dir_entry.delete(0, "end")
            self.movies_dir_entry.insert(0, chosen)

    def _pick_kmplayer(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select KMPlayer executable",
            filetypes=[("Executables", "*.exe"), ("All files", "*.*")],
        )
        if chosen:
            self.kmplayer_entry.delete(0, "end")
            self.kmplayer_entry.insert(0, chosen)

    def _save(self) -> None:
        try:
            updated = AgentConfig(
                agent_mode=self._config.agent_mode,
                gemini_api_key=self.gemini_key_entry.get().strip(),
                gemini_model=self.gemini_model_entry.get().strip() or "gemini-3.5-flash-lite",
                ollama_url=self.ollama_url_entry.get().strip().rstrip("/") or "http://localhost:11434",
                ollama_model=self.ollama_model_entry.get().strip() or "qwen2.5:1.5b",
                gmail_address=self.gmail_entry.get().strip(),
                gmail_app_password=self.gmail_pw_entry.get().strip().replace(" ", ""),
                music_dir=self.music_dir_entry.get().strip(),
                movies_dir=self.movies_dir_entry.get().strip(),
                kmplayer_path=self.kmplayer_entry.get().strip(),
                vosk_model_path=self.vosk_entry.get().strip() or "models/vosk-model-small-en-us-0.15",
                voice_lang=self.lang_menu.get(),
                sinhala_voice=self.sinhala_voice_menu.get(),
                piper_model_path=self.piper_entry.get().strip() or "models/piper-sinhala/model.onnx",
                tts_enabled=bool(self.tts_var.get()),
                tts_rate=self._config.tts_rate,
                remote_port=self._config.remote_port,
                remote_pin=self._config.remote_pin,
                telegram_bot_token=self.tg_token_entry.get().strip(),
                telegram_allowed_user_id=self.tg_user_id_entry.get().strip(),
                telegram_autostart=bool(self.tg_autostart_var.get()),
            )
            updated.save()
            self._on_save(updated)
            self.destroy()
        except Exception as exc:
            self.save_status.configure(text=f"Save failed: {exc}", text_color="#ef4444")
