"""Instant rule-based command router (0 ms latency, 0 MB extra RAM).

Handles common English and Singlish PC commands directly without calling an LLM.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

CommandIntent = Dict[str, Any]


def _action(tool: str, args: Optional[Dict[str, Any]] = None, reply: str = "") -> CommandIntent:
    return {"type": "action", "tool": tool, "args": args or {}, "reply": reply}


def route_command(text: str) -> Optional[CommandIntent]:
    """Match common direct commands; return None if an LLM should handle it."""
    raw = text.strip()
    if not raw:
        return None
    low = raw.lower().strip(" .!?")

    # --- Mode toggles ---
    if re.search(r"^(go offline|offline mode|switch to offline|turn off online|offline yanna|offline karanna)$", low):
        return _action("set_mode", {"mode": "offline"})
    if re.search(r"^(go online|online mode|switch to online|turn on online|online enna|online karanna)$", low):
        return _action("set_mode", {"mode": "online"})
    if re.search(r"^(auto mode|switch to auto|mode auto)$", low):
        return _action("set_mode", {"mode": "auto"})
    if re.search(r"^(mode|status|what mode|check mode|online da|offline da)$", low):
        return _action("get_status", {})

    # --- Time & Date ---
    if re.search(r"\b(what('s| is) the time|current time|time now|velawa kiyada|welawa kiyada)\b", low) or low == "time":
        return _action("get_time", {})
    if re.search(r"\b(what('s| is) the date|today'?s date|date today|ada dawasa)\b", low) or low == "date":
        return _action("get_date", {})

    # --- Music Controls ---
    if re.search(r"^(pause|pause music|pause song|music pause)$", low):
        return _action("pause_music", {})
    if re.search(r"^(resume|resume music|unpause|continue music|play again)$", low):
        return _action("resume_music", {})
    if re.search(r"^(stop music|stop song|stop playing|music stop)$", low):
        return _action("stop_music", {})
    if re.search(r"^(next|next song|next track|skip|skip song|ilaga sinduwa)$", low):
        return _action("next_music", {})
    if re.search(r"^(prev|previous|previous song|previous track|kalin sinduwa)$", low):
        return _action("previous_music", {})
    if re.search(r"^(list music|list songs|my songs|show songs|show music)$", low):
        return _action("list_music", {})

    # Play music with optional query
    m = re.match(r"^(?:play music|play song|play|sinduwak danna)\s*(.*)$", low)
    if m:
        query = m.group(1).strip()
        if query in {"", "music", "song", "a song", "songs", "some music", "my music"}:
            return _action("play_music", {"query": ""})
        if re.search(r"\bon youtube\b$", query):
            yt_q = re.sub(r"\s*on youtube$", "", query).strip()
            return _action("play_youtube", {"query": yt_q})
        return _action("play_music", {"query": query})

    m = re.match(r"^(.+?)\s+(?:play karanna|danna)$", low)
    if m and any(k in m.group(1) for k in ("music", "song", "sindu", "sinduwa")):
        cleaned = re.sub(r"\b(music|song|sindu|sinduwa|sinduwak)\b", "", m.group(1)).strip()
        return _action("play_music", {"query": cleaned})

    # --- App Open / Close ---
    m = re.match(r"^(?:open|launch|start|run)\s+(.+)$", low)
    if m:
        target = m.group(1).strip()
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

    m = re.match(r"^(.+?)\s+(?:open karanna|launch karanna)$", low)
    if m:
        return _action("open_app", {"name": m.group(1).strip()})

    m = re.match(r"^(?:close|kill|quit|exit app)\s+(.+)$", low)
    if m:
        app_name = m.group(1).strip()
        if app_name not in {"agent", "this", "window", "yourself"}:
            return _action("close_app", {"name": app_name})

    # --- Volume Controls ---
    if re.search(r"^(mute|unmute|mute volume|volume mute|sound off)$", low):
        return _action("volume_mute", {})
    if re.search(r"^(volume up|increase volume|louder|turn up volume|sound wadi karanna)$", low):
        return _action("volume_up", {"steps": 5})
    if re.search(r"^(volume down|decrease volume|quieter|lower volume|turn down volume|sound adu karanna)$", low):
        return _action("volume_down", {"steps": 5})

    # --- System Info & Power ---
    if re.search(r"\b(battery|ram|cpu|system info|pc status|system status|memory usage|disk space)\b", low):
        return _action("system_info", {})
    if re.search(r"^(take screenshot|screenshot|capture screen)$", low):
        return _action("take_screenshot", {})
    if re.search(r"^(lock pc|lock screen|lock computer|lock)$", low):
        return _action("lock_pc", {})
    if re.search(r"^(shutdown|shutdown pc|turn off pc|power off)$", low):
        return _action("shutdown_pc", {})
    if re.search(r"^(restart|restart pc|reboot|reboot pc)$", low):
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
    if re.search(r"^(check email|check emails|read email|read emails|my emails|unread emails|inbox)$", low):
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
    m = re.match(r"^(?:add note|take note|save note|note)\s*[:\-]?\s+(.+)$", raw, flags=re.IGNORECASE)
    if m:
        return _action("add_note", {"text": m.group(1).strip()})
    if re.search(r"^(list notes|show notes|my notes|read notes|notes)$", low):
        return _action("list_notes", {})

    # --- Help ---
    if low in {"help", "commands", "what can you do"}:
        return _action("show_help", {})

    return None
