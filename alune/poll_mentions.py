"""Cron-friendly fallback: print unanswered mentions since the last run as JSON.

Use --seed to only record the current position. Messages younger than the grace
period are left for the live listener; the cursor never skips past them.
"""
from __future__ import annotations

import argparse
import json
import time

from .common import load_access, load_json, save_json, snowflake_time, state_dir
from .discord_rest import DiscordREST


def select_unanswered(msgs: list[dict], me: str, allowed: list[str], now: float, grace: int = 120):
    """Return (pending, new_cursor) for one channel's messages. Pure function."""
    msgs = sorted(msgs, key=lambda m: int(m["id"]))
    bot_ids = [int(m["id"]) for m in msgs if m["author"]["id"] == me]
    pending = []
    for m in msgs:
        a = m["author"]
        if a.get("bot") or (allowed and a["id"] not in allowed):
            continue
        mentioned = any(u["id"] == me for u in m.get("mentions", []))
        reply = (m.get("referenced_message") or {}).get("author", {}).get("id") == me
        if not (mentioned or reply) or now - snowflake_time(m["id"]) < grace:
            continue
        if any(b > int(m["id"]) for b in bot_ids):
            continue  # already answered
        pending.append({"channel_id": m.get("channel_id"), "message_id": m["id"], "author_id": a["id"],
                        "content": m.get("content", ""),
                        "attachments": [x["url"] for x in m.get("attachments", [])]})
    old = [int(m["id"]) for m in msgs if now - snowflake_time(m["id"]) >= grace]
    return pending, (str(max(old)) if old else None)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", action="store_true")
    args = ap.parse_args(argv)
    api = DiscordREST()
    me = api.call("GET", "/users/@me")["id"]
    path = state_dir() / "poll-mentions.json"
    state = load_json(path, {})
    seed = args.seed or not state
    out, now = [], time.time()
    for cid, group in load_access().get("groups", {}).items():
        q = f"/channels/{cid}/messages?limit=50" + (f"&after={state[cid]}" if cid in state else "")
        msgs = api.call("GET", q)
        if not msgs:
            state.setdefault(cid, "0")
            continue
        pending, cursor = select_unanswered(msgs, me, group.get("allowFrom") or [], 0 if seed else now)
        if not seed:
            out += pending
        if cursor:
            state[cid] = cursor
    save_json(path, state)
    if out:
        print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
