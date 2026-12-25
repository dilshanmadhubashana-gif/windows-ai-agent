"""Core Hybrid AI Agent orchestrator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from agent.email_service import EmailService
from agent.fast_router import route_command
from agent.llm_offline import OfflineLLM
from agent.llm_online import OnlineLLM
from agent.tools import CONFIRMATION_TOOLS, ONLINE_ONLY_TOOLS, MusicPlayer, NotesStore, ToolExecutor
from agent.voice import VoiceEngine
from config import AgentConfig, has_internet


@dataclass
class PendingAction:
    tool: str
    args: Dict[str, Any]
    summary: str


@dataclass
class AgentResponse:
    text: str
    mode_used: str  # "fast" | "online" | "offline" | "system"
    pending_action: Optional[PendingAction] = None
    speak: bool = True
    meta: Dict[str, Any] = field(default_factory=dict)


class HybridAgent:
    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        internet_checker: Callable[[], bool] = has_internet,
    ) -> None:
        self.config = config or AgentConfig.load()
        self.internet_checker = internet_checker
        self.history: List[Dict[str, str]] = []
        self.pending_action: Optional[PendingAction] = None

        self.email = EmailService(self.config.gmail_address, self.config.gmail_app_password)
        self.music = MusicPlayer(self.config.music_dir)
        self.notes = NotesStore()
        self.online_llm = OnlineLLM(self.config.gemini_api_key, self.config.gemini_model)
        self.offline_llm = OfflineLLM(self.config.ollama_url, self.config.ollama_model)
        self.voice = VoiceEngine(
            vosk_model_path=self.config.resolved_vosk_path(),
            voice_lang=self.config.voice_lang,
            tts_enabled=self.config.tts_enabled,
            tts_rate=self.config.tts_rate,
            sinhala_voice=self.config.sinhala_voice,
            piper_model_path=self.config.resolved_piper_path(),
        )
        self.tools = ToolExecutor(
            config=self.config,
            email_service=self.email,
            music_player=self.music,
            notes_store=self.notes,
            on_set_mode=self.set_mode,
            on_get_status=self.get_status_text,
        )

    def reload_config(self, config: AgentConfig) -> None:
        self.config = config
        self.email.update(config.gmail_address, config.gmail_app_password)
        self.music.set_directory(config.music_dir)
        self.online_llm.update(config.gemini_api_key, config.gemini_model)
        self.offline_llm.update(config.ollama_url, config.ollama_model)
        self.voice.update(
            vosk_model_path=config.resolved_vosk_path(),
            voice_lang=config.voice_lang,
            tts_enabled=config.tts_enabled,
            tts_rate=config.tts_rate,
            sinhala_voice=config.sinhala_voice,
            piper_model_path=config.resolved_piper_path(),
        )

    def is_effectively_online(self) -> bool:
        if self.config.agent_mode == "offline":
            return False
        if self.config.agent_mode == "online":
            return True
        return bool(self.internet_checker())

    def set_mode(self, mode: str) -> str:
        clean = mode.strip().lower()
        if clean not in {"online", "offline", "auto"}:
            return f"Invalid mode '{mode}'. Choose online, offline, or auto."
        self.config.agent_mode = clean
        self.config.save()
        if clean == "offline":
            return "Switched to OFFLINE mode. I'll only use local tools and Ollama."
        if clean == "online":
            return "Switched to ONLINE mode. Gemini, web, and email tools are enabled."
        online_now = self.internet_checker()
        return f"Switched to AUTO mode (currently {'ONLINE' if online_now else 'OFFLINE'})."

    def get_status_text(self) -> str:
        net = self.internet_checker()
        eff = "ONLINE" if self.is_effectively_online() else "OFFLINE"
        ollama_ok = self.offline_llm.is_available()
        gemini_ok = self.online_llm.is_configured()
        gmail_ok = self.email.is_configured()
        return (
            f"Mode: {self.config.agent_mode.upper()} (Active: {eff})\n"
            f"Internet: {'Connected' if net else 'No connection'}\n"
            f"Gemini (Online AI): {'Ready' if gemini_ok else 'Missing API key'}\n"
            f"Ollama (Offline AI): {'Running' if ollama_ok else 'Not running'} ({self.config.ollama_model})\n"
            f"Gmail: {'Configured' if gmail_ok else 'Not configured'}\n"
            f"{self.voice.voice_status()}"
        )

    def _record_history(self, user_text: str, reply_text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": reply_text})
        if len(self.history) > 16:
            self.history = self.history[-16:]

    def confirm_pending(self, approved: bool) -> AgentResponse:
        pending = self.pending_action
        self.pending_action = None
        if pending is None:
            return AgentResponse(text="There is no pending action to confirm.", mode_used="system")
        if not approved:
            return AgentResponse(text="Cancelled. I didn't do it.", mode_used="system")
        if pending.tool in ONLINE_ONLY_TOOLS and not self.is_effectively_online():
            return AgentResponse(
                text=f"Can't run '{pending.tool}' while in OFFLINE mode. Say 'go online' first.",
                mode_used="offline",
            )
        try:
            result = self.tools.execute(pending.tool, pending.args)
        except Exception as exc:
            result = f"Failed to run '{pending.tool}': {exc}"
        self._record_history(f"[Confirmed {pending.tool}]", result)
        return AgentResponse(text=result, mode_used="system")

    def _handle_intent(self, intent: Dict[str, Any], effective_online: bool, source: str) -> AgentResponse:
        if intent.get("type") != "action":
            reply = str(intent.get("reply", "")).strip() or "Okay!"
            return AgentResponse(text=reply, mode_used=source)

        tool = str(intent.get("tool", "")).strip()
        args = intent.get("args") if isinstance(intent.get("args"), dict) else {}

        if tool in ONLINE_ONLY_TOOLS and not effective_online:
            return AgentResponse(
                text=f"'{tool}' needs internet, and I'm currently OFFLINE. Switch to Online/Auto mode and try again.",
                mode_used="offline",
            )

        if tool in CONFIRMATION_TOOLS:
            summary = self.tools.describe_confirmation(tool, args)
            self.pending_action = PendingAction(tool=tool, args=args, summary=summary)
            return AgentResponse(
                text=summary,
                mode_used=source,
                pending_action=self.pending_action,
            )

        try:
            result = self.tools.execute(tool, args)
        except Exception as exc:
            result = f"Oops, '{tool}' failed: {exc}"
        return AgentResponse(text=result, mode_used=source)

    def process(self, user_text: str) -> AgentResponse:
        text = (user_text or "").strip()
        if not text:
            return AgentResponse(text="", mode_used="system", speak=False)

        if self.pending_action is not None:
            low = text.lower().strip(" .!?")
            if low in {"yes", "y", "ok", "confirm", "do it", "yes please", "ow", "hari", "karanna", "ඔව්", "හරි", "කරන්න"}:
                return self.confirm_pending(True)
            if low in {"no", "n", "cancel", "stop", "don't", "dont", "epa", "cancel karanna", "එපා", "නවත්තන්න"}:
                return self.confirm_pending(False)

        fast_intent = route_command(text)
        effective_online = self.is_effectively_online()
        if fast_intent is not None:
            resp = self._handle_intent(fast_intent, effective_online, source="fast")
            self._record_history(text, resp.text)
            return resp

        online_error: Optional[str] = None
        if effective_online and self.online_llm.is_configured():
            try:
                intent = self.online_llm.generate(text, history=self.history)
                resp = self._handle_intent(intent, True, source="online")
                self._record_history(text, resp.text)
                return resp
            except Exception as exc:
                online_error = str(exc)
                if self.config.agent_mode == "online":
                    msg = f"Online AI error: {online_error}"
                    self._record_history(text, msg)
                    return AgentResponse(text=msg, mode_used="online")

        try:
            intent = self.offline_llm.generate(text, history=self.history)
            resp = self._handle_intent(intent, effective_online, source="offline")
            if online_error:
                resp.text = f"(Offline fallback) {resp.text}"
            self._record_history(text, resp.text)
            return resp
        except Exception as exc:
            if effective_online and not self.online_llm.is_configured():
                msg = (
                    "For open-ended questions, add your Gemini API Key in Settings (Online AI), "
                    f"or start Ollama with '{self.config.ollama_model}' (Offline AI).\n"
                    "Direct commands like 'open chrome', 'play music', 'note ...', 'help' still work instantly!"
                )
            elif online_error:
                msg = f"Online AI failed ({online_error}) and Offline Ollama isn't available ({exc})."
            else:
                msg = (
                    f"{exc}\nTip: Direct commands like 'open notepad', 'play music', "
                    "'volume up', 'ram', 'help' work right now without Ollama!"
                )
            self._record_history(text, msg)
            return AgentResponse(text=msg, mode_used="offline")
