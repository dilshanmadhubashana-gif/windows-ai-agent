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

SUBTITLE_EXTENSIONS: Set[str] = {".srt", ".ass", ".ssa", ".sub", ".vtt"}

# Release/encoding tokens ignored when matching a subtitle file to a movie title
_RELEASE_NOISE_TOKENS: Set[str] = {
    "imax", "720p", "1080p", "2160p", "4k", "480p", "10bit", "8bit",
    "bluray", "bdrip", "web", "dl", "webrip", "dvdrip", "hdrip", "hdtv",
    "hdr", "hdr10", "x265", "x264", "h265", "h264", "hevc", "avc", "aac",
    "ac3", "eac3", "dts", "atmos", "6ch", "2ch", "yify", "rarbg", "psa",
    "ettv", "baiscopewatch", "baiscopelk", "baiscope", "zoom", "lk", "com",
    "sinhala", "sin", "si", "sub", "subs", "subtitle", "subtitles", "eng", "en",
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


def _core_title_tokens(stem: str) -> List[str]:
    """Extract movie title + year tokens, stripping release/encoding tags."""
    tokens = normalize_name(stem).split()
    core = [t for t in tokens if t not in _RELEASE_NOISE_TOKENS and (len(t) > 1 or t.isdigit())]
    return core or tokens


def _looks_sinhala_subtitle(sub_path: Path) -> bool:
    """Detect Sinhala subtitle by filename hints or Sinhala Unicode characters inside."""
    low = sub_path.name.lower()
    if any(tag in low for tag in ("sinhala", "baiscope", ".si.", "_si_", " si.", "(si)")):
        return True
    try:
        sample = sub_path.read_bytes()[:6144].decode("utf-8", errors="ignore")
        return any("\u0d80" <= ch <= "\u0dff" for ch in sample)
    except OSError:
        return False


def _subtitle_search_dirs(movie_path: Path, movies_dir: str = "", search_roots: Optional[Sequence[Path]] = None) -> List[Path]:
    dirs: List[Path] = []
    seen: Set[str] = set()

    def _add(p: Path) -> None:
        try:
            if p.exists() and p.is_dir():
                key = os.path.normcase(os.path.abspath(p))
                if key not in seen:
                    seen.add(key)
                    dirs.append(p)
        except OSError:
            pass

    parent = movie_path.parent
    _add(parent)
    for sub_name in ("Subs", "Sub", "Subtitles", "Subtitle", "SRT"):
        _add(parent / sub_name)
    if search_roots is not None:
        for r in search_roots:
            _add(r)
    else:
        if movies_dir:
            _add(Path(movies_dir).expanduser())
        home = Path.home()
        for sub in ("Downloads", "Videos", "Desktop"):
            _add(home / sub)
    return dirs


def find_matching_subtitle(
    movie_path: Path,
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
) -> Optional[Tuple[Path, bool]]:
    """Return (subtitle_path, is_sinhala) matching movie_path, or None."""
    # 1) Exact same stem in the same folder -> KMPlayer already auto-loads this!
    for ext in (".srt", ".ass", ".ssa", ".sub", ".vtt"):
        exact = movie_path.with_suffix(ext)
        if exact.is_file():
            return (exact, _looks_sinhala_subtitle(exact))

    movie_core = _core_title_tokens(movie_path.stem)
    movie_set = set(movie_core)
    if not movie_set:
        return None

    candidates: List[Tuple[Tuple[int, int, int, int], Path, bool]] = []
    seen_files: Set[str] = set()
    scan_dirs = _subtitle_search_dirs(movie_path, movies_dir=movies_dir, search_roots=search_roots)

    for idx, folder in enumerate(scan_dirs):
        # Scan immediate movie/Subs folders recursively; user roots shallow-to-medium
        max_depth = 3 if idx == 0 else 2
        base_depth = len(folder.parts)
        for dirpath, dirnames, filenames in os.walk(folder, onerror=lambda _e: None):
            depth = len(Path(dirpath).parts) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]

            for fname in filenames:
                ext = os.path.splitext(fname)[1].lower()
                if ext not in SUBTITLE_EXTENSIONS:
                    continue
                sub_path = Path(dirpath) / fname
                fkey = os.path.normcase(os.path.abspath(sub_path))
                if fkey in seen_files:
                    continue
                seen_files.add(fkey)

                sub_stem_low = sub_path.stem.lower()
                movie_stem_low = movie_path.stem.lower()
                same_folder = 1 if sub_path.parent == movie_path.parent else 0

                if sub_stem_low == movie_stem_low:
                    is_si = _looks_sinhala_subtitle(sub_path)
                    candidates.append(((5, 1 if is_si else 0, same_folder, 99), sub_path, is_si))
                    continue

                sub_core = set(_core_title_tokens(sub_path.stem))
                if not sub_core:
                    continue
                overlap = len(movie_set & sub_core)
                ratio = overlap / len(movie_set)
                # Require strong match: all tokens, OR >=2 tokens covering >=65%, OR exact single-word title
                strong = (
                    (overlap == len(movie_set))
                    or (overlap >= 2 and ratio >= 0.65)
                    or (len(movie_set) == 1 and overlap == 1)
                )
                if not strong:
                    continue
                is_si = _looks_sinhala_subtitle(sub_path)
                match_tier = 4 if overlap == len(movie_set) else 3
                candidates.append(((match_tier, 1 if is_si else 0, same_folder, overlap), sub_path, is_si))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _score, best_sub, is_si = candidates[0]
    return (best_sub, is_si)


