"""Lightweight Mobile Web Remote server for controlling the PC AI Agent from Android/iPhone.

Zero extra dependencies (Python stdlib http.server + threading).
Works over home Wi-Fi or Phone Mobile Hotspot (100% offline-capable).
Protected by a 4-digit PIN.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional

from agent.core import AgentResponse, HybridAgent


def get_local_ip() -> str:
    """Detect the PC's LAN / Mobile Hotspot IPv4 address without sending network traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def generate_pin() -> str:
    return f"{secrets.randbelow(9000) + 1000}"


MOBILE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<meta name="theme-color" content="#111622">
<title>PC AI Remote</title>
<style>
  :root {
    --bg: #0f1219; --card: #1b212e; --bar: #171b24; --accent: #1f8a70;
    --blue: #234e70; --warn: #f59e0b; --danger: #a33b3b; --text: #f3f4f6; --muted: #9ca3af;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: system-ui, -apple-system, sans-serif;
    background: var(--bg); color: var(--text); height: 100dvh;
    display: flex; flex-direction: column;
  }
  header {
    background: var(--bar); padding: 12px 14px;
    display: flex; align-items: center; justify-content: space-between;
    border-bottom: 1px solid #232a38; gap: 8px;
  }
  .title { font-weight: 700; font-size: 16px; display: flex; align-items: center; gap: 8px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--muted); display: inline-block; }
  .dot.on { background: #22c55e; }
  .dot.off { background: var(--warn); }
  .hdr-btns { display: flex; gap: 6px; align-items: center; }
  button {
    border: 0; border-radius: 10px; color: #fff; font-weight: 600;
    background: #232a38; padding: 8px 10px; font-size: 12px; cursor: pointer;
  }
  button:active { opacity: 0.8; transform: scale(0.98); }
  .mode-row {
    display: flex; gap: 6px; padding: 8px 12px; background: #141821;
    border-bottom: 1px solid #1f2633;
  }
  .mode-row button { flex: 1; padding: 8px 4px; }
  .mode-row button.active { background: #2c4b7e; }
  #chat {
    flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .msg {
    max-width: 86%; padding: 10px 12px; border-radius: 14px; font-size: 14px;
    line-height: 1.4; white-space: pre-wrap; word-break: break-word;
  }
  .msg.user { align-self: flex-end; background: var(--blue); border-bottom-right-radius: 4px; }
  .msg.agent { align-self: flex-start; background: var(--card); border-bottom-left-radius: 4px; }
  .badge { font-size: 10px; font-weight: 700; color: #93c5fd; margin-bottom: 3px; display: block; text-transform: uppercase; }
  #confirm {
    display: none; background: #2c2214; border-top: 1px solid #c48a2c;
    padding: 10px 12px; gap: 8px; flex-direction: column;
  }
  #confirm-btns { display: flex; gap: 8px; }
  #confirm-btns button { flex: 1; padding: 10px; }
  .quick {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px;
    padding: 8px 10px; background: #141821; border-top: 1px solid #1f2633;
  }
  .quick button { padding: 10px 4px; font-size: 12px; border-radius: 10px; }
  .composer {
    display: flex; gap: 8px; padding: 10px; background: var(--bar);
    border-top: 1px solid #232a38; align-items: center;
  }
  input {
    flex: 1; background: #0f1219; color: var(--text); border: 1px solid #30394d;
    border-radius: 12px; padding: 12px; font-size: 15px; outline: none;
  }
  .mic { background: #2c4b7e; padding: 12px 14px; font-size: 16px; border-radius: 12px; }
  .mic.listening { background: #b03a2e; }
  .send { background: var(--accent); padding: 12px 16px; font-size: 14px; border-radius: 12px; }
  #pin-screen {
    position: fixed; inset: 0; background: var(--bg);
    display: none; align-items: center; justify-content: center; padding: 24px; z-index: 20;
  }
  .pin-box {
    background: var(--card); padding: 24px; border-radius: 16px; width: 100%; max-width: 320px;
    display: flex; flex-direction: column; gap: 12px; text-align: center;
  }
  .err { color: #f87171; font-size: 13px; min-height: 18px; }
</style>
</head>
<body>
<header>
  <div class="title"><span id="dot" class="dot"></span> PC AI Remote</div>
  <div class="hdr-btns">
    <button id="lang-btn" onclick="toggleLang()">si-LK</button>
    <button id="tts-btn" onclick="toggleTTS()">Voice ON</button>
  </div>
</header>

<div class="mode-row">
  <button id="m-offline" onclick="setMode('offline')">Offline</button>
  <button id="m-auto" onclick="setMode('auto')">Auto</button>
  <button id="m-online" onclick="setMode('online')">Online</button>
</div>

<div id="chat"></div>

<div id="confirm">
  <div id="confirm-text" style="font-size:13px;white-space:pre-wrap;"></div>
  <div id="confirm-btns">
    <button style="background:#1f8a70" onclick="sendConfirm(true)">Confirm</button>
    <button style="background:#a33b3b" onclick="sendConfirm(false)">Cancel</button>
  </div>
</div>

<div class="quick">
  <button onclick="sendCmd('play music')">🎵 Music</button>
  <button onclick="sendCmd('pause')">⏸ Pause</button>
  <button onclick="sendCmd('volume up')">🔊 Vol +</button>
  <button onclick="sendCmd('volume down')">🔉 Vol -</button>
  <button onclick="sendCmd('mute')">🔇 Mute</button>
  <button onclick="sendCmd('list movies')">🎬 Films</button>
  <button onclick="sendCmd('ram')">💻 RAM</button>
  <button onclick="sendCmd('lock pc')">🔒 Lock</button>
</div>

<div class="composer">
  <button id="mic-btn" class="mic" onclick="startMic()" title="Speak">🎤</button>
  <input id="input" type="text" placeholder="Type or tap mic..." onkeydown="if(event.key==='Enter')sendInput()">
  <button class="send" onclick="sendInput()">Send</button>
</div>

<div id="pin-screen">
  <div class="pin-box">
    <h3 style="margin:0">PC AI Remote</h3>
    <div style="color:var(--muted);font-size:13px">Enter the 4-digit PIN shown on your PC</div>
    <input id="pin-input" type="tel" maxlength="8" placeholder="PIN" style="text-align:center;font-size:20px;letter-spacing:4px">
    <div id="pin-err" class="err"></div>
    <button style="background:var(--accent);padding:12px;font-size:15px" onclick="savePin()">Connect</button>
  </div>
</div>

<script>
let pin = new URLSearchParams(location.search).get('pin') || localStorage.getItem('agent_pin') || '';
if (pin) localStorage.setItem('agent_pin', pin);
let voiceLang = localStorage.getItem('agent_voice_lang') || 'si-LK';
document.getElementById('lang-btn').textContent = voiceLang;

function showPin(msg='') {
  document.getElementById('pin-err').textContent = msg;
  document.getElementById('pin-screen').style.display = 'flex';
}
function hidePin() { document.getElementById('pin-screen').style.display = 'none'; }

function savePin() {
  pin = document.getElementById('pin-input').value.trim();
  if (!pin) return;
  localStorage.setItem('agent_pin', pin);
  loadState();
}

function toggleLang() {
  voiceLang = voiceLang === 'si-LK' ? 'en-US' : 'si-LK';
  localStorage.setItem('agent_voice_lang', voiceLang);
  document.getElementById('lang-btn').textContent = voiceLang;
}

async function api(path, body=null) {
  const opts = { headers: { 'X-Agent-Pin': pin, 'Content-Type': 'application/json' } };
  if (body !== null) { opts.method = 'POST'; opts.body = JSON.stringify(body); }
  const res = await fetch(path, opts);
  if (res.status === 401) { showPin('Invalid PIN'); throw new Error('401'); }
  return res.json();
}

function addMsg(role, text, badge='') {
  if (!text) return;
  const chat = document.getElementById('chat');
  const div = document.createElement('div');
  div.className = 'msg ' + role;
  if (badge && role === 'agent') {
    const b = document.createElement('span');
    b.className = 'badge'; b.textContent = badge; div.appendChild(b);
  }
  const t = document.createTextNode(text);
  div.appendChild(t);
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
}

function applyState(s) {
  hidePin();
  const dot = document.getElementById('dot');
  dot.className = 'dot ' + (s.online ? 'on' : 'off');
  ['offline', 'auto', 'online'].forEach(m => {
    document.getElementById('m-' + m).classList.toggle('active', s.mode === m);
  });
  const tts = document.getElementById('tts-btn');
  tts.textContent = s.tts_enabled ? 'Voice ON' : 'Muted';
  tts.style.background = s.tts_enabled ? '#1f8a70' : '#7f1d1d';
  const conf = document.getElementById('confirm');
  if (s.pending) {
    conf.style.display = 'flex';
    document.getElementById('confirm-text').textContent = 'Confirm:\n' + s.pending;
  } else {
    conf.style.display = 'none';
  }
}

async function loadState() {
  if (!pin) { showPin(); return; }
  try {
    const s = await api('/api/state');
    applyState(s);
    const chat = document.getElementById('chat');
    chat.innerHTML = '';
    (s.messages || []).forEach(m => addMsg(m.role === 'user' ? 'user' : 'agent', m.content));
    if (!s.messages || s.messages.length === 0) {
      addMsg('agent', 'Connected! Tap the mic or use the quick buttons below.', 'SYSTEM');
    }
  } catch (e) {}
}

async function sendCmd(text) {
  const clean = (text || '').trim();
  if (!clean) return;
  addMsg('user', clean);
  try {
    const r = await api('/api/command', { text: clean });
    addMsg('agent', r.reply, r.mode_used);
    applyState(r);
  } catch (e) {}
}

function sendInput() {
  const inp = document.getElementById('input');
  const text = inp.value.trim();
  if (!text) return;
  inp.value = '';
  sendCmd(text);
}

async function sendConfirm(approved) {
  try {
    const r = await api('/api/confirm', { approved });
    addMsg('agent', r.reply, r.mode_used);
    applyState(r);
  } catch (e) {}
}

async function setMode(mode) {
  try {
    const r = await api('/api/mode', { mode });
    addMsg('agent', r.reply, 'SYSTEM');
    applyState(r);
  } catch (e) {}
}

async function toggleTTS() {
  try {
    const r = await api('/api/tts', {});
    applyState(r);
  } catch (e) {}
}

function startMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = document.getElementById('mic-btn');
  if (!SR) {
    document.getElementById('input').focus();
    addMsg('agent', 'Browser mic unavailable on HTTP. Tap the text box and use your Android keyboard mic (Gboard 🎤) for Sinhala/English voice!', 'SYSTEM');
    return;
  }
  const rec = new SR();
  rec.lang = voiceLang;
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  btn.classList.add('listening');
  rec.onresult = (ev) => {
    const text = ev.results[0][0].transcript;
    sendCmd(text);
  };
  rec.onerror = () => {
    btn.classList.remove('listening');
    document.getElementById('input').focus();
    addMsg('agent', 'Mic blocked by HTTP browser policy — tap the text box and use Gboard keyboard 🎤 mic (works in Sinhala & English)!', 'SYSTEM');
  };
  rec.onend = () => btn.classList.remove('listening');
  try { rec.start(); } catch (e) { btn.classList.remove('listening'); }
}

loadState();
</script>
</body>
</html>
"""


class MobileRemoteServer:
    """Embedded PIN-protected HTTP server exposing HybridAgent to a phone on the LAN/Hotspot."""

    def __init__(
        self,
        agent: HybridAgent,
        port: int = 8765,
        pin: str = "",
        on_activity: Optional[Callable[[str, AgentResponse], None]] = None,
    ) -> None:
        self.agent = agent
        self.port = int(port)
        self.pin = (pin or "").strip() or generate_pin()
        self.on_activity = on_activity
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return self._server is not None

    @property
    def actual_port(self) -> int:
        if self._server is not None:
            return int(self._server.server_address[1])
        return self.port

    def url(self, include_pin: bool = False) -> str:
        ip = get_local_ip()
        base = f"http://{ip}:{self.actual_port}"
        return f"{base}/?pin={self.pin}" if include_pin else base

    def _state_payload(self) -> Dict[str, Any]:
        return {
            "online": self.agent.is_effectively_online(),
            "mode": self.agent.config.agent_mode,
            "tts_enabled": self.agent.config.tts_enabled,
            "pending": self.agent.pending_action.summary if self.agent.pending_action else None,
            "messages": list(self.agent.history[-20:]),
        }

    def start(self) -> str:
        if self._server is not None:
            return self.url(include_pin=True)

        remote = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args) -> None:
                return  # Keep console clean

            def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _is_authorized(self) -> bool:
                provided = self.headers.get("X-Agent-Pin", "").strip()
                if not provided:
                    qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    provided = (qs.get("pin", [""])[0] or "").strip()
                return bool(provided) and hmac.compare_digest(provided, remote.pin)

            def _read_json(self) -> Dict[str, Any]:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 65536:
                        return {}
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                    return data if isinstance(data, dict) else {}
                except (ValueError, json.JSONDecodeError):
                    return {}

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path in {"/", "/index.html"}:
                    raw = MOBILE_HTML.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                if parsed.path == "/api/state":
                    if not self._is_authorized():
                        self._send_json(401, {"error": "Unauthorized"})
                        return
                    self._send_json(200, remote._state_payload())
                    return

                self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if not self._is_authorized():
                    self._send_json(401, {"error": "Unauthorized"})
                    return

                parsed = urllib.parse.urlparse(self.path)
                body = self._read_json()

                if parsed.path == "/api/command":
                    text = str(body.get("text", "")).strip()
                    resp = remote.agent.process(text)
                    if resp.speak and resp.text:
                        remote.agent.voice.speak_async(resp.text, online=remote.agent.is_effectively_online())
                    if remote.on_activity:
                        remote.on_activity(text, resp)
                    payload = remote._state_payload()
                    payload["reply"] = resp.text
                    payload["mode_used"] = resp.mode_used
                    self._send_json(200, payload)
                    return

                if parsed.path == "/api/confirm":
                    approved = bool(body.get("approved", False))
                    resp = remote.agent.confirm_pending(approved)
                    if resp.speak and resp.text:
                        remote.agent.voice.speak_async(resp.text, online=remote.agent.is_effectively_online())
                    if remote.on_activity:
                        remote.on_activity("Confirm" if approved else "Cancel", resp)
                    payload = remote._state_payload()
                    payload["reply"] = resp.text
                    payload["mode_used"] = resp.mode_used
                    self._send_json(200, payload)
                    return

                if parsed.path == "/api/mode":
                    mode = str(body.get("mode", "auto")).lower()
                    reply = remote.agent.set_mode(mode)
                    payload = remote._state_payload()
                    payload["reply"] = reply
                    self._send_json(200, payload)
                    return

                if parsed.path == "/api/tts":
                    new_val = not remote.agent.config.tts_enabled
                    remote.agent.config.tts_enabled = new_val
                    remote.agent.config.save()
                    remote.agent.voice.tts_enabled = new_val
                    if not new_val:
                        remote.agent.voice.stop()
                    self._send_json(200, remote._state_payload())
                    return

                self._send_json(404, {"error": "Not found"})

        self._server = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.url(include_pin=True)

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
            self._thread = None
