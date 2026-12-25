"""Hybrid Voice module:
- TTS (English, offline): pyttsx3 using Windows built-in SAPI5 voices (0 extra RAM)
- TTS (Sinhala, online): edge-tts neural voices (default: si-LK-SameeraNeural / Male, switchable to si-LK-ThiliniNeural)
- TTS (Sinhala, optional offline): Piper ONNX model (intellisr/sinhala-tts-piper-v1) if installed locally
- STT (online): Google Speech Recognition via sounddevice (no PyAudio needed!)
- STT (offline): Vosk small English model (~40MB, fast on CPU)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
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
    import edge_tts
except ImportError:  # pragma: no cover
    edge_tts = None

try:
    import pygame
except ImportError:  # pragma: no cover
    pygame = None

try:
    from vosk import KaldiRecognizer, Model as VoskModel
except ImportError:  # pragma: no cover
    KaldiRecognizer = None
    VoskModel = None


SAMPLE_RATE = 16000
DEFAULT_SINHALA_VOICE = "si-LK-SameeraNeural"


def has_sinhala_text(text: str) -> bool:
    """Return True if the string contains Sinhala Unicode characters."""
    return any("\u0d80" <= ch <= "\u0dff" for ch in (text or ""))


class VoiceEngine:
    def __init__(
        self,
        vosk_model_path: Path,
        voice_lang: str = "en-US",
        tts_enabled: bool = True,
        tts_rate: int = 175,
        sinhala_voice: str = DEFAULT_SINHALA_VOICE,
        piper_model_path: Path | None = None,
    ) -> None:
        self.vosk_model_path = vosk_model_path
        self.voice_lang = voice_lang or "en-US"
        self.tts_enabled = tts_enabled
        self.tts_rate = tts_rate
        self.sinhala_voice = sinhala_voice or DEFAULT_SINHALA_VOICE
        self.piper_model_path = piper_model_path or Path("models/piper-sinhala/model.onnx")
        self._vosk_model = None
        self._tts_lock = threading.Lock()

    def update(
        self,
        vosk_model_path: Path,
        voice_lang: str,
        tts_enabled: bool,
        tts_rate: int,
        sinhala_voice: str = DEFAULT_SINHALA_VOICE,
        piper_model_path: Path | None = None,
    ) -> None:
        if vosk_model_path != self.vosk_model_path:
            self._vosk_model = None
        self.vosk_model_path = vosk_model_path
        self.voice_lang = voice_lang or "en-US"
        self.tts_enabled = tts_enabled
        self.tts_rate = tts_rate
        self.sinhala_voice = sinhala_voice or DEFAULT_SINHALA_VOICE
        if piper_model_path is not None:
            self.piper_model_path = piper_model_path

    def _clean_for_speech(self, text: str) -> str:
        spoken = text.replace("•", "").replace("\n", ". ").strip()
        if len(spoken) > 320:
            spoken = spoken[:320] + "..."
        return spoken

    def has_piper_model(self) -> bool:
        config_path = Path(str(self.piper_model_path) + ".json")
        return (
            shutil.which("piper") is not None
            and self.piper_model_path.exists()
            and config_path.exists()
        )

    def _play_audio_file(self, audio_path: Path) -> None:
        """Play MP3/WAV safely via pygame (without clobbering active background music)."""
        if pygame is not None:
            try:
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                # If it's a WAV and music may be playing, use Sound channel so music keeps playing
                if audio_path.suffix.lower() == ".wav":
                    sound = pygame.mixer.Sound(str(audio_path))
                    channel = sound.play()
                    while channel is not None and channel.get_busy():
                        time.sleep(0.05)
                    return
                # For MP3 (edge-tts), use mixer.music only if idle so we don't stop user's song
                if not pygame.mixer.music.get_busy():
                    pygame.mixer.music.load(str(audio_path))
                    pygame.mixer.music.play()
                    while pygame.mixer.music.get_busy():
                        time.sleep(0.05)
                    if hasattr(pygame.mixer.music, "unload"):
                        pygame.mixer.music.unload()
                    return
            except Exception:
                pass

        # Lightweight Windows WAV fallback
        if sys.platform == "win32" and audio_path.suffix.lower() == ".wav":
            try:
                import winsound
                winsound.PlaySound(str(audio_path), winsound.SND_FILENAME)
            except Exception:
                pass

    def _speak_sinhala_edge(self, spoken: str) -> bool:
        if edge_tts is None:
            return False
        tmp_path: Path | None = None
        try:
            fd, raw_path = tempfile.mkstemp(prefix="agent_tts_", suffix=".mp3")
            os.close(fd)
            tmp_path = Path(raw_path)

            async def _synth() -> None:
                communicate = edge_tts.Communicate(spoken, self.sinhala_voice)
                await communicate.save(str(tmp_path))

            asyncio.run(_synth())
            self._play_audio_file(tmp_path)
            return True
        except Exception:
            return False
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _speak_sinhala_piper(self, spoken: str) -> bool:
        if not self.has_piper_model():
            return False
        piper_bin = shutil.which("piper")
        if not piper_bin:
            return False
        tmp_path: Path | None = None
        try:
            fd, raw_path = tempfile.mkstemp(prefix="agent_piper_", suffix=".wav")
            os.close(fd)
            tmp_path = Path(raw_path)
            cfg_path = Path(str(self.piper_model_path) + ".json")
            res = subprocess.run(
                [
                    piper_bin,
                    "--model",
                    str(self.piper_model_path),
                    "--config",
                    str(cfg_path),
                    "--output_file",
                    str(tmp_path),
                ],
                input=spoken.encode("utf-8"),
                capture_output=True,
                timeout=30,
            )
            if res.returncode != 0 or not tmp_path.exists():
                return False
            self._play_audio_file(tmp_path)
            return True
        except Exception:
            return False
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def speak_async(self, text: str, online: bool = False) -> None:
        if not self.tts_enabled or not text.strip():
            return
        thread = threading.Thread(target=self.speak, args=(text, online), daemon=True)
        thread.start()

    def speak(self, text: str, online: bool = False) -> None:
        if not self.tts_enabled:
            return
        spoken = self._clean_for_speech(text)
        if not spoken:
            return
        with self._tts_lock:
            if has_sinhala_text(spoken):
                # 1) Online: crisp Microsoft neural Sinhala voice (Sameera / Thilini)
                if online and self._speak_sinhala_edge(spoken):
                    return
                # 2) Offline fallback: optional local Piper Sinhala ONNX voice
                if self._speak_sinhala_piper(spoken):
                    return
                # 3) Never pass Sinhala Unicode to English-only Windows SAPI5
                return

            if pyttsx3 is None:
                return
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
        si_online = f"OK ({self.sinhala_voice})" if edge_tts is not None else "missing edge-tts"
        si_offline = "OK" if self.has_piper_model() else "optional model not installed"
        vosk_ok = "OK" if self.has_vosk_model() else "model not downloaded"
        return (
            f"Mic: {mic} | English TTS: {tts}\n"
            f"Sinhala TTS Online (edge-tts): {si_online}\n"
            f"Sinhala TTS Offline (Piper): {si_offline} | Offline STT (Vosk): {vosk_ok}"
        )
