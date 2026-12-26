"""Windows PC tools: apps, local music player, volume, system controls, notes, web, email."""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from agent.email_service import EmailService
from agent.movies import list_movies as _search_list_movies, play_movie as _search_play_movie
from config import DATA_DIR, AgentConfig

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

try:
    import pygame
except ImportError:  # pragma: no cover
    pygame = None

try:
    from PIL import ImageGrab
except ImportError:  # pragma: no cover
    ImageGrab = None


IS_WINDOWS = sys.platform == "win32"

ONLINE_ONLY_TOOLS: Set[str] = {
    "open_website",
    "web_search",
    "play_youtube",
    "send_email",
    "read_emails",
}

CONFIRMATION_TOOLS: Set[str] = {
    "send_email",
    "shutdown_pc",
    "restart_pc",
    "close_app",
    "delete_note",
}

WINDOWS_APPS: Dict[str, Tuple[str, str]] = {
    "chrome": ("chrome.exe", "Google Chrome"),
    "google chrome": ("chrome.exe", "Google Chrome"),
    "edge": ("msedge.exe", "Microsoft Edge"),
    "microsoft edge": ("msedge.exe", "Microsoft Edge"),
    "firefox": ("firefox.exe", "Firefox"),
    "brave": ("brave.exe", "Brave"),
    "notepad": ("notepad.exe", "Notepad"),
    "calculator": ("calc.exe", "Calculator"),
    "calc": ("calc.exe", "Calculator"),
    "explorer": ("explorer.exe", "File Explorer"),
    "file explorer": ("explorer.exe", "File Explorer"),
    "files": ("explorer.exe", "File Explorer"),
    "paint": ("mspaint.exe", "Paint"),
    "cmd": ("cmd.exe", "Command Prompt"),
    "command prompt": ("cmd.exe", "Command Prompt"),
    "terminal": ("wt.exe", "Windows Terminal"),
    "powershell": ("powershell.exe", "PowerShell"),
    "task manager": ("taskmgr.exe", "Task Manager"),
    "control panel": ("control.exe", "Control Panel"),
    "settings": ("ms-settings:", "Windows Settings"),
    "vscode": ("code", "VS Code"),
    "vs code": ("code", "VS Code"),
    "code": ("code", "VS Code"),
    "visual studio code": ("code", "VS Code"),
    "word": ("winword.exe", "Microsoft Word"),
    "excel": ("excel.exe", "Microsoft Excel"),
    "powerpoint": ("powerpnt.exe", "PowerPoint"),
    "spotify": ("spotify:", "Spotify"),
    "whatsapp": ("whatsapp:", "WhatsApp"),
    "vlc": ("vlc.exe", "VLC Media Player"),
    "kmplayer": ("KMPlayer64.exe", "KMPlayer"),
    "km player": ("KMPlayer64.exe", "KMPlayer"),
    "discord": ("discord:", "Discord"),
    "telegram": ("tg:", "Telegram"),
    "snipping tool": ("snippingtool.exe", "Snipping Tool"),
}

PROCESS_ALIASES: Dict[str, str] = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "brave": "brave.exe",
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "calc": "CalculatorApp.exe",
    "paint": "mspaint.exe",
    "vscode": "Code.exe",
    "vs code": "Code.exe",
    "code": "Code.exe",
    "spotify": "Spotify.exe",
    "vlc": "vlc.exe",
    "discord": "Discord.exe",
    "telegram": "Telegram.exe",
    "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE",
}

AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}

VK_SPACE = 0x20
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

VIDEO_PLAYER_EXES: Tuple[str, ...] = (
    "kmplayer64.exe",
    "kmplayer.exe",
    "potplayermini64.exe",
    "potplayermini.exe",
    "vlc.exe",
    "wmplayer.exe",
)
VIDEO_PLAYER_TITLES: Tuple[str, ...] = (
    "kmplayer",
    "potplayer",
    "vlc media player",
    "windows media player",
)


def _press_vk_windows(vk_code: int, times: int = 1, gap_sec: float = 0.0) -> None:
    if not IS_WINDOWS:
        raise RuntimeError("Keyboard control is available on Windows.")
    import time as _time

    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    count = max(1, times)
    for i in range(count):
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
        if gap_sec > 0 and i < count - 1:
            _time.sleep(gap_sec)


