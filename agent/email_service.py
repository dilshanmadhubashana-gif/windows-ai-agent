"""Gmail SMTP (send) and IMAP (read unread) email helper using App Passwords."""

from __future__ import annotations

import email
import imaplib
import smtplib
from email.header import decode_header
from email.message import EmailMessage
from typing import List, Tuple


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded: List[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(str(chunk))
    return "".join(decoded)


class EmailService:
    SMTP_HOST = "smtp.gmail.com"
    SMTP_PORT = 465
    IMAP_HOST = "imap.gmail.com"

    def __init__(self, address: str = "", app_password: str = "") -> None:
        self.address = address.strip()
        self.app_password = app_password.replace(" ", "").strip()

    def update(self, address: str, app_password: str) -> None:
        self.address = address.strip()
        self.app_password = app_password.replace(" ", "").strip()

    def is_configured(self) -> bool:
        return bool(self.address and self.app_password)

    def send_email(self, to: str, subject: str, body: str) -> str:
        if not self.is_configured():
            raise RuntimeError(
                "Gmail is not configured. Open Settings and add your Gmail address "
                "and a 16-character Google App Password."
            )
        recipient = (to or "").strip()
        if "@" not in recipient:
            raise ValueError(f"Invalid recipient email address: '{recipient}'")

        msg = EmailMessage()
        msg["From"] = self.address
        msg["To"] = recipient
        msg["Subject"] = (subject or "Message from AI Agent").strip()
        msg.set_content(body or "")

        with smtplib.SMTP_SSL(self.SMTP_HOST, self.SMTP_PORT, timeout=20) as server:
            server.login(self.address, self.app_password)
            server.send_message(msg)

        return f"Email sent to {recipient} with subject '{msg['Subject']}'."

    def read_unread(self, limit: int = 5) -> str:
        if not self.is_configured():
            raise RuntimeError(
                "Gmail is not configured. Open Settings and add your Gmail address "
                "and a 16-character Google App Password."
            )
        limit = max(1, min(int(limit), 10))
        items: List[Tuple[str, str]] = []

        with imaplib.IMAP4_SSL(self.IMAP_HOST, timeout=20) as mail:
            mail.login(self.address, self.app_password)
            mail.select("INBOX", readonly=True)
            status, data = mail.search(None, "UNSEEN")
            if status != "OK" or not data or not data[0]:
                return "No unread emails in your inbox."

            ids = data[0].split()[-limit:][::-1]
            for eid in ids:
                res, msg_data = mail.fetch(eid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
                if res != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                parsed = email.message_from_bytes(msg_data[0][1])
                sender = _decode_mime_header(parsed.get("From"))
                subj = _decode_mime_header(parsed.get("Subject")) or "(No subject)"
                items.append((sender, subj))

        if not items:
            return "No unread emails found."
        lines = [f"Unread emails ({len(items)}):"]
        for i, (sender, subj) in enumerate(items, 1):
            lines.append(f"{i}. {subj} — from {sender}")
        return "\n".join(lines)