def prepare_subtitle_for_player(
    movie_path: Path,
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
) -> Optional[Tuple[Path, Path, bool, bool]]:
    """Find matching subtitle and ensure <movie_stem>.<ext> exists next to the movie for KMPlayer.

    Returns (source_sub, active_sub, is_sinhala, copied) or None.
    """
    match = find_matching_subtitle(movie_path, movies_dir=movies_dir, search_roots=search_roots)
    if match is None:
        return None
    src_sub, is_si = match
    target_sub = movie_path.with_suffix(src_sub.suffix.lower())
    if os.path.normcase(os.path.abspath(src_sub)) == os.path.normcase(os.path.abspath(target_sub)):
        return (src_sub, target_sub, is_si, False)
    if target_sub.exists():
        return (target_sub, target_sub, _looks_sinhala_subtitle(target_sub), False)
    try:
        shutil.copy2(src_sub, target_sub)
        return (src_sub, target_sub, is_si, True)
    except OSError:
        return (src_sub, src_sub, is_si, False)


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
    sub_info = prepare_subtitle_for_player(best_path, movies_dir=movies_dir, search_roots=search_roots)
    kmplayer = find_kmplayer(kmplayer_path)

    sub_speech = ""
    sub_line = ""
    if sub_info is not None:
        src_sub, active_sub, is_si, copied = sub_info
        lang_tag = "Sinhala " if is_si else ""
        sub_speech = f" with {lang_tag}subtitles"
        if copied:
            sub_line = f"\nSubtitle: Linked {src_sub.name} -> {active_sub.name} ({lang_tag}auto-loaded by KMPlayer)"
        else:
            sub_line = f"\nSubtitle: {active_sub.name} ({lang_tag}auto-loaded by KMPlayer)"

    if not IS_WINDOWS:
        player_label = str(kmplayer) if kmplayer else "KMPlayer"
        return (
            f"[Preview on non-Windows] Would play '{best_path.name}' ({_format_size(best_size)})"
            f"{sub_speech} in {player_label}{sub_line}"
        )

    player_used = "Windows default player (KMPlayer not found — set KMPlayer path in Settings)"
    if kmplayer is not None:
        subprocess.Popen([str(kmplayer), str(best_path)])
        player_used = "KMPlayer"
    else:
        os.startfile(str(best_path))  # type: ignore[attr-defined]

    msg = f"Playing '{best_path.name}' ({_format_size(best_size)}){sub_speech} in {player_used}.\nPath: {best_path}{sub_line}"
    if len(results) > 1:
        others = ", ".join(p.name for p, _ in results[1:4])
        msg += f"\nOther matches: {others}"
    return msg