def _focus_video_player_window() -> Optional[str]:
    """Find and focus an open video player window (KMPlayer/VLC/PotPlayer/WMP). Returns label if focused."""
    if not IS_WINDOWS:
        return None
    import time as _time
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: List[Tuple[int, int, str]] = []  # (priority, hwnd, label)

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _proc_name(hwnd: int) -> str:
        if psutil is None:
            return ""
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        try:
            return (psutil.Process(pid.value).name() or "").lower()
        except Exception:
            return ""

    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = (buf.value or "").strip()
        if not title:
            return True
        t_low = title.lower()
        p_low = _proc_name(hwnd)
        if p_low in VIDEO_PLAYER_EXES:
            label = "KMPlayer" if "kmplayer" in p_low else p_low.replace(".exe", "")
            found.append((0, int(hwnd), label))
            return True
        for kw in VIDEO_PLAYER_TITLES:
            if kw in t_low:
                label = "KMPlayer" if "kmplayer" in kw else kw.title()
                found.append((1, int(hwnd), label))
                break
        return True

    user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
    if not found:
        return None

    found.sort(key=lambda item: item[0])
    _, hwnd, label = found[0]

    # Restore if minimized (SW_RESTORE = 9)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)

    fg_hwnd = user32.GetForegroundWindow()
    cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    attached = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
    _time.sleep(0.08)
    return label


class MusicPlayer:
    """Offline local music player backed by pygame.mixer with OS fallback."""

    def __init__(self, music_dir: str) -> None:
        self.music_dir = music_dir
        self.playlist: List[Path] = []
        self.current_index: int = -1
        self.paused: bool = False
        self._mixer_ready: bool = False

    def set_directory(self, music_dir: str) -> None:
        self.music_dir = music_dir
        self.playlist = []
        self.current_index = -1

    def _ensure_mixer(self) -> bool:
        if pygame is None:
            return False
        if not self._mixer_ready:
            try:
                pygame.mixer.init()
                self._mixer_ready = True
            except Exception:
                return False
        return True

    def scan_tracks(self) -> List[Path]:
        folder = Path(self.music_dir).expanduser()
        if not folder.exists() or not folder.is_dir():
            return []
        tracks: List[Path] = []
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS:
                tracks.append(p)
        self.playlist = tracks
        return tracks

    def list_tracks(self, limit: int = 15) -> str:
        tracks = self.scan_tracks()
        if not tracks:
            return f"No music files found in {self.music_dir}. Drop MP3/WAV files there or change Music Folder in Settings."
        shown = tracks[:limit]
        lines = [f"Music library ({len(tracks)} tracks in {self.music_dir}):"]
        for i, t in enumerate(shown, 1):
            lines.append(f"{i}. {t.stem}")
        if len(tracks) > limit:
            lines.append(f"...and {len(tracks) - limit} more.")
        return "\n".join(lines)

    def _play_index(self, idx: int) -> str:
        if not self.playlist:
            self.scan_tracks()
        if not self.playlist:
            return f"No music files found in {self.music_dir}. Add MP3/WAV files or update Music Folder in Settings."
        idx = idx % len(self.playlist)
        track = self.playlist[idx]
        self.current_index = idx
        self.paused = False

        if self._ensure_mixer():
            try:
                pygame.mixer.music.load(str(track))
                pygame.mixer.music.play()
                return f"Playing: {track.stem}"
            except Exception as exc:
                if IS_WINDOWS:
                    os.startfile(str(track))  # type: ignore[attr-defined]
                    return f"Opened in default player: {track.stem}"
                return f"Couldn't play '{track.name}': {exc}"
        elif IS_WINDOWS:
            os.startfile(str(track))  # type: ignore[attr-defined]
            return f"Opened in default player: {track.stem}"
        return f"Selected track: {track.stem} (install pygame for built-in playback)."

    def play(self, query: str = "") -> str:
        tracks = self.scan_tracks()
        if not tracks:
            return f"No music files found in {self.music_dir}. Add some MP3/WAV files or change the folder in Settings."
        q = (query or "").strip().lower()
        if not q:
            return self._play_index(0 if self.current_index < 0 else self.current_index)
        for i, track in enumerate(tracks):
            if q in track.stem.lower() or q in track.name.lower():
                return self._play_index(i)
        return f"No local song matched '{query}'. Try 'list music' to see available tracks."

    def pause(self) -> str:
        if self._mixer_ready and pygame is not None:
            pygame.mixer.music.pause()
            self.paused = True
            return "Music paused."
        return "No built-in music is currently playing."

    def resume(self) -> str:
        if self._mixer_ready and pygame is not None:
            pygame.mixer.music.unpause()
            self.paused = False
            return "Music resumed."
        return "Nothing paused to resume."

    def stop(self) -> str:
        if self._mixer_ready and pygame is not None:
            pygame.mixer.music.stop()
            self.paused = False
            return "Music stopped."
        return "Music is already stopped."

    def next_track(self) -> str:
        return self._play_index(self.current_index + 1)

    def previous_track(self) -> str:
        return self._play_index(self.current_index - 1)


