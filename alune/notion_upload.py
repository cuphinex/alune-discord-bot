"""Upload a local file through a Notion file-upload slot.

Usage: python -m alune.notion_upload RESULT_JSON SRC_FILE
RESULT_JSON is the saved response of Notion's "create file upload" call. Only
{"id", "status", "markdown"} is printed; the upload URL and headers (which may
carry credentials) are never echoed, even in error messages.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys


def parse_upload_result(raw: str) -> dict:
    """Accept raw JSON, JSON embedded in tool output, or a {"text": "<json>"} wrapper."""
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("no JSON object found")
    d = json.loads(m.group(0))
    if isinstance(d.get("text"), str):
        try:
            d = json.loads(d["text"])
        except json.JSONDecodeError:
            pass
    if "upload_url" not in d:
        raise ValueError("missing upload_url")
    return d


def main(argv=None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2:
        raise SystemExit(__doc__)
    d = parse_upload_result(open(argv[0], encoding="utf-8").read())
    cmd = ["curl", "-sS", "-X", "POST", d["upload_url"], "-F", f"file=@{argv[1]}"]
    for k, v in d.get("upload_headers", {}).items():
        cmd += ["-H", f"{k}: {v}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        resp = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise SystemExit("upload failed: " + r.stdout[:300].replace(d["upload_url"], "<url>"))
    print(json.dumps({"id": resp.get("id") or d.get("file_upload_id"), "status": resp.get("status"),
                      "markdown": resp.get("suggested_markdown") or d.get("suggested_markdown")}))


if __name__ == "__main__":
    main()
