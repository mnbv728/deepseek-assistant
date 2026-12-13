"""Persistence for settings, the API key and conversations."""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import List, Optional

APP_NAME = "DeepSeek Assistant"
KEYRING_SERVICE = "deepseek-assistant"
KEYRING_USER = "api_key"

DEFAULT_SETTINGS = {
    "model": "deepseek-chat",
    "base_url": "https://api.deepseek.com",
    "temperature": 1.0,
    "context_messages": 20,
    "system_prompt": (
        "You are a helpful, concise desktop assistant. "
        "Use Markdown for formatting and fenced code blocks for code."
    ),
    "show_reasoning": True,
    "always_on_top": False,
}


def data_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _conv_dir() -> Path:
    path = data_dir() / "conversations"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_json(path: Path, data) -> None:
    """Atomic write so a crash never leaves a half-written file."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- settings

def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    stored = _read_json(data_dir() / "settings.json", {})
    if isinstance(stored, dict):
        settings.update({k: v for k, v in stored.items() if k in DEFAULT_SETTINGS})
    return settings


def save_settings(settings: dict) -> None:
    _write_json(data_dir() / "settings.json", settings)


# ---------------------------------------------------------------- API key
# Stored in the OS keychain when available, otherwise in a user-only file.

def _key_file() -> Path:
    return data_dir() / "api_key"


def get_api_key() -> Optional[str]:
    try:
        import keyring

        key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
        if key:
            return key
    except Exception:
        pass
    try:
        key = _key_file().read_text(encoding="utf-8").strip()
        if key:
            return key
    except OSError:
        pass
    return os.environ.get("DEEPSEEK_API_KEY") or None


def set_api_key(key: str) -> None:
    key = (key or "").strip()
    try:
        import keyring

        if key:
            keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
        else:
            try:
                keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
            except Exception:
                pass
        _key_file().unlink(missing_ok=True)
        return
    except Exception:
        pass  # no usable keychain backend: fall back to a private file
    path = _key_file()
    if not key:
        path.unlink(missing_ok=True)
        return
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)


# ---------------------------------------------------------------- conversations

def new_conversation() -> dict:
    now = time.time()
    return {"id": uuid.uuid4().hex, "title": "New chat", "created": now, "updated": now, "messages": []}


def load_conversations() -> List[dict]:
    convs = []
    for path in _conv_dir().glob("*.json"):
        conv = _read_json(path, None)
        if isinstance(conv, dict) and "id" in conv and isinstance(conv.get("messages"), list):
            convs.append(conv)
    convs.sort(key=lambda c: c.get("updated", 0), reverse=True)
    return convs


def save_conversation(conv: dict) -> None:
    if conv["messages"]:
        _write_json(_conv_dir() / f"{conv['id']}.json", conv)


def delete_conversation(conv_id: str) -> None:
    (_conv_dir() / f"{conv_id}.json").unlink(missing_ok=True)
