"""Instant rule-based command router (0 ms latency, 0 MB extra RAM).

Handles common English and Singlish PC commands directly without calling an LLM.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

CommandIntent = Dict[str, Any]


def _action(tool: str, args: Optional[Dict[str, Any]] = None, reply: str = "") -> CommandIntent:
    return {"type": "action", "tool": tool, "args": args or {}, "reply": reply}


def _chat(reply: str) -> CommandIntent:
    return {"type": "chat", "reply": reply}


# Common Sinhala app names mapped to Windows alias names
SINHALA_APPS: Dict[str, str] = {
    "ක්‍රෝම්": "chrome",
    "ක්රෝම්": "chrome",
    "ගූගල් ක්‍රෝම්": "chrome",
    "නෝට්පෑඩ්": "notepad",
    "නොට්පෑඩ්": "notepad",
    "කැල්කියුලේටර්": "calculator",
    "කැල්ක්": "calculator",
    "පේන්ට්": "paint",
    "ෆයිල්": "explorer",
    "එක්ස්ප්ලෝරර්": "explorer",
    "සෙටින්ග්ස්": "settings",
    "වීඑස් කෝඩ්": "vscode",
    "ස්පොටිෆයි": "spotify",
    "වට්ස්ඇප්": "whatsapp",
    "කේඑම් ප්ලේයර්": "kmplayer",
    "කේඑම්ප්ලේයර්": "kmplayer",
    "ටෙලිග්‍රෑම්": "telegram",
    "වීඑල්සී": "vlc",
    "වර්ඩ්": "word",
    "එක්සෙල්": "excel",
    "පවර්පොයින්ට්": "powerpoint",
    "ඩිස්කෝඩ්": "discord",
}


def route_command(text: str) -> Optional[CommandIntent]:
    """Match common direct commands; return None if an LLM should handle it."""
    raw = text.strip()
    if not raw:
        return None
    low = raw.lower().strip(" .!?")

    # --- Instant Greetings & Small Talk (Sinhala + Singlish + English) ---
    if re.search(r"^(හායි|හායි මචන්|හලෝ|හලෝ මචන්|ආයුබෝවන්|හෙලෝ)$", raw.strip(" .!?")):
        return _chat("හායි මචන්! කොහොමද? මම ඔයාට අද කොහොමද උදව් කරන්නේ? (උදා: 'නෝට්පෑඩ් ඔපන් කරන්න', 'රැම්', 'සින්දුවක් දාන්න')")
    if re.search(r"^(කොහොමද|කොහොමද මචන්|හොඳින්ද|සැප සනීප කොහොමද)$", raw.strip(" .!?")):
        return _chat("මම හොඳින් ඉන්නවා මචන්! ඔයාට කොහොමද? වැඩක් තියෙනවා නම් කියන්න.")
    if re.search(r"^(සුභ උදෑසනක්|ගුඩ් මෝනින්)$", raw.strip(" .!?")):
        return _chat("සුභ උදෑසනක් මචන්! අද දවස සුපිරි වෙන්න කියලා ප්‍රාර්ථනා කරනවා.")
    if re.search(r"^(සුභ රාත්‍රියක්|ගුඩ් නයිට්)$", raw.strip(" .!?")):
        return _chat("සුභ රාත්‍රියක් මචන්! හොඳට නිදාගන්න.")
    if re.search(r"^(ස්තූතියි|තැන්ක්ස්|තැන්ක්යූ|ගොඩක් ස්තූතියි|බොහොම ස්තූතියි)$", raw.strip(" .!?")):
        return _chat("කිසි ප්‍රශ්නයක් නෑ මචන්! තව උදව්වක් ඕන නම් කියන්න.")
    if re.search(r"^(hi|hello|hey|hi machan|hello machan|hey machan|kohomada|kohomada machan)$", low):
        return _chat("හායි මචන්! කොහොමද? මම ඔයාට කොහොමද උදව් කරන්නේ?")

    # --- Mode toggles (English + Singlish + Sinhala) ---
    if re.search(r"^(go offline|offline mode|switch to offline|turn off online|offline yanna|offline karanna)$", low) or low in {"ඔෆ්ලයින්", "ඔෆ්ලයින් යන්න", "ඔෆ්ලයින් කරන්න"}:
        return _action("set_mode", {"mode": "offline"})
    if re.search(r"^(go online|online mode|switch to online|turn on online|online enna|online karanna)$", low) or low in {"ඔන්ලයින්", "ඔන්ලයින් එන්න", "ඔන්ලයින් කරන්න"}:
        return _action("set_mode", {"mode": "online"})
    if re.search(r"^(auto mode|switch to auto|mode auto)$", low) or low in {"ඔටෝ", "ඔටෝ මෝඩ්"}:
        return _action("set_mode", {"mode": "auto"})
    if re.search(r"^(mode|status|what mode|check mode|online da|offline da)$", low) or low in {"ඔන්ලයින්ද", "ඔෆ්ලයින්ද", "තත්වය"}:
        return _action("get_status", {})

    # --- Time & Date ---
    if re.search(r"\b(what('s| is) the time|current time|time now|velawa kiyada|welawa kiyada)\b", low) or low in {"time", "වෙලාව", "වෙලාව කීයද"}:
        return _action("get_time", {})
    if re.search(r"\b(what('s| is) the date|today'?s date|date today|ada dawasa)\b", low) or low in {"date", "දිනය", "අද දවස", "අද දිනය"}:
        return _action("get_date", {})

    # --- Movies / Films (PC-wide search + KMPlayer) ---
    if re.search(r"^(list movies|list films|show movies|show films|my movies|my films)$", low) or low in {"ෆිල්ම් ලැයිස්තුව", "මගේ ෆිල්ම්"}:
        return _action("list_movies", {"query": ""})
    m = re.match(r"^(?:find movie|find film|search movie|search film)\s+(.+)$", low)
    if m:
        return _action("list_movies", {"query": m.group(1).strip()})
    m = re.match(
        r"^(?:play movie|play film|watch movie|watch film|watch|open movie|open film)\s+(.+)$",
        low,
    )
    if m:
        q = re.sub(r"\s+(?:in|on|with|using)\s+km\s*player$", "", m.group(1).strip())
        return _action("play_movie", {"query": q})
    # Singlish: "avatar film eka danna" / "kgf movie eka play karanna"
    m = re.match(
        r"^(.+?)\s+(?:film|movie)(?:\s+eka)?\s+(?:danna|play karanna|open karanna|balanna|hoyala danna)$",
        low,
    )
    if m:
        return _action("play_movie", {"query": m.group(1).strip()})
    # Sinhala: "avatar ෆිල්ම් එක දාන්න" / "ෆිල්ම් එක ප්ලේ කරන්න"
    m = re.match(
        r"^(.+?)\s+(?:ෆිල්ම්|චිත්‍රපටය)(?:\s+එක)?\s+(?:දාන්න|ප්ලේ කරන්න|ඔපන් කරන්න|ඕපන් කරන්න|හොයලා දාන්න|බලන්න)$",
        low,
    )
    if m:
        return _action("play_movie", {"query": m.group(1).strip()})

    # --- Media / Movie Seek & Playback Controls ---
    m = re.match(
        r"^(?:seek\s+forward|fast\s+forward|skip\s+forward|forward|skip\s+ahead|skip|\+)(?:\s+(\d+)\s*(?:s|sec|secs|second|seconds)?)?$",
        low,
    )
    if m and (m.group(1) or low in {"seek forward", "fast forward", "skip forward", "forward", "skip ahead"}):
        secs = int(m.group(1)) if m.group(1) else 10
        return _action("seek_forward", {"seconds": secs})
    m = re.match(r"^(\d+)\s*(?:s|sec|secs|second|seconds)\s+(?:forward|ahead|skip)$", low)
    if m:
        return _action("seek_forward", {"seconds": int(m.group(1))})
    m = re.match(
        r"^(?:seek\s+back(?:ward)?|skip\s+back(?:ward)?|rewind|back(?:ward)?|-)(?:\s+(\d+)\s*(?:s|sec|secs|second|seconds)?)?$",
        low,
    )
    if m and (m.group(1) or low in {"seek back", "seek backward", "skip back", "skip backward", "rewind", "back", "backward"}):
        secs = int(m.group(1)) if m.group(1) else 10
        return _action("seek_backward", {"seconds": secs})
    m = re.match(r"^(\d+)\s*(?:s|sec|secs|second|seconds)\s+(?:back|backward|rewind)$", low)
    if m:
        return _action("seek_backward", {"seconds": int(m.group(1))})
    # Singlish seek forward/back
    m = re.match(r"^(?:(\d+)\s*(?:s|sec|secs|seconds?)?\s*)?(?:issarahata|idiriyata)\s*(?:ganna|yanna|danna)?$", low)
    if m:
        return _action("seek_forward", {"seconds": int(m.group(1)) if m.group(1) else 10})
    if re.search(r"^(?:forward karanna|skip karanna)$", low):
        return _action("seek_forward", {"seconds": 10})
    m = re.match(r"^(?:(\d+)\s*(?:s|sec|secs|seconds?)?\s*)?(?:passata|aapassata|apassata)\s*(?:ganna|yanna|danna)?$", low)
    if m:
        return _action("seek_backward", {"seconds": int(m.group(1)) if m.group(1) else 10})
    if re.search(r"^(?:rewind karanna)$", low):
        return _action("seek_backward", {"seconds": 10})
    # Sinhala seek forward/back
    m = re.match(r"^(?:තත්පර\s*(\d+)(?:ක්|ක)?\s*)?(?:ඉස්සරහට|ඉදිරියට)(?:\s*(?:ගන්න|යන්න|දාන්න))?$", low)
    if m:
        return _action("seek_forward", {"seconds": int(m.group(1)) if m.group(1) else 10})
    if low in {"ෆෝවර්ඩ්", "ෆෝවර්ඩ් කරන්න"}:
        return _action("seek_forward", {"seconds": 10})
    m = re.match(r"^(?:තත්පර\s*(\d+)(?:ක්|ක)?\s*)?(?:පස්සට|ආපස්සට)(?:\s*(?:ගන්න|යන්න|දාන්න))?$", low)
    if m:
        return _action("seek_backward", {"seconds": int(m.group(1)) if m.group(1) else 10})
    if low in {"රිවයින්ඩ්", "රිවයින්ඩ් කරන්න"}:
        return _action("seek_backward", {"seconds": 10})

    # --- Music / Video Play & Pause Controls ---
    if re.search(r"^(pause|pause music|pause song|pause video|pause movie|pause film|music pause)$", low) or low in {
        "නවත්තන්න", "සින්දුව නවත්තන්න", "පෝස්", "පෝස් කරන්න", "ෆිල්ම් එක නවත්තන්න", "වීඩියෝ එක නවත්තන්න",
    }:
        return _action("pause_music", {})
    if re.search(r"^(play|resume|resume music|resume video|resume movie|resume film|unpause|continue music|play again)$", low) or low in {
        "ආයෙත් දාන්න", "දිගටම දාන්න", "ප්ලේ", "ප්ලේ කරන්න", "ෆිල්ම් එක දිගටම දාන්න",
    }:
        return _action("resume_music", {})
    if re.search(r"^(stop music|stop song|stop playing|music stop)$", low) or low in {"සින්දු නවත්තන්න", "මියුසික් නවත්තන්න", "සින්දුව ඕෆ් කරන්න"}:
        return _action("stop_music", {})
    if re.search(r"^(next|next song|next track|skip song|ilaga sinduwa)$", low) or low in {"ඊළඟ සින්දුව", "ඊලග සින්දුව", "ඊළඟ"}:
        return _action("next_music", {})
    if re.search(r"^(prev|previous|previous song|previous track|kalin sinduwa)$", low) or low in {"කලින් සින්දුව", "කලින්"}:
        return _action("previous_music", {})
    if re.search(r"^(list music|list songs|my songs|show songs|show music)$", low) or low in {"සින්දු", "සින්දු ලැයිස්තුව", "මගේ සින්දු"}:
        return _action("list_music", {})
    if low in {"සින්දුවක් දාන්න", "සින්දු දාන්න", "සින්දුවක් ප්ලේ කරන්න", "මියුසික් දාන්න"}:
        return _action("play_music", {"query": ""})

    # Explicit music commands
    m = re.match(r"^(?:play music|play song|sinduwak danna)\s*(.*)$", low)
    if m:
        query = m.group(1).strip()
        if query in {"", "music", "song", "a song", "songs", "some music", "my music"}:
            return _action("play_music", {"query": ""})
        if re.search(r"\bon youtube\b$", query):
            yt_q = re.sub(r"\s*on youtube$", "", query).strip()
            return _action("play_youtube", {"query": yt_q})
        return _action("play_music", {"query": query})

    # Generic "play <title>" -> try local song first, then fall back to PC-wide movie search (KMPlayer)
    m = re.match(r"^play\s+(.+)$", low)
    if m:
        query = m.group(1).strip()
        if query in {"music", "song", "a song", "songs", "some music", "my music"}:
            return _action("play_music", {"query": ""})
        if re.search(r"\bon youtube\b$", query):
            yt_q = re.sub(r"\s*on youtube$", "", query).strip()
            return _action("play_youtube", {"query": yt_q})
        return _action("play_media", {"query": query})

    m = re.match(r"^(.+?)\s+(?:play karanna|danna)$", low)
    if m and any(k in m.group(1) for k in ("music", "song", "sindu", "sinduwa")):
        cleaned = re.sub(r"\b(music|song|sindu|sinduwa|sinduwak)\b", "", m.group(1)).strip()
        return _action("play_music", {"query": cleaned})

    # --- Open Folder / Drive (English + Singlish + Sinhala) ---
    _folder_aliases = (
        "downloads", "download", "desktop", "documents", "document", "docs",
        "pictures", "picture", "photos", "photo", "images", "videos", "video",
        "movies", "films", "music", "songs", "this pc", "my computer",
        "recycle bin", "trash", "home",
        "ඩවුන්ලෝඩ්", "ඩවුන්ලෝඩ්ස්", "ඩෙස්ක්ටොප්", "ඩොකියුමන්ට්", "ඩොකියුමන්ට්ස්",
        "පික්චර්ස්", "ෆොටෝ", "පින්තූර", "වීඩියෝ", "ෆිල්ම්", "මූවීස්", "මියුසික්",
        "දිස් පීසී", "මයි කම්පියුටර්",
    )
    # Explicit drive/path: "open c drive", "open d:", "open C:\Movies"
    m = re.match(r"^(?:open|launch|show|go to)\s+([a-z]:[\\/].*|[a-z]:|[a-z]\s+drive|local\s+disk\s+[a-z])$", low)
    if m:
        return _action("open_folder", {"name": raw.split(None, 1)[1].strip()})
    # "open folder <name>" / "open the <name> folder" / "open <name> folder"
    m = re.match(r"^(?:open|show|browse)\s+(?:folder|dir|directory)\s+(.+)$", raw, flags=re.IGNORECASE)
    if m:
        return _action("open_folder", {"name": m.group(1).strip().strip('"\'')})
    m = re.match(r"^(?:open|show|browse)\s+(?:the\s+)?(.+?)\s+folder$", raw, flags=re.IGNORECASE)
    if m:
        return _action("open_folder", {"name": m.group(1).strip().strip('"\'')})
    # Direct known folder: "open downloads", "open desktop", "open videos"
    m = re.match(r"^(?:open|show|browse)\s+(.+)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("open_folder", {"name": m.group(1).strip()})
    # Singlish: "<name> folder eka open karanna" / "d drive eka open karanna" / "downloads open karanna"
    m = re.match(r"^(.+?)\s+(?:folder|foldere)(?:\s+eka)?\s+(?:open karanna|arinna|balanna|danna|pennanna)$", low)
    if m:
        return _action("open_folder", {"name": m.group(1).strip()})
    m = re.match(r"^([a-z]\s+drive)(?:\s+eka)?\s+(?:open karanna|arinna|balanna|pennanna)$", low)
    if m:
        return _action("open_folder", {"name": m.group(1).strip()})
    m = re.match(r"^(.+?)\s+(?:open karanna|arinna)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("open_folder", {"name": m.group(1).strip()})
    # Sinhala: "<name> ෆෝල්ඩර් එක ඔපන් කරන්න" / "ෆෝල්ඩරේ අරින්න" / "ඩවුන්ලෝඩ්ස් ඔපන් කරන්න"
    m = re.match(
        r"^(.+?)\s+(?:ෆෝල්ඩර්|ෆෝල්ඩර|ෆෝල්ඩරේ|ෆෝල්ඩරය)(?:\s+එක)?\s+(?:ඔපන් කරන්න|ඕපන් කරන්න|විවෘත කරන්න|අරින්න|පෙන්වන්න|බලන්න)$",
        low,
    )
    if m:
        return _action("open_folder", {"name": m.group(1).strip()})
    m = re.match(
        r"^(.+?)\s+(?:ඩ්‍රයිව්)(?:\s+එක)?\s+(?:ඔපන් කරන්න|ඕපන් කරන්න|විවෘත කරන්න|අරින්න|පෙන්වන්න|බලන්න)$",
        low,
    )
    if m:
        return _action("open_folder", {"name": f"{m.group(1).strip()} drive"})
    m = re.match(r"^(.+?)\s+(?:ඔපන් කරන්න|ඕපන් කරන්න|විවෘත කරන්න|අරින්න)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("open_folder", {"name": m.group(1).strip()})

    # --- Sinhala App Open ---
    m = re.match(r"^(.+?)\s+(?:ඔපන් කරන්න|ඕපන් කරන්න|විවෘත කරන්න|අරින්න)$", low)
    if m:
        app_raw = m.group(1).strip()
        return _action("open_app", {"name": SINHALA_APPS.get(app_raw, app_raw)})

    # --- App Open / Close ---
    m = re.match(r"^(?:open|launch|start|run)\s+(.+)$", low)
    if m:
        target = m.group(1).strip()
        target = SINHALA_APPS.get(target, target)
        if re.match(r"^(https?://)?[\w.-]+\.(com|lk|org|net|io|dev|edu|gov)(/.*)?$", target):
            return _action("open_website", {"url": target})
        if target in {"youtube", "google", "gmail", "github", "facebook", "whatsapp web"}:
            urls = {
                "youtube": "https://www.youtube.com",
                "google": "https://www.google.com",
                "gmail": "https://mail.google.com",
                "github": "https://github.com",
                "facebook": "https://www.facebook.com",
                "whatsapp web": "https://web.whatsapp.com",
            }
            return _action("open_website", {"url": urls[target]})
        return _action("open_app", {"name": target})

    m = re.match(r"^(.+?)(?:\s+eka)?\s+(?:open karanna|launch karanna)$", low)
    if m:
        app_raw = m.group(1).strip()
        return _action("open_app", {"name": SINHALA_APPS.get(app_raw, app_raw)})

    # --- Close Folder / Drive / App (English + Singlish + Sinhala) ---
    if low in {
        "close all folders", "close folders", "close folder", "close explorer",
        "close file explorer", "close files",
        "folders tika wahanna", "folders wahanna", "folder eka wahanna",
        "folder eka close karanna", "folders close karanna",
        "ෆෝල්ඩර් වහන්න", "ෆෝල්ඩරේ වහන්න", "ෆෝල්ඩර් ඔක්කොම වහන්න",
        "ෆෝල්ඩර් ක්ලෝස් කරන්න", "ෆෝල්ඩරේ ක්ලෝස් කරන්න", "ෆයිල් වහන්න",
    }:
        return _action("close_folder", {"name": ""})
    m = re.match(r"^(?:close|exit|quit)\s+(?:folder|dir|directory)\s+(.+)$", raw, flags=re.IGNORECASE)
    if m:
        return _action("close_folder", {"name": m.group(1).strip().strip('"\'')})
    m = re.match(r"^(?:close|exit|quit)\s+(?:the\s+)?(.+?)\s+folder$", raw, flags=re.IGNORECASE)
    if m:
        return _action("close_folder", {"name": m.group(1).strip().strip('"\'')})
    m = re.match(r"^(?:close|exit|quit)\s+([a-z]:[\\/].*|[a-z]:|[a-z]\s+drive|local\s+disk\s+[a-z])$", low)
    if m:
        return _action("close_folder", {"name": raw.split(None, 1)[1].strip()})
    m = re.match(r"^(?:close|exit|quit)\s+(.+)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("close_folder", {"name": m.group(1).strip()})
    # Singlish close folder/drive
    m = re.match(r"^(.+?)\s+(?:folder|foldere)(?:\s+eka)?\s+(?:close karanna|wahanna|off karanna)$", low)
    if m:
        return _action("close_folder", {"name": m.group(1).strip()})
    m = re.match(r"^([a-z]\s+drive)(?:\s+eka)?\s+(?:close karanna|wahanna|off karanna)$", low)
    if m:
        return _action("close_folder", {"name": m.group(1).strip()})
    m = re.match(r"^(.+?)(?:\s+eka)?\s+(?:close karanna|wahanna|off karanna)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("close_folder", {"name": m.group(1).strip()})
    # Sinhala close folder/drive
    m = re.match(
        r"^(.+?)\s+(?:ෆෝල්ඩර්|ෆෝල්ඩර|ෆෝල්ඩරේ|ෆෝල්ඩරය)(?:\s+එක)?\s+(?:ක්ලෝස් කරන්න|වහන්න|ඕෆ් කරන්න)$",
        low,
    )
    if m:
        return _action("close_folder", {"name": m.group(1).strip()})
    m = re.match(
        r"^(.+?)\s+(?:ඩ්‍රයිව්)(?:\s+එක)?\s+(?:ක්ලෝස් කරන්න|වහන්න|ඕෆ් කරන්න)$",
        low,
    )
    if m:
        return _action("close_folder", {"name": f"{m.group(1).strip()} drive"})
    m = re.match(r"^(.+?)(?:\s+එක)?\s+(?:ක්ලෝස් කරන්න|වහන්න|ඕෆ් කරන්න)$", low)
    if m and m.group(1).strip() in _folder_aliases:
        return _action("close_folder", {"name": m.group(1).strip()})

    # Close App (Sinhala / Singlish / English)
    m = re.match(r"^(.+?)(?:\s+එක)?\s+(?:ක්ලෝස් කරන්න|වහන්න|ඕෆ් කරන්න)$", low)
    if m:
        app_raw = m.group(1).strip()
        if app_raw not in {"මේක", "වින්ඩෝ", "වින්ඩෝව"}:
            return _action("close_app", {"name": SINHALA_APPS.get(app_raw, app_raw)})
    m = re.match(r"^(.+?)(?:\s+eka)?\s+(?:close karanna|wahanna|off karanna)$", low)
    if m:
        app_raw = m.group(1).strip()
        if app_raw not in {"pc", "computer", "agent", "this", "window", "music", "song", "sinduwa"}:
            return _action("close_app", {"name": SINHALA_APPS.get(app_raw, app_raw)})
    m = re.match(r"^(?:close|kill|quit|exit app)\s+(.+)$", low)
    if m:
        app_name = m.group(1).strip()
        if app_name not in {"agent", "this", "window", "yourself"}:
            return _action("close_app", {"name": SINHALA_APPS.get(app_name, app_name)})

    # --- Volume Controls ---
    if re.search(r"^(mute|unmute|mute volume|volume mute|sound off)$", low) or low in {"මියුට්", "මියුට් කරන්න", "සද්දෙ නවත්තන්න"}:
        return _action("volume_mute", {})
    if re.search(r"^(volume up|increase volume|louder|turn up volume|sound wadi karanna)$", low) or low in {"සද්දෙ වැඩි කරන්න", "වොලියුම් වැඩි කරන්න"}:
        return _action("volume_up", {"steps": 5})
    if re.search(r"^(volume down|decrease volume|quieter|lower volume|turn down volume|sound adu karanna)$", low) or low in {"සද්දෙ අඩු කරන්න", "වොලියුම් අඩු කරන්න"}:
        return _action("volume_down", {"steps": 5})

    # --- System Info & Power ---
    if re.search(r"\b(battery|ram|cpu|system info|pc status|system status|memory usage|disk space)\b", low) or low in {"රැම්", "බැටරි", "පද්ධති තොරතුරු", "සිස්ටම් ඉන්ෆෝ"}:
        return _action("system_info", {})
    if re.search(r"^(take screenshot|screenshot|capture screen)$", low) or low in {"ස්ක්‍රීන්ෂොට්", "ස්ක්‍රීන්ෂොට් එකක් ගන්න"}:
        return _action("take_screenshot", {})
    if re.search(r"^(lock pc|lock screen|lock computer|lock)$", low) or low in {"ලොක්", "ලොක් කරන්න", "පීසී ලොක් කරන්න"}:
        return _action("lock_pc", {})
    if re.search(r"^(shutdown|shutdown pc|turn off pc|power off)$", low) or low in {"ෂට්ඩවුන්", "පීසී ඕෆ් කරන්න"}:
        return _action("shutdown_pc", {})
    if re.search(r"^(restart|restart pc|reboot|reboot pc)$", low) or low in {"රීස්ටාර්ට්", "රීස්ටාර්ට් කරන්න"}:
        return _action("restart_pc", {})
    if re.search(r"^(cancel shutdown|abort shutdown|stop shutdown)$", low):
        return _action("cancel_shutdown", {})

    # --- Web Search & YouTube (Online tools) ---
    m = re.match(r"^(?:search google for|google search|search for|search|google)\s+(.+)$", low)
    if m:
        return _action("web_search", {"query": m.group(1).strip()})
    m = re.match(r"^(?:youtube|search youtube for|play on youtube)\s+(.+)$", low)
    if m:
        return _action("play_youtube", {"query": m.group(1).strip()})

    # --- Email ---
    if re.search(r"^(check email|check emails|read email|read emails|my emails|unread emails|inbox)$", low) or low in {"ඊමේල්", "ඊමේල් බලන්න", "මගේ ඊමේල්"}:
        return _action("read_emails", {"limit": 5})

    m = re.match(
        r"^send\s+(?:an\s+)?email\s+to\s+(\S+@\S+)(?:\s+subject\s+(.+?))?(?:\s+(?:body|message|saying)\s+(.+))?$",
        raw,
        flags=re.IGNORECASE,
    )
    if m:
        return _action(
            "send_email",
            {
                "to": m.group(1).strip(),
                "subject": (m.group(2) or "Message from AI Agent").strip(),
                "body": (m.group(3) or "").strip(),
            },
        )

    # --- Notes (Offline) ---
    m = re.match(r"^(?:add note|take note|save note|note|නෝට්)\s*[:\-]?\s+(.+)$", raw, flags=re.IGNORECASE)
    if m:
        return _action("add_note", {"text": m.group(1).strip()})
    if re.search(r"^(list notes|show notes|my notes|read notes|notes)$", low) or low in {"නෝට්ස්", "මගේ නෝට්ස්"}:
        return _action("list_notes", {})

    # --- Help ---
    if low in {"help", "commands", "what can you do", "උදව්", "මොනවද කරන්න පුළුවන්"}:
        return _action("show_help", {})

    return None
