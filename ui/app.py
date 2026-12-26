"""Modern dark-mode Desktop GUI (Chat + Voice + Online/Offline Switch)."""

from __future__ import annotations

import datetime
import threading
from typing import Optional

import customtkinter as ctk

from agent.core import AgentResponse, HybridAgent
from agent.mobile_remote import MobileRemoteServer
from agent.telegram_bot import TelegramBotRemote
from config import AgentConfig
from ui.clipboard import attach_copy_menu, copy_text_to_clipboard, enable_entry_clipboard
from ui.settings_window import SettingsWindow


MODE_BADGE_COLORS = {
    "fast": ("#2b5b84", "FAST"),
    "online": ("#1f8a70", "ONLINE AI"),
    "offline": ("#b07d2b", "OFFLINE AI"),
    "system": ("#4b5563", "SYSTEM"),
}


class AgentApp(ctk.CTk):
    def __init__(self, agent: Optional[HybridAgent] = None) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.agent = agent or HybridAgent()
        self.listening = False
        self.busy = False
        self.remote: Optional[MobileRemoteServer] = None
        self.telegram: Optional[TelegramBotRemote] = None
        self._tg_status_text = "Stopped"
        self._tg_status_lbl: Optional[ctk.CTkLabel] = None
        self._tg_uid_lbl: Optional[ctk.CTkLabel] = None
        self._tg_toggle_btn: Optional[ctk.CTkButton] = None
        self._remote_win: Optional[ctk.CTkToplevel] = None

        self.title("PC AI Agent — Hybrid Offline & Online")
        self.geometry("820x680")
        self.minsize(700, 520)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_header()
        self._build_chat_area()
        self._build_confirm_banner()
        self._build_quick_actions()
        self._build_input_bar()

        self._refresh_status_badge()
        self.after(12000, self._periodic_status_check)

        eff = "ONLINE" if self.agent.is_effectively_online() else "OFFLINE"
        self._append_message(
            "agent",
            f"Hey machan! I'm ready ({eff} mode).\n"
            "Try: 'open chrome', 'play music', 'ram', 'note test', 'go offline', 'check emails', or tap the Mic button!",
            mode_used="system",
        )

        if self.agent.config.telegram_autostart and self.agent.config.telegram_bot_token:
            self.after(400, lambda: self._start_telegram(silent_missing=True))

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, corner_radius=0, fg_color="#171b24", height=60)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=16, pady=10)

        ctk.CTkLabel(left, text="PC AI Agent", font=ctk.CTkFont(size=18, weight="bold")).pack(side="left")

        self.status_dot = ctk.CTkLabel(
            left,
            text="  ● CHECKING",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#9ca3af",
        )
        self.status_dot.pack(side="left", padx=(10, 0))

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=14, pady=10)

        self.mode_switch = ctk.CTkSegmentedButton(
            right,
            values=["Offline", "Auto", "Online"],
            command=self._on_mode_change,
            width=195,
        )
        self.mode_switch.set(self.agent.config.agent_mode.capitalize())
        self.mode_switch.pack(side="left", padx=(0, 8))

        self.tts_btn = ctk.CTkButton(
            right,
            text="Voice ON" if self.agent.config.tts_enabled else "Muted",
            width=74,
            fg_color="#1f8a70" if self.agent.config.tts_enabled else "#7f1d1d",
            hover_color="#25a485" if self.agent.config.tts_enabled else "#991b1b",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._toggle_tts,
        )
        self.tts_btn.pack(side="left", padx=(0, 6))

        self.remote_btn = ctk.CTkButton(
            right,
            text="Phone",
            width=58,
            fg_color="#2a3140",
            hover_color="#3b4559",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._open_mobile_remote,
        )
        self.remote_btn.pack(side="left", padx=(0, 6))

        ctk.CTkButton(right, text="⚙", width=36, fg_color="#2a3140", command=self._open_settings).pack(side="left")

    def _build_chat_area(self) -> None:
        self.chat_scroll = ctk.CTkScrollableFrame(self, fg_color="#0f1219", corner_radius=0)
        self.chat_scroll.pack(fill="both", expand=True, padx=0, pady=0)

    def _build_confirm_banner(self) -> None:
        self.confirm_frame = ctk.CTkFrame(
            self, fg_color="#2c2214", corner_radius=10, border_width=1, border_color="#c48a2c"
        )
        self.confirm_label = ctk.CTkLabel(
            self.confirm_frame,
            text="",
            justify="left",
            wraplength=470,
            font=ctk.CTkFont(size=12),
        )
        self.confirm_label.pack(side="left", padx=12, pady=10, fill="x", expand=True)

        btn_box = ctk.CTkFrame(self.confirm_frame, fg_color="transparent")
        btn_box.pack(side="right", padx=10, pady=8)
        ctk.CTkButton(btn_box, text="Cancel", width=78, fg_color="#a33b3b", command=lambda: self._resolve_confirm(False)).pack(
            side="right", padx=(6, 0)
        )
        ctk.CTkButton(btn_box, text="Confirm", width=86, fg_color="#1f8a70", command=lambda: self._resolve_confirm(True)).pack(
            side="right"
        )

    def _build_quick_actions(self) -> None:
        self.quick_bar = ctk.CTkFrame(self, fg_color="#141821", corner_radius=0)
        self.quick_bar.pack(fill="x", padx=0, pady=(0, 0))
        chips = [
            ("Chrome", "open chrome"),
            ("Music", "play music"),
            ("Pause", "pause"),
            ("Next", "next"),
            ("RAM", "system info"),
            ("Emails", "check emails"),
            ("Status", "status"),
            ("Help", "help"),
        ]
        for label, cmd in chips:
            ctk.CTkButton(
                self.quick_bar,
                text=label,
                height=26,
                width=74,
                corner_radius=12,
                fg_color="#232a38",
                hover_color="#313b50",
                font=ctk.CTkFont(size=11),
                command=lambda c=cmd: self._send_text(c),
            ).pack(side="left", padx=4, pady=6, expand=True)

    def _build_input_bar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="#171b24", corner_radius=0, height=66)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        self.entry = ctk.CTkEntry(
            bar,
            placeholder_text="Type or paste a command... (Right-click or Ctrl+V)",
            height=40,
            font=ctk.CTkFont(size=13),
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(14, 8), pady=12)
        self.entry.bind("<Return>", lambda _e: self._on_send_clicked())
        enable_entry_clipboard(self.entry)

        self.mic_btn = ctk.CTkButton(
            bar,
            text="🎤 Speak",
            width=92,
            height=40,
            fg_color="#2c4b7e",
            hover_color="#3a609e",
            command=self._on_mic_clicked,
        )
        self.mic_btn.pack(side="left", padx=(0, 8), pady=12)

        self.send_btn = ctk.CTkButton(
            bar,
            text="Send",
            width=76,
            height=40,
            fg_color="#1f8a70",
            hover_color="#25a485",
            command=self._on_send_clicked,
        )
        self.send_btn.pack(side="right", padx=(0, 14), pady=12)

    def _append_message(self, role: str, text: str, mode_used: str = "system") -> None:
        if not text:
            return
        timestamp = datetime.datetime.now().strftime("%H:%M")
        row = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=5)

        if role == "user":
            bubble = ctk.CTkFrame(row, fg_color="#234e70", corner_radius=12)
            bubble.pack(side="right", anchor="e", padx=(90, 2))
            msg_lbl = ctk.CTkLabel(
                bubble,
                text=text,
                justify="left",
                wraplength=460,
                font=ctk.CTkFont(size=13),
                text_color="#f3f4f6",
            )
            msg_lbl.pack(padx=12, pady=(8, 2), anchor="w")
            ctk.CTkLabel(
                bubble,
                text=f"You • {timestamp}",
                font=ctk.CTkFont(size=10),
                text_color="#b6d0e6",
            ).pack(padx=12, pady=(0, 6), anchor="e")
            attach_copy_menu(bubble, lambda t=text: t, self)
            attach_copy_menu(msg_lbl, lambda t=text: t, self)
        else:
            bubble = ctk.CTkFrame(row, fg_color="#1b212e", corner_radius=12)
            bubble.pack(side="left", anchor="w", padx=(2, 90))
            badge_color, badge_text = MODE_BADGE_COLORS.get(mode_used, ("#4b5563", "SYSTEM"))
            meta = ctk.CTkFrame(bubble, fg_color="transparent")
            meta.pack(fill="x", padx=10, pady=(6, 0))
            badge_pill = ctk.CTkFrame(meta, fg_color=badge_color, corner_radius=6)
            badge_pill.pack(side="left")
            ctk.CTkLabel(
                badge_pill,
                text=badge_text,
                font=ctk.CTkFont(size=9, weight="bold"),
                text_color="#ffffff",
            ).pack(padx=6, pady=1)
            ctk.CTkLabel(
                meta,
                text=f" {timestamp}",
                font=ctk.CTkFont(size=10),
                text_color="#9ca3af",
            ).pack(side="left", padx=(4, 0))
            copy_btn = ctk.CTkButton(
                meta,
                text="Copy",
                width=42,
                height=18,
                corner_radius=5,
                fg_color="#2a3140",
                hover_color="#3b4559",
                font=ctk.CTkFont(size=9),
            )
            copy_btn.configure(command=lambda t=text, b=copy_btn: self._copy_bubble_text(t, b))
            copy_btn.pack(side="right", padx=(12, 0))
            msg_lbl = ctk.CTkLabel(
                bubble,
                text=text,
                justify="left",
                wraplength=490,
                font=ctk.CTkFont(size=13),
                text_color="#e5e7eb",
            )
            msg_lbl.pack(padx=12, pady=(4, 8), anchor="w")
            attach_copy_menu(bubble, lambda t=text: t, self)
            attach_copy_menu(msg_lbl, lambda t=text: t, self)

        self.after(40, lambda: self.chat_scroll._parent_canvas.yview_moveto(1.0))

    def _copy_bubble_text(self, text: str, btn: ctk.CTkButton) -> None:
        copy_text_to_clipboard(self, text)
        btn.configure(text="Copied")
        self.after(1200, lambda: btn.configure(text="Copy") if btn.winfo_exists() else None)

    def _show_confirm(self, summary: str) -> None:
        self.confirm_label.configure(text=f"⚠ Confirm Action\n{summary}")
        self.confirm_frame.pack(fill="x", padx=12, pady=(6, 6), before=self.quick_bar)

    def _hide_confirm(self) -> None:
        self.confirm_frame.pack_forget()

    def _refresh_status_badge(self) -> None:
        online = self.agent.is_effectively_online()
        mode = self.agent.config.agent_mode
        if online:
            label = "● ONLINE" if mode == "online" else "● AUTO (ONLINE)"
            color = "#22c55e"
        else:
            label = "● OFFLINE" if mode == "offline" else "● AUTO (OFFLINE)"
            color = "#f59e0b"
        self.status_dot.configure(text=f"  {label}", text_color=color)
        self.mode_switch.set(mode.capitalize())

    def _periodic_status_check(self) -> None:
        self._refresh_status_badge()
        self.after(12000, self._periodic_status_check)

    def _on_mode_change(self, selected: str) -> None:
        msg = self.agent.set_mode(selected.lower())
        self._refresh_status_badge()
        self._append_message("agent", msg, mode_used="system")

    def _refresh_tts_btn(self) -> None:
        on = self.agent.config.tts_enabled
        self.tts_btn.configure(
            text="Voice ON" if on else "Muted",
            fg_color="#1f8a70" if on else "#7f1d1d",
            hover_color="#25a485" if on else "#991b1b",
        )

    def _toggle_tts(self) -> None:
        new_val = not self.agent.config.tts_enabled
        self.agent.config.tts_enabled = new_val
        self.agent.config.save()
        self.agent.voice.tts_enabled = new_val
        if not new_val:
            self.agent.voice.stop()
        self._refresh_tts_btn()

    def _open_settings(self) -> None:
        def _apply(updated: AgentConfig) -> None:
            old_tg_token = self.agent.config.telegram_bot_token
            old_tg_uid = self.agent.config.telegram_allowed_user_id
            was_running = self.telegram is not None and self.telegram.is_running
            self.agent.reload_config(updated)
            self._refresh_tts_btn()
            self._refresh_status_badge()
            self._append_message("agent", "Settings saved!", mode_used="system")
            if was_running or (updated.telegram_autostart and updated.telegram_bot_token):
                if not updated.telegram_bot_token:
                    self._stop_telegram(announce=False)
                elif (
                    not was_running
                    or old_tg_token != updated.telegram_bot_token
                    or old_tg_uid != updated.telegram_allowed_user_id
                ):
                    self._stop_telegram(announce=False)
                    self._start_telegram(silent_missing=True)
            self._refresh_tg_popup_controls()

        SettingsWindow(self, self.agent.config, on_save=_apply)

    def _on_close(self) -> None:
        if self.remote is not None:
            self.remote.stop()
        if self.telegram is not None:
            self.telegram.stop()
        self.agent.voice.stop()
        self.destroy()

    def _refresh_remote_btn(self) -> None:
        tg_on = self.telegram is not None and self.telegram.is_running
        web_on = self.remote is not None and self.remote.is_running
        if tg_on:
            self.remote_btn.configure(fg_color="#1f8a70", text="TG ON")
        elif web_on:
            self.remote_btn.configure(fg_color="#1f8a70", text="Phone ON")
        else:
            self.remote_btn.configure(fg_color="#2a3140", text="Phone")

    def _refresh_tg_popup_controls(self) -> None:
        tg_on = self.telegram is not None and self.telegram.is_running
        if self._tg_status_lbl is not None and self._tg_status_lbl.winfo_exists():
            color = "#22c55e" if tg_on else "#9ca3af"
            if "failed" in self._tg_status_text.lower() or "invalid" in self._tg_status_text.lower():
                color = "#ef4444"
            self._tg_status_lbl.configure(text=self._tg_status_text, text_color=color)
        if self._tg_uid_lbl is not None and self._tg_uid_lbl.winfo_exists():
            tg_uid = (self.agent.config.telegram_allowed_user_id or "").strip()
            uid_note = f"Locked to User ID: {tg_uid}" if tg_uid else "User ID blank (message bot once to see your ID)"
            self._tg_uid_lbl.configure(text=uid_note)
        if self._tg_toggle_btn is not None and self._tg_toggle_btn.winfo_exists():
            if tg_on:
                self._tg_toggle_btn.configure(text="Stop Bot", fg_color="#a33b3b")
            else:
                self._tg_toggle_btn.configure(text="Start Bot", fg_color="#1f8a70")

    def _on_telegram_status(self, message: str) -> None:
        def _sync() -> None:
            self._tg_status_text = message
            self._refresh_remote_btn()
            self._refresh_tg_popup_controls()
            self._append_message("agent", message, mode_used="system")

        self.after(0, _sync)

    def _on_telegram_activity(self, user_text: str, resp: AgentResponse) -> None:
        def _sync() -> None:
            self._append_message("user", f"[TG] {user_text}")
            if resp.pending_action is not None:
                self._append_message("agent", resp.text, mode_used=resp.mode_used)
                self._show_confirm(resp.pending_action.summary)
            else:
                self._hide_confirm()
                self._append_message("agent", resp.text, mode_used=resp.mode_used)
            self._refresh_tts_btn()
            self._refresh_status_badge()

        self.after(0, _sync)

    def _start_telegram(self, silent_missing: bool = False) -> None:
        token = (self.agent.config.telegram_bot_token or "").strip()
        if not token:
            if not silent_missing:
                self._tg_status_text = "Add Bot Token in Settings first"
                self._refresh_tg_popup_controls()
                self._append_message(
                    "agent",
                    "Add your Telegram Bot Token in Settings (⚙) first, then click Start Bot.",
                    mode_used="system",
                )
            return
        if self.telegram is not None and self.telegram.is_running:
            return
        self.telegram = TelegramBotRemote(
            agent=self.agent,
            token=token,
            allowed_user_id=self.agent.config.telegram_allowed_user_id,
            on_activity=self._on_telegram_activity,
            on_status=self._on_telegram_status,
        )
        try:
            self._tg_status_text = "Connecting to Telegram..."
            self.telegram.start()
        except Exception as exc:
            self._tg_status_text = f"Telegram failed: {exc}"
            self._append_message("agent", self._tg_status_text, mode_used="system")
        self._refresh_remote_btn()
        self._refresh_tg_popup_controls()

    def _stop_telegram(self, announce: bool = True) -> None:
        if self.telegram is not None:
            self.telegram.stop()
            self.telegram = None
        self._tg_status_text = "Stopped"
        self._refresh_remote_btn()
        self._refresh_tg_popup_controls()
        if announce:
            self._append_message("agent", "Telegram Bot stopped.", mode_used="system")

    def _on_remote_activity(self, user_text: str, resp: AgentResponse) -> None:
        def _sync() -> None:
            self._append_message("user", f"[Phone] {user_text}")
            if resp.pending_action is not None:
                self._append_message("agent", resp.text, mode_used=resp.mode_used)
                self._show_confirm(resp.pending_action.summary)
            else:
                self._hide_confirm()
                self._append_message("agent", resp.text, mode_used=resp.mode_used)
            self._refresh_tts_btn()
            self._refresh_status_badge()

        self.after(0, _sync)

    def _open_mobile_remote(self) -> None:
        if self.remote is None or not self.remote.is_running:
            self.remote = MobileRemoteServer(
                agent=self.agent,
                port=self.agent.config.remote_port,
                pin=self.agent.config.remote_pin,
                on_activity=self._on_remote_activity,
            )
            try:
                full_url = self.remote.start()
            except OSError as exc:
                self._append_message("agent", f"Couldn't start Mobile Remote: {exc}", mode_used="system")
                full_url = ""
            else:
                if not self.agent.config.remote_pin:
                    self.agent.config.remote_pin = self.remote.pin
                    self.agent.config.save()
                self._refresh_remote_btn()
        else:
            full_url = self.remote.url(include_pin=True)

        if self._remote_win is not None and self._remote_win.winfo_exists():
            self._refresh_tg_popup_controls()
            self._remote_win.focus()
            return

        win = ctk.CTkToplevel(self)
        self._remote_win = win
        win.title("Phone Remote — Telegram & Local Web")
        win.geometry("440x430")
        win.resizable(False, False)
        win.transient(self)

        # --- Telegram Bot Remote (recommended) ---
        ctk.CTkLabel(
            win,
            text="Telegram Bot Remote (Recommended)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(pady=(14, 2))
        ctk.CTkLabel(
            win,
            text="Works over 4G / 5G / Wi-Fi / Bluetooth — no IP or Firewall needed!\nSupports Sinhala/English voice notes & inline buttons.",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
            justify="center",
        ).pack(pady=(0, 8))

        tg_box = ctk.CTkFrame(win, fg_color="#1b212e", corner_radius=10)
        tg_box.pack(fill="x", padx=20, pady=4)
        self._tg_status_lbl = ctk.CTkLabel(
            tg_box,
            text=self._tg_status_text,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#22c55e" if (self.telegram and self.telegram.is_running) else "#9ca3af",
            wraplength=360,
        )
        self._tg_status_lbl.pack(anchor="w", padx=14, pady=(10, 4))

        tg_uid = (self.agent.config.telegram_allowed_user_id or "").strip()
        uid_note = f"Locked to User ID: {tg_uid}" if tg_uid else "User ID blank (message bot once to see your ID)"
        self._tg_uid_lbl = ctk.CTkLabel(
            tg_box,
            text=uid_note,
            font=ctk.CTkFont(size=11),
            text_color="#93c5fd",
        )
        self._tg_uid_lbl.pack(anchor="w", padx=14, pady=(0, 8))

        tg_btns = ctk.CTkFrame(tg_box, fg_color="transparent")
        tg_btns.pack(fill="x", padx=14, pady=(0, 10))

        def _toggle_tg() -> None:
            if self.telegram is not None and self.telegram.is_running:
                self._stop_telegram()
            else:
                self._start_telegram()

        self._tg_toggle_btn = ctk.CTkButton(
            tg_btns,
            text="Stop Bot" if (self.telegram and self.telegram.is_running) else "Start Bot",
            fg_color="#a33b3b" if (self.telegram and self.telegram.is_running) else "#1f8a70",
            width=110,
            command=_toggle_tg,
        )
        self._tg_toggle_btn.pack(side="left")
        ctk.CTkButton(
            tg_btns,
            text="Open Settings",
            fg_color="#2a3140",
            width=120,
            command=self._open_settings,
        ).pack(side="right")

        # --- Local Wi-Fi / Hotspot Web Remote ---
        ctk.CTkLabel(
            win,
            text="Local Wi-Fi / Hotspot Web Remote",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(pady=(16, 4))

        base_url = self.remote.url(include_pin=False) if self.remote else "Unavailable"
        pin_text = self.remote.pin if self.remote else "-"
        info = ctk.CTkFrame(win, fg_color="#1b212e", corner_radius=10)
        info.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(info, text=f"URL:  {base_url}", font=ctk.CTkFont(size=12, weight="bold")).pack(
            anchor="w", padx=14, pady=(10, 2)
        )
        ctk.CTkLabel(info, text=f"PIN:  {pin_text}", font=ctk.CTkFont(size=13, weight="bold"), text_color="#22c55e").pack(
            anchor="w", padx=14, pady=(2, 10)
        )

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=(10, 14))

        def _stop_web() -> None:
            if self.remote is not None:
                self.remote.stop()
            self._refresh_remote_btn()
            self._append_message("agent", "Local Web Remote stopped.", mode_used="system")
            win.destroy()

        ctk.CTkButton(btns, text="Stop Web Remote", fg_color="#a33b3b", width=130, command=_stop_web).pack(side="left")
        ctk.CTkButton(
            btns,
            text="Copy Link + PIN",
            fg_color="#1f8a70",
            width=130,
            command=lambda: copy_text_to_clipboard(win, full_url) if full_url else None,
        ).pack(side="right")

    def _on_send_clicked(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._send_text(text)

    def _send_text(self, text: str) -> None:
        if self.busy:
            return
        self.busy = True
        self.send_btn.configure(state="disabled", text="...")
        self._append_message("user", text)

        def _worker() -> None:
            resp = self.agent.process(text)
            self.after(0, lambda: self._handle_response(resp))

        threading.Thread(target=_worker, daemon=True).start()

    def _resolve_confirm(self, approved: bool) -> None:
        self._hide_confirm()
        resp = self.agent.confirm_pending(approved)
        self._handle_response(resp)

    def _handle_response(self, resp: AgentResponse) -> None:
        self.busy = False
        self.send_btn.configure(state="normal", text="Send")
        self._refresh_status_badge()

        if resp.pending_action is not None:
            self._append_message("agent", resp.text, mode_used=resp.mode_used)
            self._show_confirm(resp.pending_action.summary)
        else:
            self._hide_confirm()
            self._append_message("agent", resp.text, mode_used=resp.mode_used)

        if resp.speak and resp.text:
            self.agent.voice.speak_async(resp.text, online=self.agent.is_effectively_online())

    def _on_mic_clicked(self) -> None:
        if self.listening or self.busy:
            return
        self.listening = True
        online = self.agent.is_effectively_online()
        self.mic_btn.configure(state="disabled", text="🎙 5s...", fg_color="#b03a2e")

        def _listen_worker() -> None:
            try:
                transcript = self.agent.voice.listen(online=online, duration_sec=5.0)
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._on_voice_error(e))
                return
            self.after(0, lambda t=transcript: self._on_voice_result(t))

        threading.Thread(target=_listen_worker, daemon=True).start()

    def _on_voice_error(self, message: str) -> None:
        self.listening = False
        self.mic_btn.configure(state="normal", text="🎤 Speak", fg_color="#2c4b7e")
        self._append_message("agent", f"Voice error: {message}", mode_used="system")

    def _on_voice_result(self, transcript: str) -> None:
        self.listening = False
        self.mic_btn.configure(state="normal", text="🎤 Speak", fg_color="#2c4b7e")
        if not transcript:
            self._append_message("agent", "I didn't hear anything clearly. Try again!", mode_used="system")
            return
        self._send_text(transcript)


def launch_gui(agent: Optional[HybridAgent] = None) -> None:
    app = AgentApp(agent=agent)
    app.mainloop()
