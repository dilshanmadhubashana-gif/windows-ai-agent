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


class TestMovies(unittest.TestCase):
    def test_movie_command_routing(self):
        self.assertEqual(route_command("play movie avatar"), {"type": "action", "tool": "play_movie", "args": {"query": "avatar"}, "reply": ""})
        self.assertEqual(route_command("play film spider man in kmplayer")["args"]["query"], "spider man")
        self.assertEqual(route_command("kgf movie eka danna")["args"]["query"], "kgf")
        self.assertEqual(route_command("avatar film eka play karanna")["args"]["query"], "avatar")
        self.assertEqual(route_command("ඇවටාර් ෆිල්ම් එක දාන්න")["args"]["query"], "ඇවටාර්")
        self.assertEqual(route_command("list movies")["tool"], "list_movies")

    def test_search_movies_fuzzy_and_skip_dirs(self):
        from agent.movies import search_movies

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movies = root / "Movies"
            movies.mkdir()
            (movies / "Spider-Man.No.Way.Home.2021.1080p.mkv").write_bytes(b"0" * 5000)
            (movies / "Spider-Man.Sample.mp4").write_bytes(b"0" * 200)
            sys_dir = root / "Windows"
            sys_dir.mkdir()
            (sys_dir / "Spider-Man.fake.mp4").write_bytes(b"0" * 9000)

            found = search_movies("spider man", search_roots=[root])
            names = [p.name for p, _ in found]
            self.assertEqual(names[0], "Spider-Man.No.Way.Home.2021.1080p.mkv")
            self.assertNotIn("Spider-Man.fake.mp4", names)

    def test_play_movie_launches_kmplayer_on_windows(self):
        from agent import movies as movies_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            film = root / "Avatar.2009.1080p.mkv"
            film.write_bytes(b"x" * 1024)
            fake_kmp = root / "KMPlayer64.exe"
            fake_kmp.write_bytes(b"exe")

            with patch.object(movies_mod, "IS_WINDOWS", True), patch.object(
                movies_mod.subprocess, "Popen"
            ) as mock_popen:
                msg = movies_mod.play_movie(
                    "avatar",
                    kmplayer_path=str(fake_kmp),
                    search_roots=[root],
                )
                mock_popen.assert_called_once_with([str(fake_kmp), str(film)])
                self.assertIn("KMPlayer", msg)
                self.assertIn("Avatar.2009.1080p.mkv", msg)

    def test_generic_play_falls_back_to_movie(self):
        intent = route_command("Play O.M Operation Mole (2026)")
        self.assertEqual(intent["tool"], "play_media")
        self.assertEqual(intent["args"]["query"], "o.m operation mole (2026)")

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp, tts_enabled=False)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            with patch("agent.tools._search_play_movie", return_value="Playing 'O.M.Operation.Mole.2026.mkv' in KMPlayer.") as mock_movie:
                resp = agent.process("Play O.M Operation Mole (2026)")
                mock_movie.assert_called_once()
                self.assertIn("KMPlayer", resp.text)

    def test_clean_for_speech_strips_path_and_release_tags(self):
        from agent.voice import VoiceEngine

        engine = VoiceEngine(Path("models/vosk"))
        raw = (
            "Playing 'Avengers.Endgame.Encore.2026.IMAX.720p.10bit._.6CH.x265.HEVC-Baiscopewatch.com.mkv' (1.46 GB) in KMPlayer.\n"
            r"Path: C:\Users\NANEX\Downloads\Avengers.Endgame.Encore.2026.IMAX.720p.10bit._.6CH.x265.HEVC-Baiscopewatch.com.mkv"
            "\nOther matches: Avengers.Endgame.2019.mkv"
        )
        cleaned = engine._clean_for_speech(raw)
        self.assertEqual(cleaned, "Playing Avengers Endgame Encore 2026 in KMPlayer.")
        self.assertNotIn("Downloads", cleaned)
        self.assertNotIn("HEVC", cleaned)
        self.assertNotIn("1.46", cleaned)

        fake_engine = MagicMock()
        engine._active_engine = fake_engine
        engine.stop()
        fake_engine.stop.assert_called_once()
        self.assertTrue(engine._stop_event.is_set())

    def test_auto_pairs_sinhala_srt_for_kmplayer(self):
        from agent import movies as movies_mod
        from agent.voice import VoiceEngine

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movie_dir = root / "Movies"
            dl_dir = root / "Downloads"
            movie_dir.mkdir()
            dl_dir.mkdir()

            film = movie_dir / "Avengers.Endgame.Encore.2026.IMAX.720p.mkv"
            film.write_bytes(b"v" * 1024)
            # Sinhala .srt located in Downloads with slightly different name
            srt = dl_dir / "Avengers Endgame Encore (2026) - Baiscope.lk.srt"
            srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nආයුබෝවන්!\n", encoding="utf-8")

            fake_kmp = root / "KMPlayer64.exe"
            fake_kmp.write_bytes(b"exe")

            with patch.object(movies_mod, "IS_WINDOWS", True), patch.object(
                movies_mod.subprocess, "Popen"
            ) as mock_popen:
                msg = movies_mod.play_movie(
                    "avengers endgame",
                    kmplayer_path=str(fake_kmp),
                    search_roots=[movie_dir, dl_dir],
                )
                expected_srt = film.with_suffix(".srt")
                self.assertTrue(expected_srt.exists())
                self.assertIn("ආයුබෝවන්", expected_srt.read_text(encoding="utf-8"))
                self.assertTrue(srt.exists())  # Original file is preserved (copied, not moved)
                mock_popen.assert_called_once_with([str(fake_kmp), str(film)])
                self.assertIn("Sinhala subtitles", msg)

                engine = VoiceEngine(Path("models/vosk"))
                self.assertEqual(
                    engine._clean_for_speech(msg),
                    "Playing Avengers Endgame Encore 2026 with Sinhala subtitles in KMPlayer.",
                )

    def test_auto_extracts_sinhala_srt_from_zip(self):
        import zipfile
        from agent import movies as movies_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dl_dir = root / "Downloads"
            dl_dir.mkdir()
            film = dl_dir / "Avengers.Endgame.Encore.2026.IMAX.720p.mkv"
            film.write_bytes(b"v" * 1024)

            arc = dl_dir / "Avengers Endgame Encore 2026 Sinhala Subtitle.zip"
            with zipfile.ZipFile(arc, "w") as zf:
                zf.writestr("sub/Avengers.2026.si.srt", "1\n00:00:01,000 --> 00:00:03,000\nසාදරයෙන් පිළිගනිමු!\n")
                zf.writestr("readme.txt", "baiscope")

            fake_kmp = root / "KMPlayer64.exe"
            fake_kmp.write_bytes(b"exe")

            with patch.object(movies_mod, "IS_WINDOWS", True), patch.object(
                movies_mod.subprocess, "Popen"
            ) as mock_popen:
                msg = movies_mod.play_movie(
                    "avengers endgame",
                    kmplayer_path=str(fake_kmp),
                    search_roots=[dl_dir],
                )
                expected_srt = film.with_suffix(".srt")
                self.assertTrue(expected_srt.exists())
                self.assertIn("සාදරයෙන් පිළිගනිමු", expected_srt.read_text(encoding="utf-8"))
                self.assertTrue(arc.exists())
                mock_popen.assert_called_once_with([str(fake_kmp), str(film)])
                self.assertIn("Extracted from", msg)
                self.assertIn("Sinhala subtitles", msg)

    def test_matches_noisy_operation_mole_filename_with_rar(self):
        from agent import movies as movies_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vid_dir = root / "Downloads" / "Video"
            dl_dir = root / "Downloads"
            vid_dir.mkdir(parents=True)

            film = vid_dir / "O.M Operation Mole (2026) Tamil HQ _ - 720p - HEVC - x265 - (DD+5.1 - 192Kbps & AAC 2.0) - 1.2GB - ESub.mkv"
            film.write_bytes(b"v" * 1024)
            rar = dl_dir / "O.M.Operation.Mole.2026.Sinhala.Subtitle.rar"
            rar.write_bytes(b"Rar!")

            self.assertEqual(movies_mod._core_title_tokens(film.stem), ["operation", "mole", "2026"])
            found_arc = movies_mod._find_matching_archive(film, search_roots=[dl_dir])
            self.assertEqual(found_arc, rar)


