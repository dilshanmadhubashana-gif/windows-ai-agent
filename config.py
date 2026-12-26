"""Configuration management and connectivity helpers for Hybrid Windows AI Agent."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

try:
    from dotenv import dotenv_values, load_dotenv
except ImportError:  # pragma: no cover - fallback when dotenv isn't installed
    def load_dotenv(*_args, **_kwargs) -> bool:
        return False

    def dotenv_values(_path) -> Dict[str, str]:
        return {}


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
ENV_FILE = BASE_DIR / ".env"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)


def _default_music_dir() -> str:
    return str(Path.home() / "Music")


@dataclass
class AgentConfig:
    agent_mode: str = "auto"  # "online" | "offline" | "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:1.5b"
    gmail_address: str = ""
    gmail_app_password: str = ""
    music_dir: str = field(default_factory=_default_music_dir)
    movies_dir: str = ""
    kmplayer_path: str = ""
    vosk_model_path: str = "models/vosk-model-small-en-us-0.15"
    voice_lang: str = "en-US"
    sinhala_voice: str = "si-LK-SameeraNeural"
    piper_model_path: str = "models/piper-sinhala/model.onnx"
    tts_enabled: bool = True
    tts_rate: int = 175
    remote_port: int = 8765
    remote_pin: str = ""
    telegram_bot_token: str = ""
    telegram_allowed_user_id: str = ""
    telegram_autostart: bool = False
    user_name: str = "machan"

    @classmethod
    def load(cls, env_path: Path | None = None) -> "AgentConfig":
        target = env_path or ENV_FILE
        if target.exists():
            load_dotenv(target, override=True)

        def _get(key: str, default: str = "") -> str:
            val = os.getenv(key)
            return val.strip() if val is not None and val.strip() != "" else default

        mode = _get("AGENT_MODE", "auto").lower()
        if mode not in {"online", "offline", "auto"}:
            mode = "auto"

        tts_raw = _get("TTS_ENABLED", "true").lower()
        tts_enabled = tts_raw in {"1", "true", "yes", "on"}

        tg_auto_raw = _get("TELEGRAM_AUTOSTART", "false").lower()
        telegram_autostart = tg_auto_raw in {"1", "true", "yes", "on"}

        try:
            tts_rate = int(_get("TTS_RATE", "175"))
        except ValueError:
            tts_rate = 175

        try:
            remote_port = int(_get("REMOTE_PORT", "8765"))
        except ValueError:
            remote_port = 8765

        music_dir = _get("MUSIC_DIR", _default_music_dir())
        return cls(
            agent_mode=mode,
            gemini_api_key=_get("GEMINI_API_KEY", ""),
            gemini_model=_get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            ollama_url=_get("OLLAMA_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=_get("OLLAMA_MODEL", "qwen2.5:1.5b"),
            gmail_address=_get("GMAIL_ADDRESS", ""),
            gmail_app_password=_get("GMAIL_APP_PASSWORD", ""),
            music_dir=music_dir,
            movies_dir=_get("MOVIES_DIR", ""),
            kmplayer_path=_get("KMPLAYER_PATH", ""),
            vosk_model_path=_get("VOSK_MODEL_PATH", "models/vosk-model-small-en-us-0.15"),
            voice_lang=_get("VOICE_LANG", "en-US"),
            sinhala_voice=_get("SINHALA_VOICE", "si-LK-SameeraNeural"),
            piper_model_path=_get("PIPER_MODEL_PATH", "models/piper-sinhala/model.onnx"),
            tts_enabled=tts_enabled,
            tts_rate=tts_rate,
            remote_port=remote_port,
            remote_pin=_get("REMOTE_PIN", ""),
            telegram_bot_token=_get("TELEGRAM_BOT_TOKEN", ""),
            telegram_allowed_user_id=_get("TELEGRAM_ALLOWED_USER_ID", ""),
            telegram_autostart=telegram_autostart,
        )

    def save(self, env_path: Path | None = None) -> None:
        """Persist settings back to .env while preserving unknown keys."""
        target = env_path or ENV_FILE
        existing = dict(dotenv_values(target)) if target.exists() else {}
        updates = {
            "AGENT_MODE": self.agent_mode,
            "GEMINI_API_KEY": self.gemini_api_key,
            "GEMINI_MODEL": self.gemini_model,
            "OLLAMA_URL": self.ollama_url,
            "OLLAMA_MODEL": self.ollama_model,
            "GMAIL_ADDRESS": self.gmail_address,
            "GMAIL_APP_PASSWORD": self.gmail_app_password,
            "MUSIC_DIR": self.music_dir,
            "MOVIES_DIR": self.movies_dir,
            "KMPLAYER_PATH": self.kmplayer_path,
            "VOSK_MODEL_PATH": self.vosk_model_path,
            "VOICE_LANG": self.voice_lang,
            "SINHALA_VOICE": self.sinhala_voice,
            "PIPER_MODEL_PATH": self.piper_model_path,
            "TTS_ENABLED": "true" if self.tts_enabled else "false",
            "TTS_RATE": str(self.tts_rate),
            "REMOTE_PORT": str(self.remote_port),
            "REMOTE_PIN": self.remote_pin,
            "TELEGRAM_BOT_TOKEN": self.telegram_bot_token,
            "TELEGRAM_ALLOWED_USER_ID": self.telegram_allowed_user_id,
            "TELEGRAM_AUTOSTART": "true" if self.telegram_autostart else "false",
        }
        existing.update(updates)
        lines = [
            "# Hybrid Windows AI Agent Configuration",
            *[f"{k}={'' if v is None else v}" for k, v in existing.items()],
            "",
        ]
        target.write_text("\n".join(lines), encoding="utf-8")

    def resolved_vosk_path(self) -> Path:
        p = Path(self.vosk_model_path)
        return p if p.is_absolute() else BASE_DIR / p

    def resolved_piper_path(self) -> Path:
        p = Path(self.piper_model_path)
        return p if p.is_absolute() else BASE_DIR / p


def has_internet(timeout: float = 1.5) -> bool:
    """Fast connectivity probe without heavy HTTP overhead."""
    targets = (("8.8.8.8", 53), ("1.1.1.1", 53))
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False
