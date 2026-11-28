"""OpenAI-compatible client. The API key stays in the environment and is never logged."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from payroll.tickets.prompt import extraction_messages, tone_messages
from payroll.tickets.schema import EXTRACTION_SCHEMA, SchemaError, validate_extraction

DEFAULT_MAX_OUTPUT_TOKENS = 400
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"


class LlmError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class LlmClient:
    def __init__(self, api_key: str, base_url: str, model: str, max_output_tokens: int):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.max_output_tokens = max_output_tokens

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> LlmClient | None:
        if dotenv_path is not None:
            load_dotenv(dotenv_path)
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            return None
        raw_limit = os.environ.get("PAYROLL_MAX_OUTPUT_TOKENS", str(DEFAULT_MAX_OUTPUT_TOKENS))
        try:
            limit = max(1, int(raw_limit))
        except ValueError:
            limit = DEFAULT_MAX_OUTPUT_TOKENS
        return cls(
            api_key=api_key,
            base_url=os.environ.get("OPENAI_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL,
            model=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
            max_output_tokens=limit,
        )

    def extract(self, ticket: dict, employee_view: dict) -> dict:
        messages = extraction_messages(employee_view, ticket["text"])
        return self._complete_json(messages)

    def rewrite_tone(self, template: str) -> str:
        payload = self._chat(tone_messages(template), response_format={"type": "text"})
        text = _message_text(payload).strip()
        if not text:
            raise LlmError("empty_rewrite")
        return text

    def _complete_json(self, messages: list[dict]) -> dict:
        formats = (
            {
                "type": "json_schema",
                "json_schema": {
                    "name": "ticket_extraction",
                    "strict": True,
                    "schema": EXTRACTION_SCHEMA,
                },
            },
            {"type": "json_object"},
        )
        last_code = "schema_invalid"
        reminder = messages
        for response_format in formats:
            try:
                payload = self._chat(reminder, response_format=response_format)
                return validate_extraction(json.loads(_message_text(payload)))
            except (LlmError, SchemaError, json.JSONDecodeError, KeyError, TypeError):
                last_code = "schema_invalid"
                reminder = messages + [
                    {
                        "role": "user",
                        "content": "The previous reply did not match the schema. Return only one JSON object.",
                    }
                ]
        raise LlmError(last_code)

    def _chat(self, messages: list[dict], response_format: dict) -> dict:
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": self.max_output_tokens,
            "messages": messages,
        }
        if response_format.get("type") != "text":
            body["response_format"] = response_format
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LlmError(f"http_{exc.code}") from None
        except urllib.error.URLError:
            raise LlmError("llm_unreachable") from None


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _message_text(payload: dict) -> str:
    return payload["choices"][0]["message"]["content"]
