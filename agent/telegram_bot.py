"""Lightweight Telegram Bot Remote for controlling the PC AI Agent wirelessly from Android/iPhone.

Zero extra dependencies (Python stdlib urllib long-polling).
- Works over 4G/5G/Wi-Fi from anywhere (no IP, no port forwarding, no firewall rules, no Bluetooth lag!)
- Native Sinhala/Singlish/English voice note transcription via Gemini (audio/ogg — no ffmpeg needed!)
- Strictly locked to a single Telegram User ID for security.
- Inline remote-control buttons for movies, volume, mode switch, and Confirm/Cancel prompts.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from agent.core import AgentResponse, HybridAgent

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None


def _remote_keyboard(tts_enabled: bool) -> Dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "⏪ -10s", "callback_data": "cmd:back 10"},
                {"text": "⏩ +10s", "callback_data": "cmd:forward 10"},
            ],
            [
                {"text": "▶ Play", "callback_data": "cmd:resume"},
                {"text": "⏸ Pause", "callback_data": "cmd:pause"},
            ],
            [
                {"text": "🔊 Vol +", "callback_data": "cmd:volume up"},
                {"text": "🔉 Vol -", "callback_data": "cmd:volume down"},
                {"text": "🔇 Mute", "callback_data": "cmd:mute"},
            ],
            [
                {"text": "🎵 Music", "callback_data": "cmd:play music"},
                {"text": "⏭ Next", "callback_data": "cmd:next"},
                {"text": "🎬 Films", "callback_data": "cmd:list movies"},
            ],
            [
                {"text": "💻 RAM", "callback_data": "cmd:ram"},
                {"text": "🔒 Lock", "callback_data": "cmd:lock pc"},
                {"text": "📊 Status", "callback_data": "cmd:status"},
            ],
            [
                {"text": "Offline", "callback_data": "mode:offline"},
                {"text": "Auto", "callback_data": "mode:auto"},
                {"text": "Online", "callback_data": "mode:online"},
            ],
            [
                {
                    "text": "PC Voice: ON" if tts_enabled else "PC Voice: MUTED",
                    "callback_data": "tts:toggle",
                },
            ],
        ]
    }


REPLY_BUTTON_COMMANDS: Dict[str, str] = {
    "⏪ -10s": "back 10",
    "⏩ +10s": "forward 10",
    "▶ Play": "resume",
    "⏸ Pause": "pause",
    "🔊 Vol +": "volume up",
    "🔉 Vol -": "volume down",
    "🔇 Mute": "mute",
    "🎬 Films": "list movies",
    "🎵 Music": "play music",
    "⏭ Next": "next",
    "💻 RAM": "ram",
    "🔒 Lock": "lock pc",
}


def _persistent_remote_bar() -> Dict[str, Any]:
    """Always-on bottom Reply Keyboard pinned above the Telegram keyboard."""
    return {
        "keyboard": [
            [{"text": "⏪ -10s"}, {"text": "⏩ +10s"}],
            [{"text": "▶ Play"}, {"text": "⏸ Pause"}],
            [{"text": "🔊 Vol +"}, {"text": "🔉 Vol -"}, {"text": "🔇 Mute"}],
            [{"text": "🎬 Films"}, {"text": "🎵 Music"}, {"text": "⏭ Next"}],
            [{"text": "💻 RAM"}, {"text": "🔒 Lock"}, {"text": "⚙ Menu"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def _confirm_keyboard() -> Dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Confirm", "callback_data": "confirm:yes"},
                {"text": "❌ Cancel", "callback_data": "confirm:no"},
            ]
        ]
    }


def transcribe_voice_gemini(ogg_bytes: bytes, api_key: str, model: str = "gemini-3.5-flash-lite") -> str:
    """Transcribe a Telegram .ogg voice note (Sinhala/Singlish/English) natively with Gemini."""
    if genai is None or genai_types is None:
        raise RuntimeError("google-genai package is not installed.")
    if not api_key:
        raise RuntimeError("Gemini API Key is missing — add it in PC Settings to use Telegram voice notes.")
    client = genai.Client(api_key=api_key)
    prompt = (
        "Transcribe this short Windows PC voice command exactly as spoken (keep Sinhala in Sinhala script, "
        "English in English, or mixed naturally). Common names include KMPlayer, Chrome, Notepad, VLC, "
        "WhatsApp, Telegram, VS Code, YouTube, This PC, Downloads, Desktop, Documents, Pictures, Videos. "
        "Output ONLY the transcribed words, nothing else."
    )
    response = client.models.generate_content(
        model=model or "gemini-3.5-flash-lite",
        contents=[
            genai_types.Part.from_bytes(data=ogg_bytes, mime_type="audio/ogg"),
            prompt,
        ],
    )
    return (getattr(response, "text", "") or "").strip()


class TelegramBotRemote:
    """Background long-polling Telegram bot wired directly to HybridAgent."""

    def __init__(
        self,
        agent: HybridAgent,
        token: str,
        allowed_user_id: str = "",
        on_activity: Optional[Callable[[str, AgentResponse], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.agent = agent
        self.token = (token or "").strip()
        self.allowed_user_id = str(allowed_user_id or "").strip()
        self.on_activity = on_activity
        self.on_status = on_status
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset = 0
        self.bot_username = ""

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _api_url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.token}/{method}"

    def _post_json(self, method: str, payload: Dict[str, Any], timeout: float = 35.0) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._api_url(method),
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _download_file(self, file_id: str) -> bytes:
        meta = self._post_json("getFile", {"file_id": file_id}, timeout=15.0)
        file_path = meta.get("result", {}).get("file_path", "")
        if not file_path:
            raise RuntimeError("Could not resolve Telegram voice file path.")
        url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
        with urllib.request.urlopen(url, timeout=30.0) as resp:
            return resp.read()

    def _send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> None:
        clean = (text or "").strip() or "Done."
        if len(clean) > 3900:
            clean = clean[:3900] + "\n..."
        payload: Dict[str, Any] = {"chat_id": chat_id, "text": clean}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            self._post_json("sendMessage", payload, timeout=15.0)
        except Exception:
            pass

    def _answer_callback(self, callback_id: str, text: str = "") -> None:
        try:
            self._post_json(
                "answerCallbackQuery",
                {"callback_query_id": callback_id, "text": text[:180]},
                timeout=10.0,
            )
        except Exception:
            pass

    def _is_user_allowed(self, user_id: str) -> bool:
        return bool(self.allowed_user_id) and str(user_id) == self.allowed_user_id

    def _emit_status(self, message: str) -> None:
        if self.on_status:
            self.on_status(message)

    def _run_command(self, chat_id: int | str, text: str, display_label: Optional[str] = None) -> None:
        resp = self.agent.process(text)
        if resp.speak and resp.text:
            self.agent.voice.speak_async(resp.text, online=self.agent.is_effectively_online())
        if self.on_activity:
            self.on_activity(display_label or text, resp)
        markup = _confirm_keyboard() if resp.pending_action is not None else None
        header = f"[{resp.mode_used.upper()}] " if resp.mode_used else ""
        self._send_message(chat_id, f"{header}{resp.text}", reply_markup=markup)

    def _handle_update(self, update: Dict[str, Any]) -> None:
        # --- Inline button clicks ---
        callback = update.get("callback_query")
        if callback:
            cb_id = str(callback.get("id", ""))
            user_id = str(callback.get("from", {}).get("id", ""))
            msg = callback.get("message") or {}
            chat_id = msg.get("chat", {}).get("id")
            data = str(callback.get("data", ""))
            if not self._is_user_allowed(user_id):
                self._answer_callback(cb_id, "Unauthorized user.")
                return
            if chat_id is None:
                self._answer_callback(cb_id)
                return

            if data.startswith("cmd:"):
                cmd = data[4:]
                self._answer_callback(cb_id, f"Running: {cmd}")
                self._run_command(chat_id, cmd)
            elif data.startswith("mode:"):
                mode = data[5:]
                reply = self.agent.set_mode(mode)
                self._answer_callback(cb_id, f"Mode: {mode.upper()}")
                self._send_message(chat_id, reply, reply_markup=_remote_keyboard(self.agent.config.tts_enabled))
            elif data == "tts:toggle":
                new_val = not self.agent.config.tts_enabled
                self.agent.config.tts_enabled = new_val
                self.agent.config.save()
                self.agent.voice.tts_enabled = new_val
                if not new_val:
                    self.agent.voice.stop()
                self._answer_callback(cb_id, "PC Voice ON" if new_val else "PC Voice MUTED")
                self._send_message(
                    chat_id,
                    "PC Voice replies: ON" if new_val else "PC Voice replies: MUTED",
                    reply_markup=_remote_keyboard(new_val),
                )
            elif data in {"confirm:yes", "confirm:no"}:
                approved = data == "confirm:yes"
                resp = self.agent.confirm_pending(approved)
                self._answer_callback(cb_id, "Confirmed" if approved else "Cancelled")
                if self.on_activity:
                    self.on_activity("Confirm" if approved else "Cancel", resp)
                self._send_message(chat_id, resp.text)
            else:
                self._answer_callback(cb_id)
            return

        # --- Text or Voice Messages ---
        msg = update.get("message")
        if not msg:
            return
        chat_id = msg.get("chat", {}).get("id")
        user_id = str(msg.get("from", {}).get("id", ""))
        if chat_id is None:
            return

        if not self.allowed_user_id:
            self._send_message(
                chat_id,
                f"Setup needed! Your Telegram User ID is:\n{user_id}\n\n"
                "Copy this ID and paste it into PC AI Agent → Settings → Telegram Allowed User ID, then Save.",
            )
            return

        if not self._is_user_allowed(user_id):
            return  # Silently ignore strangers

        # Voice note (.ogg)
        voice = msg.get("voice")
        if voice and voice.get("file_id"):
            self._send_message(chat_id, "🎙 Listening to your voice note...")
            try:
                ogg_bytes = self._download_file(str(voice["file_id"]))
                transcript = transcribe_voice_gemini(
                    ogg_bytes,
                    api_key=self.agent.config.gemini_api_key,
                    model=self.agent.config.gemini_model,
                )
            except Exception as exc:
                self._send_message(chat_id, f"Voice note error: {exc}")
                return
            if not transcript:
                self._send_message(chat_id, "Couldn't hear any words clearly. Try again!")
                return
            self._send_message(chat_id, f"Heard: {transcript}")
            self._run_command(chat_id, transcript, display_label=f"🎙 {transcript}")
            return

        # Plain text command
        text = str(msg.get("text", "")).strip()
        if not text:
            return
        low = text.lower().split()[0]
        if low in {"/start", "/remote", "/buttons"}:
            eff = "ONLINE" if self.agent.is_effectively_online() else "OFFLINE"
            self._send_message(
                chat_id,
                f"PC AI Agent connected! ({eff} mode)\n"
                "Remote bar pinned at the bottom! Send any Sinhala/English text or a Voice Note 🎙 anytime.\n"
                "(/menu for Mode & PC Voice toggle • /hide to hide the bar)",
                reply_markup=_persistent_remote_bar(),
            )
            return
        if low == "/menu" or text == "⚙ Menu":
            eff = "ONLINE" if self.agent.is_effectively_online() else "OFFLINE"
            self._send_message(
                chat_id,
                f"Quick Settings ({eff} mode):",
                reply_markup=_remote_keyboard(self.agent.config.tts_enabled),
            )
            return
        if low == "/hide":
            self._send_message(
                chat_id,
                "Remote bar hidden. Send /start anytime to bring it back!",
                reply_markup={"remove_keyboard": True},
            )
            return

        mapped_cmd = REPLY_BUTTON_COMMANDS.get(text)
        if mapped_cmd is not None:
            self._run_command(chat_id, mapped_cmd, display_label=text)
            return

        self._run_command(chat_id, text)

    def _poll_loop(self) -> None:
        try:
            me = self._post_json("getMe", {}, timeout=15.0)
            if not me.get("ok"):
                self._emit_status("Invalid Telegram bot token.")
                return
            self.bot_username = str(me.get("result", {}).get("username", ""))
            self._emit_status(f"Telegram bot running: @{self.bot_username}")
        except Exception as exc:
            self._emit_status(f"Telegram connection failed: {exc}")
            return

        while not self._stop_event.is_set():
            try:
                data = self._post_json(
                    "getUpdates",
                    {"offset": self._offset, "timeout": 25, "allowed_updates": ["message", "callback_query"]},
                    timeout=35.0,
                )
                updates: List[Dict[str, Any]] = data.get("result") or []
                for upd in updates:
                    upd_id = int(upd.get("update_id", 0))
                    if upd_id >= self._offset:
                        self._offset = upd_id + 1
                    try:
                        self._handle_update(upd)
                    except Exception:
                        pass
            except urllib.error.URLError:
                if not self._stop_event.is_set():
                    time.sleep(3.0)
            except Exception:
                if not self._stop_event.is_set():
                    time.sleep(3.0)

    def start(self) -> None:
        if self.is_running:
            return
        if not self.token:
            raise RuntimeError("Telegram Bot Token is empty. Add it in Settings first.")
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._thread = None