class NotesStore:
    """Simple local JSON notes storage (100% offline)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (DATA_DIR / "notes.json")

    def _load(self) -> List[Dict[str, str]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save(self, notes: List[Dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")

    def add(self, text: str) -> str:
        clean = (text or "").strip()
        if not clean:
            return "Note text cannot be empty."
        notes = self._load()
        notes.append(
            {
                "text": clean,
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
        )
        self._save(notes)
        return f"Saved note #{len(notes)}: {clean}"

    def list_notes(self) -> str:
        notes = self._load()
        if not notes:
            return "You don't have any notes yet. Try: 'note buy milk'"
        lines = ["Your notes:"]
        for i, n in enumerate(notes, 1):
            lines.append(f"{i}. {n.get('text', '')} ({n.get('created_at', '')})")
        return "\n".join(lines)

    def delete(self, index: int) -> str:
        notes = self._load()
        if index < 1 or index > len(notes):
            return f"Note #{index} doesn't exist. You have {len(notes)} notes."
        removed = notes.pop(index - 1)
        self._save(notes)
        return f"Deleted note #{index}: {removed.get('text', '')}"


class ToolExecutor:
    """Executes safe, modular local & online actions for the AI Agent."""

    def __init__(
        self,
        config: AgentConfig,
        email_service: EmailService,
        music_player: MusicPlayer,
        notes_store: NotesStore,
        on_set_mode: Optional[Callable[[str], str]] = None,
        on_get_status: Optional[Callable[[], str]] = None,
    ) -> None:
        self.config = config
        self.email = email_service
        self.music = music_player
        self.notes = notes_store
        self.on_set_mode = on_set_mode
        self.on_get_status = on_get_status

    def describe_confirmation(self, tool: str, args: Dict[str, Any]) -> str:
        if tool == "send_email":
            return (
                "Send this email?\n"
                f"To: {args.get('to', '')}\n"
                f"Subject: {args.get('subject', '')}\n"
                f"Body: {args.get('body', '')}"
            )
        if tool == "shutdown_pc":
            return "Are you sure you want to shut down your PC in 10 seconds?"
        if tool == "restart_pc":
            return "Are you sure you want to restart your PC in 10 seconds?"
        if tool == "close_app":
            return f"Close '{args.get('name', '')}'? Unsaved work inside it may be lost."
        if tool == "delete_note":
            return f"Delete note #{args.get('index', '')}?"
        return f"Confirm action '{tool}' with {args}?"

    def execute(self, tool: str, args: Dict[str, Any]) -> str:
        handlers: Dict[str, Callable[[Dict[str, Any]], str]] = {
            "set_mode": self._set_mode,
            "get_status": self._get_status,
            "get_time": lambda _a: f"It's {datetime.datetime.now().strftime('%I:%M %p')}.",
            "get_date": lambda _a: f"Today is {datetime.datetime.now().strftime('%A, %B %d, %Y')}.",
            "open_app": self._open_app,
            "open_folder": self._open_folder,
            "close_app": self._close_app,
            "close_folder": self._close_folder,
            "play_music": lambda a: self.music.play(str(a.get("query", ""))),
            "pause_music": lambda _a: self._pause_media(),
            "resume_music": lambda _a: self._resume_media(),
            "stop_music": lambda _a: self.music.stop(),
            "next_music": lambda _a: self.music.next_track(),
            "previous_music": lambda _a: self.music.previous_track(),
            "list_music": lambda _a: self.music.list_tracks(),
            "play_movie": lambda a: self._play_movie(a),
            "play_media": lambda a: self._play_media(a),
            "list_movies": lambda a: self._list_movies(a),
            "seek_forward": self._seek_forward,
            "seek_backward": self._seek_backward,
            "volume_up": self._volume_up,
            "volume_down": self._volume_down,
            "volume_mute": lambda _a: self._volume_mute(),
            "system_info": lambda _a: self._system_info(),
            "take_screenshot": lambda _a: self._take_screenshot(),
            "lock_pc": lambda _a: self._lock_pc(),
            "shutdown_pc": lambda _a: self._shutdown_pc(),
            "restart_pc": lambda _a: self._restart_pc(),
            "cancel_shutdown": lambda _a: self._cancel_shutdown(),
            "add_note": lambda a: self.notes.add(str(a.get("text", ""))),
            "list_notes": lambda _a: self.notes.list_notes(),
            "delete_note": self._delete_note,
            "open_website": self._open_website,
            "web_search": self._web_search,
            "play_youtube": self._play_youtube,
            "send_email": self._send_email,
            "read_emails": self._read_emails,
            "show_help": lambda _a: self._show_help(),
        }
        fn = handlers.get(tool)
        if fn is None:
            return f"Unknown action: '{tool}'."
        return fn(args)

    def _set_mode(self, args: Dict[str, Any]) -> str:
        mode = str(args.get("mode", "auto")).lower()
        if self.on_set_mode:
            return self.on_set_mode(mode)
        return f"Mode set to {mode}."

    def _get_status(self, _args: Dict[str, Any]) -> str:
        if self.on_get_status:
            return self.on_get_status()
        return f"Configured mode: {self.config.agent_mode}."

    def _find_start_menu_shortcut(self, app_name: str) -> Optional[Path]:
        if not IS_WINDOWS:
            return None
        query = app_name.lower().strip()
        roots = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        for root in roots:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                if query in lnk.stem.lower():
                    return lnk
        return None

    def _open_app(self, args: Dict[str, Any]) -> str:
        name = str(args.get("name", "")).strip()
        if not name:
            return "Tell me which app you want to open."
        key = name.lower()

        if not IS_WINDOWS:
            return f"[Preview on non-Windows] Would open app: {name}"

        if key in WINDOWS_APPS:
            target, label = WINDOWS_APPS[key]
            try:
                if target.endswith(":"):
                    os.startfile(target)  # type: ignore[attr-defined]
                else:
                    resolved = shutil.which(target) or target
                    if resolved == target and target.lower().endswith(".exe"):
                        os.startfile(target)  # type: ignore[attr-defined]
                    else:
                        subprocess.Popen([resolved])
                return f"Opening {label}."
            except OSError:
                pass

        exe = shutil.which(key) or shutil.which(f"{key}.exe")
        if exe:
            subprocess.Popen([exe])
            return f"Opening {name}."

        shortcut = self._find_start_menu_shortcut(key)
        if shortcut is not None:
            os.startfile(str(shortcut))  # type: ignore[attr-defined]
            return f"Opening {shortcut.stem}."

        return f"I couldn't find '{name}' on your PC. Try using its exact Start Menu name."

    def _resolve_drive_letter(self, query: str) -> Optional[str]:
        import re as _re

        q = query.strip().lower().rstrip("\\/")
        si_map = {"සී": "c", "ඩී": "d", "ඊ": "e", "එෆ්": "f", "ජී": "g"}
        m = _re.match(r"^(?:local\s+disk\s+)?([a-z])\s*:?$", q)
        if m:
            return m.group(1).upper()
        m = _re.match(r"^(?:local\s+disk\s+)?([a-z]|සී|ඩී|ඊ|එෆ්|ජී)\s+drive$", q)
        if m:
            tok = m.group(1)
            return si_map.get(tok, tok).upper()
        return None

    def _find_folder_on_pc(self, query: str, search_roots: Optional[List[Path]] = None) -> Optional[Path]:
        q_low = query.strip().lower()
        if not q_low:
            return None
        skip = {
            "$recycle.bin", "system volume information", "windows", "program files",
            "program files (x86)", "programdata", "appdata", "node_modules",
            ".venv", "venv", ".git", "__pycache__", "recovery", "perflogs",
        }
        roots_with_depth: List[Tuple[Path, int]] = []
        if search_roots is not None:
            roots_with_depth = [(r, 4) for r in search_roots if r.exists()]
        else:
            home = Path.home()
            for sub in ("Desktop", "Downloads", "Documents", "Pictures", "Videos", "Music"):
                p = home / sub
                if p.exists():
                    roots_with_depth.append((p, 4))
            if self.config.movies_dir:
                mp = Path(self.config.movies_dir).expanduser()
                if mp.exists():
                    roots_with_depth.append((mp, 3))
            if IS_WINDOWS:
                for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
                    drv = Path(f"{letter}:\\")
                    if drv.exists():
                        roots_with_depth.append((drv, 2 if letter == "C" else 3))

        best_match: Optional[Path] = None
        best_score = 0
        seen: Set[str] = set()

        def _walk(folder: Path, depth_left: int) -> None:
            nonlocal best_match, best_score
            if depth_left <= 0:
                return
            try:
                entries = list(os.scandir(folder))
            except (OSError, PermissionError):
                return
            for entry in entries:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                name_low = entry.name.lower()
                if name_low in skip or name_low.startswith("."):
                    continue
                full_key = os.path.normcase(entry.path)
                if full_key in seen:
                    continue
                seen.add(full_key)
                if name_low == q_low:
                    best_match = Path(entry.path)
                    best_score = 100
                    return
                if q_low in name_low:
                    score = 70 - min(20, len(name_low) - len(q_low))
                    if score > best_score:
                        best_score = score
                        best_match = Path(entry.path)
                if best_score < 100 and depth_left > 1:
                    _walk(Path(entry.path), depth_left - 1)
                    if best_score == 100:
                        return

        for root, max_depth in roots_with_depth:
            _walk(root, max_depth)
            if best_score == 100:
                break
        return best_match

    def _open_folder(self, args: Dict[str, Any], search_roots: Optional[List[Path]] = None) -> str:
        name = str(args.get("name", "")).strip().strip('"\'')
        if not name:
            return "Tell me which folder you want to open."
        key = name.lower()

        shell_targets = {
            "this pc": ("shell:MyComputerFolder", "This PC"),
            "my computer": ("shell:MyComputerFolder", "This PC"),
            "computer": ("shell:MyComputerFolder", "This PC"),
            "දිස් පීසී": ("shell:MyComputerFolder", "This PC"),
            "මයි කම්පියුටර්": ("shell:MyComputerFolder", "This PC"),
            "recycle bin": ("shell:RecycleBinFolder", "Recycle Bin"),
            "trash": ("shell:RecycleBinFolder", "Recycle Bin"),
        }
        if key in shell_targets:
            shell_uri, label = shell_targets[key]
            if not IS_WINDOWS:
                return f"[Preview on non-Windows] Would open folder: {label}"
            subprocess.Popen(["explorer.exe", shell_uri])
            return f"Opening {label}."

        target: Optional[Path] = None
        drive = self._resolve_drive_letter(name)
        if drive:
            cand = Path(f"{drive}:\\")
            if cand.exists() or not IS_WINDOWS:
                if not IS_WINDOWS:
                    return f"[Preview on non-Windows] Would open drive: {drive}:\\"
                target = cand
        else:
            home = Path.home()
            music_path = Path(self.config.music_dir).expanduser() if self.config.music_dir else (home / "Music")
            movies_default = home / "Downloads" / "Video"
            if self.config.movies_dir and Path(self.config.movies_dir).expanduser().exists():
                movies_path = Path(self.config.movies_dir).expanduser()
            elif movies_default.exists():
                movies_path = movies_default
            else:
                movies_path = home / "Videos"

            aliases: Dict[str, Path] = {
                "downloads": home / "Downloads",
                "download": home / "Downloads",
                "ඩවුන්ලෝඩ්": home / "Downloads",
                "ඩවුන්ලෝඩ්ස්": home / "Downloads",
                "desktop": home / "Desktop",
                "ඩෙස්ක්ටොප්": home / "Desktop",
                "documents": home / "Documents",
                "document": home / "Documents",
                "docs": home / "Documents",
                "ඩොකියුමන්ට්": home / "Documents",
                "ඩොකියුමන්ට්ස්": home / "Documents",
                "pictures": home / "Pictures",
                "picture": home / "Pictures",
                "photos": home / "Pictures",
                "photo": home / "Pictures",
                "images": home / "Pictures",
                "පික්චර්ස්": home / "Pictures",
                "ෆොටෝ": home / "Pictures",
                "පින්තූර": home / "Pictures",
                "videos": home / "Videos",
                "video": home / "Videos",
                "වීඩියෝ": home / "Videos",
                "movies": movies_path,
                "films": movies_path,
                "ෆිල්ම්": movies_path,
                "මූවීස්": movies_path,
                "music": music_path,
                "songs": music_path,
                "මියුසික්": music_path,
                "සින්දු": music_path,
                "home": home,
            }

            explicit = Path(name).expanduser()
            if explicit.is_absolute() and explicit.exists() and explicit.is_dir():
                target = explicit
            elif key in aliases and aliases[key].exists():
                target = aliases[key]
            elif key in aliases and not IS_WINDOWS:
                return f"[Preview on non-Windows] Would open folder: {aliases[key]}"
            else:
                target = self._find_folder_on_pc(name, search_roots=search_roots)

        if target is None:
            return f"Couldn't find a folder matching '{name}' on your PC."
        if not IS_WINDOWS:
            return f"Opening folder: {target.name or str(target)}\nPath: {target}"
        os.startfile(str(target))  # type: ignore[attr-defined]
        return f"Opening folder: {target.name or str(target)}\nPath: {target}"

    def _close_folder(self, args: Dict[str, Any]) -> str:
        """Safely close File Explorer folder window(s) via Shell.Application COM (never kills taskbar)."""
        name = str(args.get("name", "")).strip().strip('"\'')
        key = name.lower()
        close_all = key in {"", "all", "all folders", "folders", "explorer", "file explorer", "files"}

        # Resolve aliases / drive letters so e.g. "ඩවුන්ලෝඩ්ස්" -> "Downloads", "d drive" -> "D:\\"
        query_pattern = ""
        if not close_all:
            drive = self._resolve_drive_letter(name)
            if drive:
                query_pattern = f"{drive}:\\"
            else:
                alias_match = {
                    "downloads": "Downloads",
                    "download": "Downloads",
                    "ඩවුන්ලෝඩ්": "Downloads",
                    "ඩවුන්ලෝඩ්ස්": "Downloads",
                    "desktop": "Desktop",
                    "ඩෙස්ක්ටොප්": "Desktop",
                    "documents": "Documents",
                    "document": "Documents",
                    "docs": "Documents",
                    "ඩොකියුමන්ට්": "Documents",
                    "ඩොකියුමන්ට්ස්": "Documents",
                    "pictures": "Pictures",
                    "picture": "Pictures",
                    "photos": "Pictures",
                    "photo": "Pictures",
                    "images": "Pictures",
                    "පික්චර්ස්": "Pictures",
                    "ෆොටෝ": "Pictures",
                    "පින්තූර": "Pictures",
                    "videos": "Videos",
                    "video": "Videos",
                    "වීඩියෝ": "Videos",
                    "movies": "Video",
                    "films": "Video",
                    "ෆිල්ම්": "Video",
                    "මූවීස්": "Video",
                    "music": "Music",
                    "songs": "Music",
                    "මියුසික්": "Music",
                    "සින්දු": "Music",
                    "this pc": "This PC",
                    "my computer": "This PC",
                    "දිස් පීසී": "This PC",
                    "මයි කම්පියුටර්": "This PC",
                    "recycle bin": "Recycle Bin",
                    "trash": "Recycle Bin",
                }
                query_pattern = alias_match.get(key, name)
                if key in {"movies", "films", "ෆිල්ම්", "මූවීස්"} and self.config.movies_dir:
                    query_pattern = Path(self.config.movies_dir).name or query_pattern

        if not IS_WINDOWS:
            return (
                "[Preview on non-Windows] Would close all open folder windows."
                if close_all
                else f"[Preview on non-Windows] Would close folder window matching '{query_pattern}'."
            )

        ps_script = (
            "$s = New-Object -ComObject Shell.Application; "
            "$q = $env:AGENT_CLOSE_FOLDER_QUERY; "
            "$closed = 0; "
            "foreach ($w in @($s.Windows())) { "
            "  try { "
            "    if ($w.FullName -match 'explorer\\.exe$') { "
            "      $p = ''; $n = ''; "
            "      try { $p = [string]$w.Document.Folder.Self.Path } catch {} "
            "      try { $n = [string]$w.LocationName } catch {} "
            "      if ([string]::IsNullOrEmpty($q) -or $p -like ('*' + $q + '*') -or $n -like ('*' + $q + '*')) { "
            "        $w.Quit(); $closed++ "
            "      } "
            "    } "
            "  } catch {} "
            "} "
            "Write-Output $closed"
        )
        env = os.environ.copy()
        env["AGENT_CLOSE_FOLDER_QUERY"] = "" if close_all else query_pattern
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            env=env,
        )
        if res.returncode != 0:
            return f"Couldn't close folder window: {(res.stderr or '').strip() or 'PowerShell error'}"
        try:
            count = int((res.stdout or "0").strip().splitlines()[-1])
        except (ValueError, IndexError):
            count = 0
        if count <= 0:
            return (
                "No open folder windows were found."
                if close_all
                else f"No open folder window matched '{name}'."
            )
        if close_all:
            return f"Closed {count} open folder window(s)."
        return f"Closed {count} folder window(s) matching '{name}'."

    def _close_app(self, args: Dict[str, Any]) -> str:
        name = str(args.get("name", "")).strip()
        if not name:
            return "Tell me which app to close."
        low = name.lower()
        # Never kill explorer.exe (desktop/taskbar); safely close open folder windows instead.
        if low in {"explorer", "file explorer", "files", "explorer.exe"}:
            return self._close_folder({"name": ""})
        if not IS_WINDOWS:
            return f"[Preview on non-Windows] Would close app: {name}"

        multi_aliases: Dict[str, List[str]] = {
            "kmplayer": ["KMPlayer64.exe", "KMPlayer.exe"],
            "km player": ["KMPlayer64.exe", "KMPlayer.exe"],
            "whatsapp": ["WhatsApp.exe", "WhatsApp.Root.exe"],
            "cmd": ["cmd.exe"],
            "command prompt": ["cmd.exe"],
            "terminal": ["WindowsTerminal.exe"],
            "powershell": ["powershell.exe", "pwsh.exe"],
            "task manager": ["Taskmgr.exe"],
            "snipping tool": ["SnippingTool.exe", "ScreenClippingHost.exe"],
            "powerpoint": ["POWERPNT.EXE"],
            "calculator": ["CalculatorApp.exe", "calc.exe"],
            "calc": ["CalculatorApp.exe", "calc.exe"],
        }
        if low in multi_aliases:
            candidates = multi_aliases[low]
        elif low in PROCESS_ALIASES:
            candidates = [PROCESS_ALIASES[low]]
        else:
            candidates = [f"{name}.exe" if not low.endswith(".exe") else name]

        closed_any = False
        for proc in candidates:
            res = subprocess.run(["taskkill", "/IM", proc, "/F"], capture_output=True, text=True)
            if res.returncode == 0:
                closed_any = True
        if closed_any:
            return f"Closed {name}."
        return f"Couldn't close '{name}' (it may not be running)."

    def _is_local_music_playing(self) -> bool:
        if not (self.music._mixer_ready and pygame is not None):
            return False
        try:
            return bool(pygame.mixer.music.get_busy())
        except Exception:
            return False

    def _pause_media(self) -> str:
        if self._is_local_music_playing():
            return self.music.pause()
        if IS_WINDOWS:
            player = _focus_video_player_window()
            if player:
                _press_vk_windows(VK_SPACE, times=1)
                return f"Paused/Toggled {player}."
        return self.music.pause()

    def _resume_media(self) -> str:
        if self.music.paused:
            return self.music.resume()
        if IS_WINDOWS:
            player = _focus_video_player_window()
            if player:
                _press_vk_windows(VK_SPACE, times=1)
                return f"Playing/Toggled {player}."
        return self.music.resume()

    def _seek_media(self, args: Dict[str, Any], forward: bool) -> str:
        try:
            seconds = int(args.get("seconds", 10))
        except (TypeError, ValueError):
            seconds = 10
        seconds = max(5, min(seconds, 120))
        taps = max(1, min(round(seconds / 5), 24))
        approx_secs = taps * 5
        direction = "Forward" if forward else "Back"
        if not IS_WINDOWS:
            return f"[Preview on non-Windows] Would seek {direction.lower()} ~{approx_secs}s in player."
        player = _focus_video_player_window()
        if not player:
            return "No open movie player (KMPlayer/VLC) found."
        vk = VK_RIGHT if forward else VK_LEFT
        _press_vk_windows(vk, times=taps, gap_sec=0.05)
        return f"{direction} ~{approx_secs}s in {player}."

    def _seek_forward(self, args: Dict[str, Any]) -> str:
        return self._seek_media(args, forward=True)

    def _seek_backward(self, args: Dict[str, Any]) -> str:
        return self._seek_media(args, forward=False)

    def _volume_up(self, args: Dict[str, Any]) -> str:
        steps = max(1, min(int(args.get("steps", 5)), 20))
        if not IS_WINDOWS:
            return f"[Preview on non-Windows] Would turn volume up ({steps} steps)."
        _press_vk_windows(VK_VOLUME_UP, times=steps)
        return "Volume turned up."

    def _volume_down(self, args: Dict[str, Any]) -> str:
        steps = max(1, min(int(args.get("steps", 5)), 20))
        if not IS_WINDOWS:
            return f"[Preview on non-Windows] Would turn volume down ({steps} steps)."
        _press_vk_windows(VK_VOLUME_DOWN, times=steps)
        return "Volume turned down."

    def _volume_mute(self) -> str:
        if not IS_WINDOWS:
            return "[Preview on non-Windows] Would toggle mute."
        _press_vk_windows(VK_VOLUME_MUTE, times=1)
        return "Toggled volume mute."

    def _system_info(self) -> str:
        if psutil is None:
            return "Install psutil to check CPU, RAM, and battery stats."
        cpu = psutil.cpu_percent(interval=0.3)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage(str(Path.home().anchor or "/"))
        parts = [
            f"CPU: {cpu:.0f}%",
            f"RAM: {ram.percent:.0f}% ({ram.used / (1024**3):.1f} / {ram.total / (1024**3):.1f} GB)",
            f"Disk: {disk.percent:.0f}% used",
        ]
        try:
            batt = psutil.sensors_battery()
            if batt is not None:
                state = "charging" if batt.power_plugged else "on battery"
                parts.append(f"Battery: {batt.percent:.0f}% ({state})")
        except Exception:
            pass
        return " | ".join(parts)

    def _take_screenshot(self) -> str:
        if ImageGrab is None:
            return "Install Pillow to take screenshots."
        out_dir = Path.home() / "Pictures" / "AgentScreenshots"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = f"screenshot_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        out_path = out_dir / fname
        img = ImageGrab.grab()
        img.save(out_path)
        return f"Screenshot saved to {out_path}"

    def _lock_pc(self) -> str:
        if not IS_WINDOWS:
            return "[Preview on non-Windows] Would lock PC."
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
        return "PC locked."

    def _shutdown_pc(self) -> str:
        if not IS_WINDOWS:
            return "[Preview on non-Windows] Would schedule shutdown in 10s."
        subprocess.Popen(["shutdown", "/s", "/t", "10"])
        return "Shutting down in 10 seconds. Say 'cancel shutdown' to abort."

    def _restart_pc(self) -> str:
        if not IS_WINDOWS:
            return "[Preview on non-Windows] Would schedule restart in 10s."
        subprocess.Popen(["shutdown", "/r", "/t", "10"])
        return "Restarting in 10 seconds. Say 'cancel shutdown' to abort."

    def _cancel_shutdown(self) -> str:
        if not IS_WINDOWS:
            return "[Preview on non-Windows] Would cancel shutdown."
        res = subprocess.run(["shutdown", "/a"], capture_output=True, text=True)
        return "Shutdown cancelled." if res.returncode == 0 else "No shutdown was scheduled."

    def _delete_note(self, args: Dict[str, Any]) -> str:
        try:
            idx = int(args.get("index", 0))
        except (TypeError, ValueError):
            return "Please provide a valid note number."
        return self.notes.delete(idx)

    def _open_website(self, args: Dict[str, Any]) -> str:
        url = str(args.get("url", "")).strip()
        if not url:
            return "Tell me which website to open."
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        webbrowser.open(url)
        return f"Opening {url}"

    def _web_search(self, args: Dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "Tell me what to search for."
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
        webbrowser.open(url)
        return f"Searching Google for '{query}'."

    def _play_youtube(self, args: Dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            webbrowser.open("https://www.youtube.com")
            return "Opening YouTube."
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
        webbrowser.open(url)
        return f"Opening YouTube search for '{query}'."

    def _send_email(self, args: Dict[str, Any]) -> str:
        return self.email.send_email(
            to=str(args.get("to", "")),
            subject=str(args.get("subject", "Message from AI Agent")),
            body=str(args.get("body", "")),
        )

    def _read_emails(self, args: Dict[str, Any]) -> str:
        limit = args.get("limit", 5)
        try:
            limit_int = int(limit)
        except (TypeError, ValueError):
            limit_int = 5
        return self.email.read_unread(limit=limit_int)

    def _play_movie(self, args: Dict[str, Any]) -> str:
        return _search_play_movie(
            query=str(args.get("query", "")),
            movies_dir=self.config.movies_dir,
            kmplayer_path=self.config.kmplayer_path,
        )

    def _play_media(self, args: Dict[str, Any]) -> str:
        """Smart 'play <title>': check local songs first, then search movies anywhere for KMPlayer."""
        query = str(args.get("query", "")).strip()
        if not query:
            return self.music.play("")
        q_low = query.lower()
        tracks = self.music.scan_tracks()
        for i, track in enumerate(tracks):
            if q_low in track.stem.lower() or q_low in track.name.lower():
                return self.music._play_index(i)
        movie_res = _search_play_movie(
            query=query,
            movies_dir=self.config.movies_dir,
            kmplayer_path=self.config.kmplayer_path,
        )
        if movie_res.startswith("Couldn't find a movie matching"):
            return (
                f"Couldn't find a song or movie matching '{query}' on your PC. "
                "Try a shorter word from the filename, or check Music/Movies Folder in Settings."
            )
        return movie_res

    def _list_movies(self, args: Dict[str, Any]) -> str:
        return _search_list_movies(
            query=str(args.get("query", "")),
            movies_dir=self.config.movies_dir,
        )

    def _show_help(self) -> str:
        return (
            "Here's what I can do:\n"
            "• Mode: 'go offline' / 'go online' / 'auto mode' / 'status'\n"
            "• Apps (Offline): 'open chrome', 'open notepad', 'open vscode', 'close notepad'\n"
            "• Folders / Drives (Offline): 'open downloads', 'open desktop', 'open d drive', 'open folder <name>', 'ඩවුන්ලෝඩ්ස් ඔපන් කරන්න'\n"
            "• Music (Offline): 'play music', 'play <song>', 'pause', 'resume', 'next', 'stop', 'list music'\n"
            "• Movies / KMPlayer (Offline): 'play movie <name>', '<name> film eka danna', '<name> ෆිල්ම් එක දාන්න', 'list movies'\n"
            "• System (Offline): 'volume up/down/mute', 'ram/battery', 'screenshot', 'lock pc', 'shutdown', 'restart'\n"
            "• Notes (Offline): 'note buy milk', 'list notes'\n"
            "• Web & Email (Online): 'search <query>', 'youtube <song>', 'check emails', "
            "'send email to user@example.com subject Hello body Hi!'\n"
            "• Plus ask me any question — Gemini answers online, Ollama answers offline!"
        )
