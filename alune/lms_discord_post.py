"""Mirror LMS course materials into Discord forum threads.

Reads a local mirror laid out as <LMS_MIRROR>/<course>/<section>/<file> and a
config.json mapping each course to a forum thread. Files are posted once:
state stores a content hash per path, so re-runs are idempotent and edited
files are re-posted only when their content changes.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .common import base_dir, file_sha, load_json, save_json, state_dir
from .discord_rest import DiscordREST

MAX_UPLOAD = 25 * 1024 * 1024


def plan(mirror: Path, courses: dict, state: dict) -> list[dict]:
    """Return pending uploads (new or changed files). Pure apart from file reads."""
    todo = []
    for course, cfg in courses.items():
        root = mirror / course
        if not root.is_dir():
            continue
        for f in sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")):
            key = f"{course}/{f.relative_to(root).as_posix()}"
            digest = file_sha(f)
            if state.get(key) == digest:
                continue
            section = f.parent.name if f.parent != root else "General"
            todo.append({"key": key, "sha": digest, "path": str(f), "thread": cfg["thread_id"],
                         "section": section, "too_big": f.stat().st_size > MAX_UPLOAD})
    return todo


def message_for(item: dict) -> str:
    name = Path(item["path"]).name
    note = " (too large to attach, available on the LMS)" if item["too_big"] else ""
    return f"**{item['section']}** · {name}{note}"


def upload(api: DiscordREST, thread: str, content: str, path: str | None) -> None:
    if api.dry_run or not path:
        api.call("POST", f"/channels/{thread}/messages", {"content": content})
        return
    import urllib.request, uuid
    boundary = uuid.uuid4().hex
    payload = json.dumps({"content": content, "allowed_mentions": {"parse": []}}).encode()
    data = Path(path).read_bytes()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n").encode() + payload + \
           (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
            f"filename=\"{Path(path).name}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + \
           data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"https://discord.com/api/v10/channels/{thread}/messages", data=body,
                                 method="POST", headers={"Authorization": "Bot " + api.token,
                                                         "Content-Type": f"multipart/form-data; boundary={boundary}"})
    urllib.request.urlopen(req, timeout=120).read()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=str(base_dir() / "config.json"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_json(Path(a.config), {})
    mirror = Path(os.environ.get("LMS_MIRROR", cfg.get("lms_mirror", "lms-mirror")))
    state_path = state_dir() / "lms-discord.json"
    state = load_json(state_path, {})
    api = DiscordREST(dry_run=a.dry_run)
    for item in plan(mirror, cfg.get("courses", {}), state):
        upload(api, item["thread"], message_for(item), None if item["too_big"] else item["path"])
        if not a.dry_run:
            state[item["key"]] = item["sha"]
            save_json(state_path, state)  # checkpoint after every post: crash-safe
        print("posted" if not a.dry_run else "would post", item["key"])


if __name__ == "__main__":
    main()
