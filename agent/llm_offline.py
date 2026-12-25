"""Offline LLM client talking to local Ollama over HTTP using Python stdlib (zero extra dependencies)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

from agent.prompt import SYSTEM_PROMPT, parse_llm_response


class OfflineLLM:
    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5:1.5b") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model.strip() or "qwen2.5:1.5b"

    def update(self, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model.strip() or "qwen2.5:1.5b"

    def _get_json(self, path: str, timeout: float = 2.0) -> Dict[str, Any]:
        req = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post_json(self, path: str, payload: Dict[str, Any], timeout: float = 90.0) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def is_available(self, timeout: float = 1.5) -> bool:
        try:
            self._get_json("/api/tags", timeout=timeout)
            return True
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            return False

    def list_models(self, timeout: float = 2.0) -> List[str]:
        try:
            data = self._get_json("/api/tags", timeout=timeout)
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            return []

    def generate(
        self,
        user_text: str,
        history: List[Dict[str, str]] | None = None,
        extra_context: str = "",
    ) -> Dict[str, Any]:
        sys_msg = SYSTEM_PROMPT + "\nCurrent mode: OFFLINE (only local tools allowed; do NOT call email or web tools)."
        if extra_context:
            sys_msg += f"\nContext: {extra_context}"

        messages: List[Dict[str, str]] = [{"role": "system", "content": sys_msg}]
        if history:
            for msg in history[-4:]:
                messages.append(
                    {
                        "role": "user" if msg.get("role") == "user" else "assistant",
                        "content": msg.get("content", ""),
                    }
                )
        messages.append({"role": "user", "content": user_text})

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "keep_alive": "1m",  # Auto-free ~1GB RAM when idle on 8GB PCs
            "options": {
                "temperature": 0.2,
                "num_ctx": 2048,
            },
        }
        try:
            data = self._post_json("/api/chat", payload, timeout=90.0)
            content = data.get("message", {}).get("content", "")
            return parse_llm_response(content)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Ollama error ({exc.code}): check if model '{self.model}' is pulled "
                f"(run: ollama pull {self.model}, or click Detect in Settings)."
            ) from exc
        except (urllib.error.URLError, OSError) as exc:
            if "timed out" in str(exc).lower():
                raise RuntimeError("Local Ollama model took too long to respond on CPU.") from exc
            raise RuntimeError(
                f"Ollama is not running at {self.base_url}. "
                f"Start Ollama and make sure '{self.model}' is installed."
            ) from exc
