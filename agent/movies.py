"""Find movie/video files anywhere on the PC and play them with KMPlayer."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Set, Tuple

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

IS_WINDOWS = sys.platform == "win32"

VIDEO_EXTENSIONS: Set[str] = {
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".wmv",
    ".flv",
    ".webm",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".ts",
    ".vob",
}

# Lowercase folder names skipped during full-drive scans for speed and safety
SKIP_DIRS: Set[str] = {
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "$recycle.bin",
    "system volume information",
    "appdata",
    ".venv",
    "venv",
    ".git",
    "node_modules",
    "__pycache__",
    "recovery",
    "perflogs",
    "windowsapps",
    "winsxs",
    "msocache",
    "$windows.~bt",
    "$windows.~ws",
}

KMPLAYER_CANDIDATES: Sequence[str] = (
    r"C:\KMPlayer\KMPlayer64.exe",
    r"C:\KMPlayer\KMPlayer.exe",
    r"C:\Program Files\KMPlayer 64X\KMPlayer64.exe",
    r"C:\Program Files\KMPlayer\KMPlayer64.exe",
    r"C:\Program Files\KMPlayer\KMPlayer.exe",
    r"C:\Program Files (x86)\The KMPlayer\KMPlayer.exe",
    r"C:\Program Files (x86)\KMPlayer\KMPlayer.exe",
)


def normalize_name(text: str) -> str:
    """Turn 'Avatar.2009.1080p_BluRay.mkv' into 'avatar 2009 1080p bluray mkv'."""
    cleaned = re.sub(r"[._\-\[\]\(\)\{\},]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _format_size(size_bytes: int) -> str:
    if size_bytes >= 1024**3:
        return f"{size_bytes / (1024**3):.2f} GB"
    if size_bytes >= 1024**2:
        return f"{size_bytes / (1024**2):.0f} MB"
    return f"{max(1, size_bytes // 1024)} KB"


def _windows_drives() -> List[Path]:
    drives: List[Path] = []
    if psutil is not None:
        try:
            for part in psutil.disk_partitions(all=False):
                mp = Path(part.mountpoint)
                if mp.exists():
                    drives.append(mp)
        except Exception:
            pass
    if not drives and IS_WINDOWS:
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:\\")
            if root.exists():
                drives.append(root)
    return drives


def find_kmplayer(custom_path: str = "") -> Optional[Path]:
    """Locate KMPlayer executable on Windows (custom path, PATH, or standard folders)."""
    if custom_path:
        p = Path(custom_path).expanduser()
        if p.is_file():
            return p

    if not IS_WINDOWS:
        return None

    for exe in ("KMPlayer64.exe", "KMPlayer.exe"):
        found = shutil.which(exe)
        if found:
            return Path(found)

    for candidate in KMPLAYER_CANDIDATES:
        p = Path(candidate)
        if p.is_file():
            return p

    # Also check non-C drives for KMPlayer install folders
    for drive in _windows_drives():
        for rel in (
            "KMPlayer/KMPlayer64.exe",
            "KMPlayer/KMPlayer.exe",
            "Program Files/KMPlayer 64X/KMPlayer64.exe",
            "Program Files (x86)/The KMPlayer/KMPlayer.exe",
        ):
            p = drive / rel
            if p.is_file():
                return p

    return None


def default_search_roots(movies_dir: str = "") -> List[Path]:
    """Ordered search roots: configured movies dir -> common user folders -> all drives."""
    roots: List[Path] = []
    seen: Set[str] = set()

    def _add(p: Path) -> None:
        try:
            if p.exists() and p.is_dir():
                key = str(p).lower().rstrip("\\/")
                if key not in seen:
                    seen.add(key)
                    roots.append(p)
        except OSError:
            pass

    if movies_dir:
        _add(Path(movies_dir).expanduser())

    home = Path.home()
    for sub in ("Videos", "Downloads", "Desktop"):
        _add(home / sub)

    if IS_WINDOWS:
        for drv in _windows_drives():
            _add(drv)
    return roots


def _match_score(stem_norm: str, query_norm: str, tokens: List[str], size_bytes: int) -> Optional[Tuple[int, int, int]]:
    """Return ranking tuple (higher is better) if file matches query, else None."""
    if not query_norm:
        # Listing mode: rank largest files first
        return (1, 1, size_bytes)

    compact_stem = stem_norm.replace(" ", "")
    compact_query = query_norm.replace(" ", "")

    # Strongest: exact phrase or space-insensitive match (e.g. "spiderman" vs "Spider-Man")
    if query_norm == stem_norm:
        return (4, len(tokens), size_bytes)
    if query_norm in stem_norm or compact_query in compact_stem:
        return (3, len(tokens), size_bytes)

    # Next: every token appears somewhere in the normalized filename
    if tokens and all(tok in stem_norm for tok in tokens):
        return (2, len(tokens), size_bytes)

    return None


def search_movies(
    query: str = "",
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
    max_results: int = 10,
    max_files_scanned: int = 60000,
) -> List[Tuple[Path, int]]:
    """Search video files across configured folders/drives and return (path, size_bytes) ranked."""
    query_norm = normalize_name(query)
    tokens = [t for t in query_norm.split() if t]
    roots = list(search_roots) if search_roots is not None else default_search_roots(movies_dir)

    seen_files: Set[str] = set()
    visited_dirs: Set[str] = set()
    matches: List[Tuple[Tuple[int, int, int], Path, int]] = []
    scanned = 0

    for root in roots:
        if scanned >= max_files_scanned:
            break
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda _e: None):
            dir_key = os.path.normcase(os.path.abspath(dirpath))
            if dir_key in visited_dirs:
                dirnames[:] = []
                continue
            visited_dirs.add(dir_key)

            # Prune OS/noisy folders in-place for blazing fast scans
            dirnames[:] = [
                d for d in dirnames
                if d.lower() not in SKIP_DIRS and not d.startswith(".")
            ]

            for fname in filenames:
                scanned += 1
                if scanned > max_files_scanned:
                    break
                ext = os.path.splitext(fname)[1].lower()
                if ext not in VIDEO_EXTENSIONS:
                    continue
                full_path = Path(dirpath) / fname
                fkey = os.path.normcase(os.path.abspath(full_path))
                if fkey in seen_files:
                    continue
                seen_files.add(fkey)

                stem_norm = normalize_name(full_path.stem)
                try:
                    size_bytes = full_path.stat().st_size
                except OSError:
                    size_bytes = 0

                score = _match_score(stem_norm, query_norm, tokens, size_bytes)
                if score is not None:
                    matches.append((score, full_path, size_bytes))
            if scanned > max_files_scanned:
                break

    matches.sort(key=lambda item: item[0], reverse=True)
    return [(path, size) for _score, path, size in matches[:max_results]]


def list_movies(
    query: str = "",
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
    limit: int = 12,
) -> str:
    results = search_movies(query=query, movies_dir=movies_dir, search_roots=search_roots, max_results=limit)
    if not results:
        if query:
            return f"Couldn't find any movie matching '{query}' on your PC."
        return "No movie/video files found on your PC yet."
    header = f"Found {len(results)} video(s)" + (f" matching '{query}':" if query else ":")
    lines = [header]
    for i, (path, size) in enumerate(results, 1):
        lines.append(f"{i}. {path.name} ({_format_size(size)}) — {path.parent}")
    return "\n".join(lines)


def play_movie(
    query: str,
    movies_dir: str = "",
    kmplayer_path: str = "",
    search_roots: Optional[Sequence[Path]] = None,
) -> str:
    clean_query = (query or "").strip()
    if not clean_query:
        return "Tell me the film name! Example: 'play movie avatar' or 'avatar film eka danna'."

    results = search_movies(
        query=clean_query,
        movies_dir=movies_dir,
        search_roots=search_roots,
        max_results=5,
    )
    if not results:
        return (
            f"Couldn't find a movie matching '{clean_query}' on your PC. "
            "Try a shorter word from the filename, or set your Movies Folder in Settings."
        )

    best_path, best_size = results[0]
    kmplayer = find_kmplayer(kmplayer_path)

    if not IS_WINDOWS:
        player_label = str(kmplayer) if kmplayer else "KMPlayer"
        return f"[Preview on non-Windows] Would play '{best_path.name}' ({_format_size(best_size)}) in {player_label}"

    player_used = "Windows default player (KMPlayer not found — set KMPlayer path in Settings)"
    if kmplayer is not None:
        subprocess.Popen([str(kmplayer), str(best_path)])
        player_used = "KMPlayer"
    else:
        os.startfile(str(best_path))  # type: ignore[attr-defined]

    msg = f"Playing '{best_path.name}' ({_format_size(best_size)}) in {player_used}.\nPath: {best_path}"
    if len(results) > 1:
        others = ", ".join(p.name for p, _ in results[1:4])
        msg += f"\nOther matches: {others}"
    return msg
