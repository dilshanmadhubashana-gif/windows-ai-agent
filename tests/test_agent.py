"""Unit tests for Hybrid Windows AI Agent (runnable cross-platform without API keys)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.core import HybridAgent
from agent.fast_router import route_command
from agent.prompt import parse_llm_response
from agent.tools import MusicPlayer, NotesStore
from config import AgentConfig


class TestFastRouter(unittest.TestCase):
    def test_mode_toggles_english_and_singlish(self):
        self.assertEqual(route_command("go offline"), {"type": "action", "tool": "set_mode", "args": {"mode": "offline"}, "reply": ""})
        self.assertEqual(route_command("offline yanna")["args"]["mode"], "offline")
        self.assertEqual(route_command("online enna")["args"]["mode"], "online")
        self.assertEqual(route_command("auto mode")["args"]["mode"], "auto")

    def test_open_app_and_website(self):
        self.assertEqual(route_command("open chrome")["tool"], "open_app")
        self.assertEqual(route_command("chrome open karanna")["args"]["name"], "chrome")
        self.assertEqual(route_command("open youtube")["tool"], "open_website")
        self.assertEqual(route_command("open google.com")["tool"], "open_website")

    def test_music_commands(self):
        self.assertEqual(route_command("play music")["tool"], "play_music")
        self.assertEqual(route_command("sinduwak danna")["tool"], "play_music")
        self.assertEqual(route_command("play shape of you")["args"]["query"], "shape of you")
        self.assertEqual(route_command("play shape of you on youtube")["tool"], "play_youtube")
        self.assertEqual(route_command("next song")["tool"], "next_music")
        self.assertEqual(route_command("pause")["tool"], "pause_music")

    def test_email_command(self):
        intent = route_command("send email to test@example.com subject Hello body How are you?")
        self.assertEqual(intent["tool"], "send_email")
        self.assertEqual(intent["args"]["to"], "test@example.com")
        self.assertEqual(intent["args"]["subject"], "Hello")
        self.assertEqual(intent["args"]["body"], "How are you?")

    def test_unmatched_returns_none(self):
        self.assertIsNone(route_command("explain quantum computing simply"))

    def test_sinhala_unicode_greetings_and_commands(self):
        hi = route_command("හායි මචන්")
        self.assertEqual(hi["type"], "chat")
        self.assertIn("හායි මචන්", hi["reply"])
        self.assertEqual(route_command("නෝට්පෑඩ් ඔපන් කරන්න"), {"type": "action", "tool": "open_app", "args": {"name": "notepad"}, "reply": ""})
        self.assertEqual(route_command("ක්‍රෝම් ඔපන් කරන්න")["args"]["name"], "chrome")
        self.assertEqual(route_command("සින්දුවක් දාන්න")["tool"], "play_music")
        self.assertEqual(route_command("රැම්")["tool"], "system_info")
        self.assertEqual(route_command("ඔෆ්ලයින් යන්න")["args"]["mode"], "offline")
        self.assertEqual(route_command("සද්දෙ වැඩි කරන්න")["tool"], "volume_up")


class TestPromptParser(unittest.TestCase):
    def test_parses_fenced_json_action(self):
        raw = '```json\n{"type": "action", "tool": "open_app", "args": {"name": "notepad"}, "reply": "Sure"}\n```'
        parsed = parse_llm_response(raw)
        self.assertEqual(parsed["type"], "action")
        self.assertEqual(parsed["tool"], "open_app")
        self.assertEqual(parsed["args"]["name"], "notepad")

    def test_falls_back_to_chat_on_plain_text(self):
        parsed = parse_llm_response("Hello machan, how can I help?")
        self.assertEqual(parsed["type"], "chat")
        self.assertIn("Hello machan", parsed["reply"])


class TestNotesAndMusic(unittest.TestCase):
    def test_notes_crud(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = NotesStore(Path(tmp) / "notes.json")
            self.assertIn("Saved note #1", store.add("Buy milk"))
            self.assertIn("Buy milk", store.list_notes())
            self.assertIn("Deleted note #1", store.delete(1))
            self.assertIn("don't have any notes", store.list_notes())

    def test_music_scan_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            player = MusicPlayer(tmp)
            self.assertIn("No music files found", player.list_tracks())


class TestHybridAgent(unittest.TestCase):
    def _make_agent(self, tmpdir: str, mode: str = "auto", online: bool = True) -> HybridAgent:
        cfg = AgentConfig(agent_mode=mode, music_dir=tmpdir, tts_enabled=False)
        agent = HybridAgent(config=cfg, internet_checker=lambda: online)
        agent.notes = NotesStore(Path(tmpdir) / "notes.json")
        agent.tools.notes = agent.notes
        agent.config.save = MagicMock()
        return agent

    def test_offline_blocks_online_only_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self._make_agent(tmp, mode="offline", online=True)
            resp = agent.process("check emails")
            self.assertIn("OFFLINE", resp.text)
            self.assertEqual(resp.mode_used, "offline")

    def test_confirmation_flow_for_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self._make_agent(tmp, mode="online", online=True)
            agent.email.send_email = MagicMock(return_value="Email sent to a@b.com")

            resp = agent.process("send email to a@b.com subject Hi body Testing")
            self.assertIsNotNone(resp.pending_action)
            agent.email.send_email.assert_not_called()

            confirm_resp = agent.process("yes")
            self.assertIsNone(agent.pending_action)
            agent.email.send_email.assert_called_once_with(to="a@b.com", subject="Hi", body="Testing")
            self.assertIn("Email sent", confirm_resp.text)

    def test_confirmation_cancel_singlish(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self._make_agent(tmp, mode="offline", online=False)
            resp = agent.process("shutdown pc")
            self.assertIsNotNone(resp.pending_action)
            cancel_resp = agent.process("epa")
            self.assertIsNone(agent.pending_action)
            self.assertIn("Cancelled", cancel_resp.text)

    def test_auto_mode_falls_back_to_ollama(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self._make_agent(tmp, mode="auto", online=True)
            agent.online_llm.is_configured = MagicMock(return_value=True)
            agent.online_llm.generate = MagicMock(side_effect=RuntimeError("API timeout"))
            agent.offline_llm.generate = MagicMock(return_value={"type": "chat", "reply": "Hi from Ollama!"})

            resp = agent.process("tell me a quick joke")
            self.assertEqual(resp.mode_used, "offline")
            self.assertIn("Offline fallback", resp.text)
            self.assertIn("Hi from Ollama!", resp.text)

    def test_online_gemini_tool_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self._make_agent(tmp, mode="auto", online=True)
            agent.online_llm.is_configured = MagicMock(return_value=True)
            agent.online_llm.generate = MagicMock(
                return_value={"type": "action", "tool": "add_note", "args": {"text": "Call Kasun"}, "reply": "Noted!"}
            )
            resp = agent.process("please remember to call Kasun")
            self.assertEqual(resp.mode_used, "online")
            self.assertIn("Call Kasun", resp.text)


class TestOfflineLLMModels(unittest.TestCase):
    @patch("agent.llm_offline.OfflineLLM._get_json")
    def test_list_models(self, mock_get_json):
        from agent.llm_offline import OfflineLLM

        mock_get_json.return_value = {"models": [{"name": "llama3.2:1b"}, {"name": "qwen2.5:1.5b"}]}
        llm = OfflineLLM()
        self.assertEqual(llm.list_models(), ["llama3.2:1b", "qwen2.5:1.5b"])


class TestSinhalaTTS(unittest.TestCase):
    def test_has_sinhala_text(self):
        from agent.voice import has_sinhala_text

        self.assertTrue(has_sinhala_text("හායි මචන්!"))
        self.assertFalse(has_sinhala_text("Hello machan!"))

    def test_online_sinhala_uses_edge_tts_default_sameera(self):
        from agent.voice import VoiceEngine

        engine = VoiceEngine(Path("models/vosk"))
        self.assertEqual(engine.sinhala_voice, "si-LK-SameeraNeural")
        engine._speak_sinhala_edge = MagicMock(return_value=True)
        engine._speak_sinhala_piper = MagicMock(return_value=False)

        engine.speak("හායි මචන්", online=True)
        engine._speak_sinhala_edge.assert_called_once_with("හායි මචන්")
        engine._speak_sinhala_piper.assert_not_called()

    def test_offline_sinhala_falls_back_to_piper(self):
        from agent.voice import VoiceEngine

        engine = VoiceEngine(Path("models/vosk"))
        engine._speak_sinhala_edge = MagicMock(return_value=False)
        engine._speak_sinhala_piper = MagicMock(return_value=True)

        engine.speak("ආයුබෝවන්", online=False)
        engine._speak_sinhala_edge.assert_not_called()
        engine._speak_sinhala_piper.assert_called_once_with("ආයුබෝවන්")


if __name__ == "__main__":
    unittest.main()
