"""Minimal streaming client for the DeepSeek chat completions API (OpenAI-compatible)."""
from __future__ import annotations

import json
import threading
from typing import Iterable, Iterator, List, Optional, Tuple

import requests

DEFAULT_BASE_URL = "https://api.deepseek.com"
KNOWN_MODELS = ["deepseek-chat", "deepseek-reasoner"]

_STATUS_HINTS = {
    400: "Bad request",
    401: "Invalid API key",
    402: "Insufficient balance on your DeepSeek account",
    422: "Invalid request parameters",
    429: "Rate limit reached, slow down",
    500: "DeepSeek server error",
    503: "DeepSeek servers are overloaded, try again shortly",
}


class DeepSeekError(Exception):
    """Raised for API or network failures with a user-friendly message."""


def _headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _error_message(resp: requests.Response) -> str:
    detail = None
    try:
        body = resp.json()
        if isinstance(body, dict):
            err = body.get("error")
            detail = err.get("message") if isinstance(err, dict) else err
    except ValueError:
        pass
    detail = detail or (resp.text or "").strip()[:300] or resp.reason
    hint = _STATUS_HINTS.get(resp.status_code, "Request failed")
    return f"{hint} (HTTP {resp.status_code}): {detail}"


def parse_sse(lines: Iterable[bytes]) -> Iterator[Tuple[str, str]]:
    """Turn raw server-sent-event lines into ("reasoning" | "content", text) chunks."""
    for raw in lines:
        if not raw:
            continue
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        if not line.startswith("data:"):
            continue  # comments such as ": keep-alive"
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            obj = json.loads(data)
        except ValueError:
            continue
        if isinstance(obj.get("error"), dict):
            raise DeepSeekError(obj["error"].get("message", "Stream error"))
        for choice in obj.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("reasoning_content"):
                yield "reasoning", delta["reasoning_content"]
            if delta.get("content"):
                yield "content", delta["content"]


class ChatStream:
    """Iterable that streams a chat completion. `close()` is safe to call from any thread."""

    def __init__(
        self,
        api_key: str,
        model: str,
        messages: List[dict],
        temperature: Optional[float] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: Tuple[float, float] = (15, 300),
    ):
        self.api_key = api_key
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self._lock = threading.Lock()
        self._closed = False
        self._session: Optional[requests.Session] = None
        self._response: Optional[requests.Response] = None

    def __iter__(self) -> Iterator[Tuple[str, str]]:
        with self._lock:
            if self._closed:
                return
            self._session = requests.Session()

        payload = {"model": self.model, "messages": self.messages, "stream": True}
        # Reasoning models ignore/reject sampling parameters.
        if self.temperature is not None and "reasoner" not in self.model:
            payload["temperature"] = self.temperature

        headers = _headers(self.api_key)
        headers["Accept"] = "text/event-stream"
        try:
            resp = self._session.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                stream=True,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            if self._closed:
                return
            raise DeepSeekError(f"Network error: {exc}") from exc

        with self._lock:
            self._response = resp
            if self._closed:
                resp.close()
                return

        if resp.status_code != 200:
            raise DeepSeekError(_error_message(resp))

        try:
            yield from parse_sse(resp.iter_lines())
        except requests.RequestException as exc:
            if not self._closed:
                raise DeepSeekError(f"Connection lost: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for obj in (self._response, self._session):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        pass


def list_models(api_key: str, base_url: str = DEFAULT_BASE_URL) -> List[str]:
    """Return the model ids available to this key (also serves as a key check)."""
    try:
        resp = requests.get(
            f"{(base_url or DEFAULT_BASE_URL).rstrip('/')}/models",
            headers=_headers(api_key),
            timeout=15,
        )
    except requests.RequestException as exc:
        raise DeepSeekError(f"Network error: {exc}") from exc
    if resp.status_code != 200:
        raise DeepSeekError(_error_message(resp))
    return sorted(m["id"] for m in resp.json().get("data", []) if "id" in m)
