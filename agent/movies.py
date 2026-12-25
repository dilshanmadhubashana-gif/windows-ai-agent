"""Find movie/video files anywhere on the PC and play them with KMPlayer."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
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
ARCHIVE_EXTENSIONS: Set[str] = {".zip", ".rar", ".7z"}

# Release/encoding tokens ignored when matching a subtitle file to a movie title
_RELEASE_NOISE_TOKENS: Set[str] = {
    "imax", "720p", "1080p", "2160p", "4k", "480p", "10bit", "8bit",
    "bluray", "bdrip", "web", "dl", "webrip", "dvdrip", "hdrip", "hdtv",
    "hdr", "hdr10", "x265", "x264", "h265", "h264", "hevc", "avc", "aac",
    "ac3", "eac3", "dts", "atmos", "6ch", "2ch", "yify", "rarbg", "psa",
    "ettv", "baiscopewatch", "baiscopelk", "baiscope", "zoom", "lk", "com",
    "sinhala", "sin", "si", "sub", "subs", "subtitle", "subtitles", "eng", "en",
    "tamil", "telugu", "hindi", "malayalam", "kannada", "english", "hq",
    "esub", "esubs", "msub", "dual", "audio", "dd", "org", "truehd", "flac",
    "mp3", "mp4", "mkv", "rar", "zip", "srt", "ass", "full", "movie", "film",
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
    """Extract movie title + year tokens, dropping release/encoding tags."""
    tokens = normalize_name(stem).split()
    kept: List[str] = []
    for i, t in enumerate(tokens):
        if t in _RELEASE_NOISE_TOKENS:
            continue
        if re.match(r"^\d+(?:gb|mb|kbps|bit|ch|p)$", t):
            continue
        if re.match(r"^(?:19|20)\d{2}$", t) and i > 0:
            kept.append(t)
            break  # Release metadata (Tamil HQ, 720p, HEVC, DD+5.1...) comes after the year
        if len(t) > 1 or t.isdigit():
            kept.append(t)
    # Strip trailing standalone digits like '5', '1', '2' only if we already have real words
    words_and_year = [t for t in kept if not t.isdigit() or re.match(r"^(?:19|20)\d{2}$", t)]
    return words_and_year or kept or tokens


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


def _find_archive_tool() -> List[Tuple[str, Path]]:
    """Locate available external tools for extracting .rar / .7z archives on Windows."""
    tools: List[Tuple[str, Path]] = []
    candidates = (
        ("unrar", r"C:\Program Files\WinRAR\UnRAR.exe"),
        ("unrar", r"C:\Program Files (x86)\WinRAR\UnRAR.exe"),
        ("winrar", r"C:\Program Files\WinRAR\WinRAR.exe"),
        ("winrar", r"C:\Program Files (x86)\WinRAR\WinRAR.exe"),
        ("7z", r"C:\Program Files\7-Zip\7z.exe"),
        ("7z", r"C:\Program Files (x86)\7-Zip\7z.exe"),
        ("tar", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")),
    )
    for kind, path_str in candidates:
        p = Path(path_str)
        if p.is_file():
            tools.append((kind, p))
    for kind, name in (("unrar", "unrar"), ("7z", "7z"), ("tar", "tar")):
        found = shutil.which(name)
        if found:
            tools.append((kind, Path(found)))
    return tools


def _pick_best_subtitle(sub_files: Sequence[Path], movie_path: Path) -> Optional[Tuple[Path, bool]]:
    if not sub_files:
        return None
    movie_core = set(_core_title_tokens(movie_path.stem))
    scored: List[Tuple[Tuple[int, int, int], Path, bool]] = []
    for sub in sub_files:
        is_si = _looks_sinhala_subtitle(sub)
        sub_core = set(_core_title_tokens(sub.stem))
        overlap = len(movie_core & sub_core) if movie_core else 0
        ext_prio = 2 if sub.suffix.lower() == ".srt" else 1
        scored.append(((1 if is_si else 0, ext_prio, overlap), sub, is_si))
    scored.sort(key=lambda item: item[0], reverse=True)
    _, best, is_si = scored[0]
    return (best, is_si)


def _extract_subtitle_from_archive(archive_path: Path, movie_path: Path) -> Optional[Tuple[Path, Path, bool]]:
    """Extract the best matching subtitle from a .zip/.rar/.7z next to movie_path.

    Returns (archive_path, target_sub_path, is_sinhala) or None.
    """
    ext = archive_path.suffix.lower()
    with tempfile.TemporaryDirectory(prefix="agent_sub_") as tmpdir:
        tmp_root = Path(tmpdir)
        extracted_subs: List[Path] = []

        if ext == ".zip":
            try:
                with zipfile.ZipFile(archive_path, "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        member_ext = Path(info.filename).suffix.lower()
                        if member_ext not in SUBTITLE_EXTENSIONS:
                            continue
                        # Safe basename extraction (prevents Zip Slip path traversal)
                        safe_name = Path(info.filename).name
                        if not safe_name:
                            continue
                        dest = tmp_root / safe_name
                        with zf.open(info, "r") as src, open(dest, "wb") as dst:
                            shutil.copyfileobj(src, dst)
                        extracted_subs.append(dest)
            except (zipfile.BadZipFile, OSError, RuntimeError):
                return None
        else:
            tools = _find_archive_tool()
            for kind, exe in tools:
                try:
                    if kind == "unrar":
                        cmd = [str(exe), "e", "-o+", "-inul", str(archive_path), str(tmp_root) + os.sep]
                    elif kind == "winrar":
                        cmd = [str(exe), "e", "-ibck", "-o+", "-y", str(archive_path), str(tmp_root) + os.sep]
                    elif kind == "7z":
                        cmd = [str(exe), "e", "-y", f"-o{tmp_root}", str(archive_path)]
                    else:  # Windows 11 built-in tar.exe (libarchive)
                        cmd = [str(exe), "-xf", str(archive_path), "-C", str(tmp_root)]
                    res = subprocess.run(cmd, capture_output=True, timeout=20)
                    if res.returncode == 0:
                        extracted_subs = [
                            p for p in tmp_root.rglob("*")
                            if p.is_file() and p.suffix.lower() in SUBTITLE_EXTENSIONS
                        ]
                        if extracted_subs:
                            break
                except (OSError, subprocess.SubprocessError):
                    continue

        picked = _pick_best_subtitle(extracted_subs, movie_path)
        if picked is None:
            return None
        best_sub, is_si = picked
        target_sub = movie_path.with_suffix(best_sub.suffix.lower())
        if target_sub.exists():
            return (archive_path, target_sub, _looks_sinhala_subtitle(target_sub))
        try:
            shutil.copy2(best_sub, target_sub)
            return (archive_path, target_sub, is_si)
        except OSError:
            return None


def _score_title_match(movie_set: Set[str], candidate_stem: str) -> Optional[Tuple[int, int]]:
    sub_core = set(_core_title_tokens(candidate_stem))
    if not sub_core:
        return None
    overlap = len(movie_set & sub_core)
    ratio = overlap / len(movie_set)
    strong = (
        (overlap == len(movie_set))
        or (overlap >= 2 and ratio >= 0.65)
        or (len(movie_set) == 1 and overlap == 1)
    )
    if not strong:
        return None
    tier = 4 if overlap == len(movie_set) else 3
    return (tier, overlap)


def _find_matching_archive(
    movie_path: Path,
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
) -> Optional[Path]:
    movie_set = set(_core_title_tokens(movie_path.stem))
    if not movie_set:
        return None

    candidates: List[Tuple[Tuple[int, int, int, int], Path]] = []
    seen_files: Set[str] = set()
    scan_dirs = _subtitle_search_dirs(movie_path, movies_dir=movies_dir, search_roots=search_roots)

    for idx, folder in enumerate(scan_dirs):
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
                if ext not in ARCHIVE_EXTENSIONS:
                    continue
                arc_path = Path(dirpath) / fname
                fkey = os.path.normcase(os.path.abspath(arc_path))
                if fkey in seen_files:
                    continue
                seen_files.add(fkey)

                # Skip huge archives (>50 MB) so we never inspect giant game/movie archives
                try:
                    if arc_path.stat().st_size > 50 * 1024 * 1024:
                        continue
                except OSError:
                    continue

                score = _score_title_match(movie_set, arc_path.stem)
                if score is None:
                    continue
                tier, overlap = score
                low = fname.lower()
                si_hint = 1 if any(tag in low for tag in ("sinhala", "baiscope", "zoom", "sub", "srt", ".si.")) else 0
                same_folder = 1 if arc_path.parent == movie_path.parent else 0
                candidates.append(((tier, si_hint, same_folder, overlap), arc_path))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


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

    movie_set = set(_core_title_tokens(movie_path.stem))
    if not movie_set:
        return None

    candidates: List[Tuple[Tuple[int, int, int, int], Path, bool]] = []
    seen_files: Set[str] = set()
    scan_dirs = _subtitle_search_dirs(movie_path, movies_dir=movies_dir, search_roots=search_roots)

    for idx, folder in enumerate(scan_dirs):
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

                same_folder = 1 if sub_path.parent == movie_path.parent else 0
                if sub_path.stem.lower() == movie_path.stem.lower():
                    is_si = _looks_sinhala_subtitle(sub_path)
                    candidates.append(((5, 1 if is_si else 0, same_folder, 99), sub_path, is_si))
                    continue

                score = _score_title_match(movie_set, sub_path.stem)
                if score is None:
                    continue
                tier, overlap = score
                is_si = _looks_sinhala_subtitle(sub_path)
                candidates.append(((tier, 1 if is_si else 0, same_folder, overlap), sub_path, is_si))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _score, best_sub, is_si = candidates[0]
    return (best_sub, is_si)


def prepare_subtitle_for_player(
    movie_path: Path,
    movies_dir: str = "",
    search_roots: Optional[Sequence[Path]] = None,
) -> Optional[Tuple[Path, Path, bool, str]]:
    """Find (or extract from .zip/.rar/.7z) matching subtitle as <movie_stem>.<ext> next to the movie.

    Returns (source_path, active_sub_path, is_sinhala, mode) where mode is 'ready' | 'copied' | 'extracted'.
    """
    match = find_matching_subtitle(movie_path, movies_dir=movies_dir, search_roots=search_roots)
    if match is not None:
        src_sub, is_si = match
        target_sub = movie_path.with_suffix(src_sub.suffix.lower())
        if os.path.normcase(os.path.abspath(src_sub)) == os.path.normcase(os.path.abspath(target_sub)):
            return (src_sub, target_sub, is_si, "ready")
        if target_sub.exists():
            return (target_sub, target_sub, _looks_sinhala_subtitle(target_sub), "ready")
        try:
            shutil.copy2(src_sub, target_sub)
            return (src_sub, target_sub, is_si, "copied")
        except OSError:
            return (src_sub, src_sub, is_si, "ready")

    # Fallback: check matching .zip / .rar / .7z subtitle archives (Baiscopelk / Baiscopewatch style!)
    arc = _find_matching_archive(movie_path, movies_dir=movies_dir, search_roots=search_roots)
    if arc is not None:
        extracted = _extract_subtitle_from_archive(arc, movie_path)
        if extracted is not None:
            arc_path, target_sub, is_si = extracted
            return (arc_path, target_sub, is_si, "extracted")
    return None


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
        src_sub, active_sub, is_si, mode = sub_info
        lang_tag = "Sinhala " if is_si else ""
        sub_speech = f" with {lang_tag}subtitles"
        if mode == "extracted":
            sub_line = f"\nSubtitle: Extracted from {src_sub.name} -> {active_sub.name} ({lang_tag}auto-loaded by KMPlayer)"
        elif mode == "copied":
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
