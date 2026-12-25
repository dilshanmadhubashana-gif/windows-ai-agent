"""Online LLM client using the official Google GenAI SDK (Gemini)."""

from __future__ import annotations

from typing import Any, Dict, List

from agent.prompt import SYSTEM_PROMPT, parse_llm_response

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None


class OnlineLLM:
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-3.5-flash-lite"

    def update(self, api_key: str, model: str) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-3.5-flash-lite"

    def is_configured(self) -> bool:
        return bool(self.api_key) and genai is not None

    def generate(
        self,
        user_text: str,
        history: List[Dict[str, str]] | None = None,
        extra_context: str = "",
    ) -> Dict[str, Any]:
        if genai is None:
            raise RuntimeError("google-genai package is not installed. Run: pip install google-genai")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Add it in Settings or .env.")

        client = genai.Client(api_key=self.api_key)

        conversation_lines: List[str] = []
        if history:
            for msg in history[-6:]:
                role = "User" if msg.get("role") == "user" else "Assistant"
                conversation_lines.append(f"{role}: {msg.get('content', '')}")
        if extra_context:
            conversation_lines.append(f"[Context: {extra_context}]")
        conversation_lines.append(f"User: {user_text}")
        prompt_body = "\n".join(conversation_lines)

        config = genai_types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT + "\nCurrent mode: ONLINE (all tools available).",
            temperature=0.3,
            response_mime_type="application/json",
        )
        response = client.models.generate_content(
            model=self.model,
            contents=prompt_body,
            config=config,
        )
        return parse_llm_response(getattr(response, "text", "") or "")
