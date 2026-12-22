"""Minimal Discord REST client (stdlib only) with 429/5xx retry handling."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

API = "https://discord.com/api/v10"


class DiscordREST:
    def __init__(self, token: str | None = None, dry_run: bool = False, sleep=time.sleep):
        self.token = token or os.environ.get("DISCORD_BOT_TOKEN", "")
        self.dry_run, self.sleep = dry_run, sleep

    def call(self, method: str, path: str, body=None, tries: int = 5):
        if self.dry_run and method != "GET":
            print(f"[dry-run] {method} {path} {json.dumps(body, ensure_ascii=False)[:200] if body else ''}")
            return {"id": "0", "dry_run": True}
        if not self.token:
            raise SystemExit("DISCORD_BOT_TOKEN is not set")
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(tries):
            req = urllib.request.Request(API + path, data=data, method=method, headers={
                "Authorization": "Bot " + self.token,
                "User-Agent": "DiscordBot (alune, 1.0)",
                "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    self.sleep(float(json.load(e).get("retry_after", 2)))
                    continue
                if e.code >= 500:
                    self.sleep(2 ** attempt)
                    continue
                if e.code in (403, 404) and method == "GET":
                    return None
                raise
        raise RuntimeError(f"{method} {path}: retries exhausted")
