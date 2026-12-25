"""Hybrid Voice module:
- TTS (always offline): pyttsx3 using Windows built-in SAPI5 voices (0 extra RAM)
- STT (online): Google Speech Recognition via sounddevice (no PyAudio needed!)
- STT (offline): Vosk small model (~40MB, fast on CPU)
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

try:
    import sounddevice as sd
except ImportError:  # pragma: no cover
    sd = None

try:
    import speech_recognition as sr
except ImportError:  # pragma: no cover
    sr = None

try:
    import pyttsx3
except ImportError:  # pragma: no cover
    pyttsx3 = None

try:
    from vosk import KaldiRecognizer, Model as VoskModel
except ImportError:  # pragma: no cover
    KaldiRecognizer = None
    VoskModel = None


SAMPLE_RATE = 16000


class VoiceEngine:
    def __init__(
        self,
        vosk_model_path: Path,
        voice_lang: str = "en-US",
        tts_enabled: bool = True,
        tts_rate: int = 175,
    ) -> None:
        self.vosk_model_path = vosk_model_path
        self.voice_lang = voice_lang or "en-US"
        self.tts_enabled = tts_enabled
        self.tts_rate = tts_rate
        self._vosk_model = None
        self._tts_lock = threading.Lock()

    def update(
        self,
        vosk_model_path: Path,
        voice_lang: str,
        tts_enabled: bool,
        tts_rate: int,
    ) -> None:
        if vosk_model_path != self.vosk_model_path:
            self._vosk_model = None
        self.vosk_model_path = vosk_model_path
        self.voice_lang = voice_lang or "en-US"
        self.tts_enabled = tts_enabled
        self.tts_rate = tts_rate

    def speak_async(self, text: str) -> None:
        if not self.tts_enabled or not text.strip():
            return
        thread = threading.Thread(target=self.speak, args=(text,), daemon=True)
        thread.start()

    def speak(self, text: str) -> None:
        if not self.tts_enabled or pyttsx3 is None:
            return
        spoken = text.replace("•", "").replace("\n", ". ").strip()
        if len(spoken) > 320:
            spoken = spoken[:320] + "..."
        with self._tts_lock:
            try:
                engine = pyttsx3.init()
                engine.setProperty("rate", self.tts_rate)
                engine.say(spoken)
                engine.runAndWait()
                engine.stop()
            except Exception:
                pass

    def _record_pcm16(self, duration_sec: float = 5.0) -> bytes:
        if sd is None or np is None:
            raise RuntimeError(
                "Voice input packages missing. Install: pip install sounddevice numpy"
            )
        frames = int(SAMPLE_RATE * duration_sec)
        audio = sd.rec(frames, samplerate=SAMPLE_RATE, channels=1, dtype="int16")
        sd.wait()
        return audio.tobytes()

    def listen(self, online: bool, duration_sec: float = 5.0) -> str:
        """Record a short voice clip and transcribe online (Google) or offline (Vosk)."""
        pcm_bytes = self._record_pcm16(duration_sec=duration_sec)
        if online:
            return self._transcribe_online(pcm_bytes)
        return self._transcribe_offline(pcm_bytes)

    def _transcribe_online(self, pcm_bytes: bytes) -> str:
        if sr is None:
            raise RuntimeError("SpeechRecognition not installed. Run: pip install SpeechRecognition")
        recognizer = sr.Recognizer()
        audio_data = sr.AudioData(pcm_bytes, SAMPLE_RATE, 2)
        try:
            text = recognizer.recognize_google(audio_data, language=self.voice_lang)
            return text.strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            if self.has_vosk_model():
                return self._transcribe_offline(pcm_bytes)
            raise RuntimeError(f"Online speech recognition unavailable: {exc}") from exc

    def has_vosk_model(self) -> bool:
        return VoskModel is not None and self.vosk_model_path.exists() and self.vosk_model_path.is_dir()

    def _load_vosk_model(self):
        if VoskModel is None or KaldiRecognizer is None:
            raise RuntimeError("vosk package is not installed. Run: pip install vosk")
        if not self.vosk_model_path.exists():
            raise RuntimeError(
                f"Offline voice model not found at '{self.vosk_model_path}'. "
                "Run: python scripts/download_vosk.py"
            )
        if self._vosk_model is None:
            self._vosk_model = VoskModel(str(self.vosk_model_path))
        return self._vosk_model

    def _transcribe_offline(self, pcm_bytes: bytes) -> str:
        model = self._load_vosk_model()
        rec = KaldiRecognizer(model, SAMPLE_RATE)
        rec.AcceptWaveform(pcm_bytes)
        result = json.loads(rec.FinalResult())
        return str(result.get("text", "")).strip()

    def voice_status(self) -> str:
        mic = "OK" if (sd is not None and np is not None) else "missing sounddevice/numpy"
        tts = "OK" if pyttsx3 is not None else "missing pyttsx3"
        vosk_ok = "OK" if self.has_vosk_model() else "model not downloaded"
        return f"Mic: {mic} | Offline TTS: {tts} | Offline STT (Vosk): {vosk_ok}"
