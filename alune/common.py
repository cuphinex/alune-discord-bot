"""Shared, dependency-free helpers: config, message chunking, dedup state, webhook auth."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import time
from pathlib import Path

DISCORD_EPOCH_MS = 1420070400000
DISCORD_LIMIT = 2000


def base_dir() -> Path:
    """Runtime directory for config/state (ALUNE_HOME, defaults to the CWD)."""
    return Path(os.environ.get("ALUNE_HOME", ".")).resolve()


def state_dir() -> Path:
    return Path(os.environ.get("ALUNE_STATE", base_dir() / "state"))


def load_json(path: Path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, data) -> None:
    """Atomic write: never leaves a half-written state file behind."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_access(path: Path | None = None) -> dict:
    """access.json: {"allowFrom": [user ids], "groups": {channel_id: {...}}}"""
    return load_json(path or base_dir() / "access.json", {"allowFrom": [], "groups": {}})


def chunk_text(text: str, limit: int = DISCORD_LIMIT) -> list[str]:
    """Split text into Discord-safe chunks, preferring paragraph, then line, then word breaks."""
    text = text.strip()
    out: list[str] = []
    while len(text) > limit:
        cut = -1
        for sep in ("\n\n", "\n", " "):
            cut = text.rfind(sep, 0, limit + 1)
            if cut > 0:
                break
        if cut <= 0:
            cut = limit
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out


def snowflake_time(snowflake: str | int) -> float:
    """Unix timestamp (seconds) encoded in a Discord snowflake ID."""
    return ((int(snowflake) >> 22) + DISCORD_EPOCH_MS) / 1000


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


class SeenStore:
    """Bounded, persistent set of processed IDs, used for idempotent forwarding."""

    def __init__(self, path: Path, cap: int = 500):
        self.path, self.cap = Path(path), cap
        self._items: list[str] = list(load_json(self.path, []))

    def __contains__(self, item) -> bool:
        return str(item) in self._items

    def add(self, item) -> bool:
        """Add an ID; returns False if it was already seen."""
        item = str(item)
        if item in self._items:
            return False
        self._items = (self._items + [item])[-self.cap:]
        save_json(self.path, self._items)
        return True

    def __len__(self) -> int:
        return len(self._items)


AUTH_MODES = {
    "bearer": lambda key: {"Authorization": "Bearer " + key},
    "raw": lambda key: {"Authorization": key},
    "xkey": lambda key: {"X-Webhook-Key": key},
}


def auth_headers(mode: str, key: str) -> dict:
    if mode not in AUTH_MODES:
        raise ValueError(f"unknown auth mode: {mode}")
    return AUTH_MODES[mode](key)


def sign_body(key: str, body: bytes, timestamp: int | None = None) -> dict:
    """HMAC-SHA256 signature headers for an outgoing webhook body."""
    ts = str(int(time.time()) if timestamp is None else timestamp)
    mac = hmac.new(key.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"X-Signature-Timestamp": ts, "X-Signature": "sha256=" + mac}


def verify_signature(key: str, body: bytes, headers: dict, max_age: int = 300, now: float | None = None) -> bool:
    """Receiver-side check: constant-time compare plus replay window."""
    ts, sig = headers.get("X-Signature-Timestamp", ""), headers.get("X-Signature", "")
    if not ts.isdigit():
        return False
    if abs((time.time() if now is None else now) - int(ts)) > max_age:
        return False
    expected = sign_body(key, body, int(ts))["X-Signature"]
    return hmac.compare_digest(expected, sig)
