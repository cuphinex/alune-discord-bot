"""Render LMS materials as Notion pages (one per file) in a database.

Text/Markdown/code files are converted to Notion blocks (rich text split at
Notion's 2000-char limit); other files get a summary page. A key->page map in
state makes the sync idempotent: unchanged files are skipped, changed files are
updated in place instead of duplicated.

Env: NOTION_TOKEN, NOTION_DATABASE_ID (or config.json "notion_database_id").
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path

from .common import base_dir, file_sha, load_json, save_json, state_dir

NOTION_API = "https://api.notion.com/v1"
NOTION_TEXT_LIMIT = 2000
CODE_EXT = {".py": "python", ".sql": "sql", ".pl": "prolog", ".js": "javascript", ".json": "json"}


def split_text(text: str, limit: int = NOTION_TEXT_LIMIT) -> list[str]:
    return [text[i:i + limit] for i in range(0, len(text), limit)] or [""]


def rich(text: str) -> list[dict]:
    return [{"type": "text", "text": {"content": part}} for part in split_text(text)]


def to_blocks(path: Path, text: str) -> list[dict]:
    lang = CODE_EXT.get(path.suffix.lower())
    if lang:
        return [{"type": "code", "code": {"language": lang, "rich_text": rich(text)}}]
    blocks = []
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        if para.startswith("# "):
            blocks.append({"type": "heading_2", "heading_2": {"rich_text": rich(para[2:])}})
        elif all(line.lstrip().startswith(("- ", "* ")) for line in para.splitlines()):
            for line in para.splitlines():
                blocks.append({"type": "bulleted_list_item",
                               "bulleted_list_item": {"rich_text": rich(line.lstrip()[2:])}})
        else:
            blocks.append({"type": "paragraph", "paragraph": {"rich_text": rich(para)}})
    return blocks[:100]  # Notion accepts max 100 children per request


def page_props(course: str, section: str, name: str) -> dict:
    return {"Name": {"title": [{"text": {"content": name}}]},
            "Course": {"select": {"name": course}},
            "Section": {"rich_text": [{"text": {"content": section}}]}}


class Notion:
    def __init__(self, token: str | None = None, dry_run: bool = False):
        self.token, self.dry_run = token or os.environ.get("NOTION_TOKEN", ""), dry_run

    def call(self, method: str, path: str, body: dict):
        if self.dry_run:
            print(f"[dry-run] {method} {path}")
            return {"id": "dry-run"}
        req = urllib.request.Request(NOTION_API + path, data=json.dumps(body).encode(), method=method,
                                     headers={"Authorization": "Bearer " + self.token,
                                              "Notion-Version": "2022-06-28",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=str(base_dir() / "config.json"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_json(Path(a.config), {})
    db = os.environ.get("NOTION_DATABASE_ID", cfg.get("notion_database_id", ""))
    mirror = Path(os.environ.get("LMS_MIRROR", cfg.get("lms_mirror", "lms-mirror")))
    map_path = state_dir() / "lms-notion.json"
    pages = load_json(map_path, {})
    api = Notion(dry_run=a.dry_run)
    for course in cfg.get("courses", {}):
        root = mirror / course
        for f in sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []:
            key, digest = f"{course}/{f.relative_to(root).as_posix()}", file_sha(f)
            entry = pages.get(key)
            if entry and entry["sha"] == digest:
                continue
            text = f.read_text(errors="replace") if f.suffix.lower() in {".md", ".txt", *CODE_EXT} else \
                f"File {f.name} ({f.stat().st_size} bytes), available on the LMS."
            props = page_props(course, f.parent.name if f.parent != root else "General", f.name)
            if entry:
                api.call("PATCH", f"/pages/{entry['page_id']}", {"properties": props})
                page_id = entry["page_id"]
            else:
                page_id = api.call("POST", "/pages", {"parent": {"database_id": db}, "properties": props,
                                                      "children": to_blocks(f, text)})["id"]
            if not a.dry_run:
                pages[key] = {"page_id": page_id, "sha": digest}
                save_json(map_path, pages)
            print("synced", key)


if __name__ == "__main__":
    main()