class TestMobileRemote(unittest.TestCase):
    def test_remote_auth_command_mode_and_tts(self):
        import json
        import urllib.error
        import urllib.request
        from agent.mobile_remote import MobileRemoteServer

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp, tts_enabled=True, remote_port=0, remote_pin="4321")
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            agent.config.save = MagicMock()
            srv = MobileRemoteServer(agent=agent, port=0, pin="4321")
            try:
                url = srv.start()
                base = url.split("/?pin=")[0]

                # HTML page loads without PIN
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("PC AI Remote", resp.read().decode("utf-8"))

                # API rejects missing/wrong PIN
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/state", timeout=5)
                self.assertEqual(ctx.exception.code, 401)

                # Authorized command runs fast router
                req = urllib.request.Request(
                    f"{base}/api/command",
                    data=json.dumps({"text": "note from android"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Agent-Pin": "4321"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("Saved note", data["reply"])
                    self.assertEqual(data["mode_used"], "fast")

                # Toggle TTS mute via remote
                req_tts = urllib.request.Request(
                    f"{base}/api/tts",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "X-Agent-Pin": "4321"},
                    method="POST",
                )
                with urllib.request.urlopen(req_tts, timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertFalse(data["tts_enabled"])
            finally:
                srv.stop()


class TestTelegramBot(unittest.TestCase):
    def _make_bot(self, tmp: str, allowed_user_id: str = ""):
        from agent.telegram_bot import TelegramBotRemote
        from agent.tools import NotesStore

        cfg = AgentConfig(
            agent_mode="offline",
            music_dir=tmp,
            tts_enabled=False,
            gemini_api_key="fake-key",
            gemini_model="gemini-3.5-flash-lite",
            telegram_bot_token="123:FAKE_TOKEN",
            telegram_allowed_user_id=allowed_user_id,
        )
        agent = HybridAgent(config=cfg, internet_checker=lambda: False)
        agent.config.save = MagicMock()
        agent.tools.notes = NotesStore(Path(tmp) / "notes.json")
        bot = TelegramBotRemote(agent=agent, token="123:FAKE_TOKEN", allowed_user_id=allowed_user_id)
        sent = []
        answered = []
        bot._send_message = lambda chat_id, text, reply_markup=None: sent.append((chat_id, text, reply_markup))
        bot._answer_callback = lambda cb_id, text="": answered.append((cb_id, text))
        return bot, agent, sent, answered

    def test_blank_allowed_user_id_replies_with_numeric_id_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot, agent, sent, _ = self._make_bot(tmp, allowed_user_id="")
            bot._handle_update({"message": {"chat": {"id": 99}, "from": {"id": 555777}, "text": "note secret"}})
            self.assertEqual(len(sent), 1)
            self.assertIn("555777", sent[0][1])
            self.assertNotIn("secret", agent.tools.notes.list_notes())

    def test_unauthorized_user_is_silently_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot, agent, sent, answered = self._make_bot(tmp, allowed_user_id="111222")
            bot._handle_update({"message": {"chat": {"id": 99}, "from": {"id": 999888}, "text": "note hacked"}})
            self.assertEqual(sent, [])
            self.assertNotIn("hacked", agent.tools.notes.list_notes())

            bot._handle_update(
                {
                    "callback_query": {
                        "id": "cb1",
                        "from": {"id": 999888},
                        "message": {"chat": {"id": 99}},
                        "data": "cmd:note hacked",
                    }
                }
            )
            self.assertEqual(sent, [])
            self.assertEqual(answered, [("cb1", "Unauthorized user.")])
            self.assertNotIn("hacked", agent.tools.notes.list_notes())

    def test_authorized_text_command_runs_agent(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot, agent, sent, _ = self._make_bot(tmp, allowed_user_id="111222")
            bot._handle_update({"message": {"chat": {"id": 42}, "from": {"id": 111222}, "text": "note buy milk"}})
            self.assertEqual(len(sent), 1)
            self.assertIn("Saved note", sent[0][1])
            self.assertIn("buy milk", agent.tools.notes.list_notes())

    def test_authorized_confirm_and_cancel_callbacks(self):
        from agent.core import PendingAction

        with tempfile.TemporaryDirectory() as tmp:
            bot, agent, sent, answered = self._make_bot(tmp, allowed_user_id="111222")
            agent.pending_action = PendingAction(
                tool="shutdown_pc",
                args={},
                summary="Shut down PC?",
            )
            with patch.object(agent.tools, "execute", return_value="Shutting down!") as mock_exec:
                bot._handle_update(
                    {
                        "callback_query": {
                            "id": "cb_yes",
                            "from": {"id": 111222},
                            "message": {"chat": {"id": 42}},
                            "data": "confirm:yes",
                        }
                    }
                )
                mock_exec.assert_called_once_with("shutdown_pc", {})
            self.assertEqual(answered, [("cb_yes", "Confirmed")])
            self.assertIn("Shutting down!", sent[-1][1])
            self.assertIsNone(agent.pending_action)

            agent.pending_action = PendingAction(
                tool="shutdown_pc",
                args={},
                summary="Shut down PC?",
            )
            bot._handle_update(
                {
                    "callback_query": {
                        "id": "cb_no",
                        "from": {"id": 111222},
                        "message": {"chat": {"id": 42}},
                        "data": "confirm:no",
                    }
                }
            )
            self.assertEqual(answered[-1], ("cb_no", "Cancelled"))
            self.assertIsNone(agent.pending_action)

    def test_authorized_voice_note_transcribes_and_executes(self):
        import agent.telegram_bot as tg_mod

        with tempfile.TemporaryDirectory() as tmp:
            bot, agent, sent, _ = self._make_bot(tmp, allowed_user_id="111222")
            bot._download_file = MagicMock(return_value=b"OggSfakebytes")
            with patch.object(tg_mod, "transcribe_voice_gemini", return_value="note voice test") as mock_tr:
                bot._handle_update(
                    {
                        "message": {
                            "chat": {"id": 42},
                            "from": {"id": 111222},
                            "voice": {"file_id": "file123"},
                        }
                    }
                )
                mock_tr.assert_called_once_with(
                    b"OggSfakebytes",
                    api_key="fake-key",
                    model="gemini-3.5-flash-lite",
                )
            self.assertTrue(any("Heard: note voice test" in msg for _, msg, _ in sent))
            self.assertTrue(any("Saved note" in msg for _, msg, _ in sent))
            self.assertIn("voice test", agent.tools.notes.list_notes())


class TestOpenFolder(unittest.TestCase):
    def test_folder_and_drive_routing_english_singlish_sinhala(self):
        cases = [
            ("open downloads", "downloads"),
            ("open desktop", "desktop"),
            ("open video folder", "video"),
            ("open folder My Projects", "My Projects"),
            ("open d drive", "d drive"),
            ("open d:", "d:"),
            ("open this pc", "this pc"),
            ("movies folder eka open karanna", "movies"),
            ("d drive eka open karanna", "d drive"),
            ("ඩවුන්ලෝඩ්ස් ඔපන් කරන්න", "ඩවුන්ලෝඩ්ස්"),
            ("ෆිල්ම් ෆෝල්ඩරේ අරින්න", "ෆිල්ම්"),
            ("ඩී ඩ්‍රයිව් එක ඔපන් කරන්න", "ඩී drive"),
        ]
        for phrase, expected_name in cases:
            res = route_command(phrase)
            self.assertIsNotNone(res, msg=f"Failed to route: {phrase}")
            self.assertEqual(res["tool"], "open_folder", msg=f"Wrong tool for: {phrase}")
            self.assertEqual(res["args"]["name"], expected_name, msg=f"Wrong arg for: {phrase}")

    def test_open_folder_explicit_path_drive_and_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_dir = root / "Docs" / "College Notes"
            target_dir.mkdir(parents=True)
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)

            # Explicit path
            msg = agent.tools._open_folder({"name": str(target_dir)}, search_roots=[root])
            self.assertIn("Opening folder: College Notes", msg)
            self.assertIn(str(target_dir), msg)

            # Fuzzy subfolder search
            msg2 = agent.tools._open_folder({"name": "college"}, search_roots=[root])
            self.assertIn("Opening folder: College Notes", msg2)

            # Drive resolution (English & Sinhala)
            self.assertEqual(agent.tools._resolve_drive_letter("d drive"), "D")
            self.assertEqual(agent.tools._resolve_drive_letter("ඩී drive"), "D")
            self.assertEqual(agent.tools._resolve_drive_letter("C:"), "C")

            # Non-matching folder
            msg3 = agent.tools._open_folder({"name": "nonexistent_xyz_123"}, search_roots=[root])
            self.assertIn("Couldn't find a folder", msg3)


class TestCloseFolderAndApp(unittest.TestCase):
    def test_close_folder_and_app_routing(self):
        folder_cases = [
            ("close downloads", "downloads"),
            ("close video folder", "video"),
            ("close folder Projects", "Projects"),
            ("close d drive", "d drive"),
            ("close all folders", ""),
            ("close file explorer", ""),
            ("downloads folder eka wahanna", "downloads"),
            ("movies folder eka close karanna", "movies"),
            ("d drive eka wahanna", "d drive"),
            ("ඩවුන්ලෝඩ්ස් වහන්න", "ඩවුන්ලෝඩ්ස්"),
            ("ෆිල්ම් ෆෝල්ඩරේ ක්ලෝස් කරන්න", "ෆිල්ම්"),
            ("ඩී ඩ්‍රයිව් එක වහන්න", "ඩී drive"),
            ("ෆෝල්ඩර් වහන්න", ""),
        ]
        for phrase, expected in folder_cases:
            res = route_command(phrase)
            self.assertIsNotNone(res, msg=f"Failed to route: {phrase}")
            self.assertEqual(res["tool"], "close_folder", msg=f"Wrong tool for: {phrase}")
            self.assertEqual(res["args"]["name"], expected, msg=f"Wrong arg for: {phrase}")

        app_cases = [
            ("close chrome", "chrome"),
            ("chrome close karanna", "chrome"),
            ("kmplayer wahanna", "kmplayer"),
            ("km player eka wahanna", "km player"),
            ("ක්‍රෝම් ක්ලෝස් කරන්න", "chrome"),
            ("නෝට්පෑඩ් වහන්න", "notepad"),
            ("කේඑම් ප්ලේයර් වහන්න", "kmplayer"),
            ("කේඑම් ප්ලේයර් එක වහන්න", "kmplayer"),
        ]
        for phrase, expected in app_cases:
            res = route_command(phrase)
            self.assertIsNotNone(res, msg=f"Failed to route: {phrase}")
            self.assertEqual(res["tool"], "close_app", msg=f"Wrong tool for: {phrase}")
            self.assertEqual(res["args"]["name"], expected, msg=f"Wrong arg for: {phrase}")

    def test_close_app_explorer_redirects_to_close_folder_never_taskkills_explorer(self):
        import agent.tools as tools_mod

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            mock_res = MagicMock(returncode=0, stdout="2\n", stderr="")
            with patch.object(tools_mod, "IS_WINDOWS", True), patch.object(
                tools_mod.subprocess, "run", return_value=mock_res
            ) as mock_run:
                msg = agent.tools._close_app({"name": "explorer"})
                self.assertIn("Closed 2 open folder window(s).", msg)
                cmd = mock_run.call_args[0][0]
                self.assertEqual(cmd[0], "powershell")
                self.assertNotIn("taskkill", cmd)

    def test_close_folder_passes_query_via_env_var(self):
        import agent.tools as tools_mod

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            mock_res = MagicMock(returncode=0, stdout="1\n", stderr="")
            with patch.object(tools_mod, "IS_WINDOWS", True), patch.object(
                tools_mod.subprocess, "run", return_value=mock_res
            ) as mock_run:
                msg = agent.tools._close_folder({"name": "ඩවුන්ලෝඩ්ස්"})
                self.assertIn("Closed 1 folder window(s)", msg)
                passed_env = mock_run.call_args.kwargs["env"]
                self.assertEqual(passed_env["AGENT_CLOSE_FOLDER_QUERY"], "Downloads")

    def test_close_app_kmplayer_tries_both_exe_names(self):
        import agent.tools as tools_mod

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            side_effects = [
                MagicMock(returncode=128, stdout="", stderr="not found"),
                MagicMock(returncode=0, stdout="SUCCESS", stderr=""),
            ]
            with patch.object(tools_mod, "IS_WINDOWS", True), patch.object(
                tools_mod.subprocess, "run", side_effect=side_effects
            ) as mock_run:
                msg = agent.tools._close_app({"name": "kmplayer"})
                self.assertEqual(msg, "Closed kmplayer.")
                self.assertEqual(mock_run.call_count, 2)
                self.assertEqual(mock_run.call_args_list[0][0][0], ["taskkill", "/IM", "KMPlayer64.exe", "/F"])
                self.assertEqual(mock_run.call_args_list[1][0][0], ["taskkill", "/IM", "KMPlayer.exe", "/F"])


class TestMoviePlaybackControls(unittest.TestCase):
    def test_seek_and_play_pause_routing_english_singlish_sinhala(self):
        cases = [
            ("forward 10", "seek_forward", 10),
            ("forward 10s", "seek_forward", 10),
            ("skip forward", "seek_forward", 10),
            ("forward 20s", "seek_forward", 20),
            ("back 10", "seek_backward", 10),
            ("rewind 10s", "seek_backward", 10),
            ("10s issarahata ganna", "seek_forward", 10),
            ("passata ganna", "seek_backward", 10),
            ("තත්පර 10ක් ඉස්සරහට", "seek_forward", 10),
            ("පස්සට ගන්න", "seek_backward", 10),
            ("ඉස්සරහට ගන්න", "seek_forward", 10),
        ]
        for phrase, tool, secs in cases:
            res = route_command(phrase)
            self.assertIsNotNone(res, msg=f"Failed to route: {phrase}")
            self.assertEqual(res["tool"], tool, msg=f"Wrong tool for: {phrase}")
            self.assertEqual(res["args"]["seconds"], secs, msg=f"Wrong seconds for: {phrase}")

        self.assertEqual(route_command("play")["tool"], "resume_music")
        self.assertEqual(route_command("ප්ලේ කරන්න")["tool"], "resume_music")
        self.assertEqual(route_command("pause")["tool"], "pause_music")
        self.assertEqual(route_command("පෝස් කරන්න")["tool"], "pause_music")

    def test_seek_and_pause_focus_kmplayer_and_send_keys(self):
        import agent.tools as tools_mod

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(agent_mode="offline", music_dir=tmp)
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            with patch.object(tools_mod, "IS_WINDOWS", True), patch.object(
                tools_mod, "_focus_video_player_window", return_value="KMPlayer"
            ), patch.object(tools_mod, "_press_vk_windows") as mock_key:
                msg_f = agent.tools._seek_forward({"seconds": 10})
                self.assertIn("Forward ~10s", msg_f)
                mock_key.assert_called_with(tools_mod.VK_RIGHT, times=2, gap_sec=0.05)

                msg_b = agent.tools._seek_backward({"seconds": 10})
                self.assertIn("Back ~10s", msg_b)
                mock_key.assert_called_with(tools_mod.VK_LEFT, times=2, gap_sec=0.05)

                msg_p = agent.tools._pause_media()
                self.assertIn("Paused/Toggled KMPlayer", msg_p)
                mock_key.assert_called_with(tools_mod.VK_SPACE, times=1)

                msg_r = agent.tools._resume_media()
                self.assertIn("Playing/Toggled KMPlayer", msg_r)
                mock_key.assert_called_with(tools_mod.VK_SPACE, times=1)

    def test_telegram_keyboard_has_seek_play_pause_buttons(self):
        from agent.telegram_bot import _remote_keyboard

        kb = _remote_keyboard(tts_enabled=True)
        callbacks = [btn["callback_data"] for row in kb["inline_keyboard"] for btn in row]
        self.assertIn("cmd:back 10", callbacks)
        self.assertIn("cmd:forward 10", callbacks)
        self.assertIn("cmd:resume", callbacks)
        self.assertIn("cmd:pause", callbacks)

    def test_persistent_bottom_remote_bar_and_button_dispatch(self):
        from agent.telegram_bot import TelegramBotRemote
        from agent.tools import NotesStore

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AgentConfig(
                agent_mode="offline",
                music_dir=tmp,
                tts_enabled=False,
                telegram_bot_token="123:FAKE",
                telegram_allowed_user_id="111222",
            )
            agent = HybridAgent(config=cfg, internet_checker=lambda: False)
            agent.tools.notes = NotesStore(Path(tmp) / "notes.json")
            bot = TelegramBotRemote(agent=agent, token="123:FAKE", allowed_user_id="111222")
            sent = []
            bot._send_message = lambda chat_id, text, reply_markup=None: sent.append((chat_id, text, reply_markup))

            # /start pins the persistent bottom Reply Keyboard
            bot._handle_update({"message": {"chat": {"id": 42}, "from": {"id": 111222}, "text": "/start"}})
            self.assertEqual(len(sent), 1)
            markup = sent[-1][2]
            self.assertTrue(markup.get("is_persistent"))
            self.assertTrue(markup.get("resize_keyboard"))
            labels = [btn["text"] for row in markup["keyboard"] for btn in row]
            for expected in ("⏪ -10s", "⏩ +10s", "▶ Play", "⏸ Pause", "🔊 Vol +", "🔉 Vol -", "🔇 Mute", "⚙ Menu"):
                self.assertIn(expected, labels)

            # Tapping bottom bar button runs mapped command
            with patch.object(agent, "process", wraps=agent.process) as mock_proc:
                bot._handle_update({"message": {"chat": {"id": 42}, "from": {"id": 111222}, "text": "⏩ +10s"}})
                mock_proc.assert_called_once_with("forward 10")

            # Tapping ⚙ Menu opens inline mode/voice keyboard
            bot._handle_update({"message": {"chat": {"id": 42}, "from": {"id": 111222}, "text": "⚙ Menu"}})
            self.assertIn("inline_keyboard", sent[-1][2])

            # /hide removes persistent bottom keyboard
            bot._handle_update({"message": {"chat": {"id": 42}, "from": {"id": 111222}, "text": "/hide"}})
            self.assertTrue(sent[-1][2].get("remove_keyboard"))


if __name__ == "__main__":
    unittest.main()
