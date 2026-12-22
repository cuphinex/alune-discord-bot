"""discord-admin: safe CLI for server housekeeping.

Every write command supports --dry-run, and destructive ones require --yes.
"""
from __future__ import annotations

import argparse
import os
import sys

from .common import chunk_text
from .discord_rest import DiscordREST

TEXT, CATEGORY, FORUM = 0, 4, 15


def guild_id(arg: str | None) -> str:
    gid = arg or os.environ.get("DISCORD_GUILD_ID")
    if not gid:
        raise SystemExit("pass --guild or set DISCORD_GUILD_ID")
    return gid


def pick(items: list[dict], ref: str, what: str = "channel") -> dict:
    """Resolve by ID or case-insensitive name; refuse ambiguous names."""
    hits = [i for i in items if i["id"] == ref] or \
           [i for i in items if i.get("name", "").lower() == ref.lstrip("#").lower()]
    if len(hits) != 1:
        raise SystemExit(f"{what} '{ref}': {'not found' if not hits else 'ambiguous'}")
    return hits[0]


def guard(args, what: str) -> None:
    if not (args.yes or args.dry_run):
        raise SystemExit(f"refusing to {what} without --yes (or preview with --dry-run)")


def cmd_ls(api, a):
    chans = sorted(api.call("GET", f"/guilds/{guild_id(a.guild)}/channels") or [],
                   key=lambda c: (c.get("parent_id") or c["id"], c.get("position", 0)))
    for c in chans:
        kind = {CATEGORY: "cat", FORUM: "forum"}.get(c["type"], "text" if c["type"] == TEXT else str(c["type"]))
        print(f"{c['id']}  {kind:6} {'  ' if c.get('parent_id') else ''}{c['name']}")


def resolve(api, a, ref):
    if ref.isdigit():
        return ref
    return pick(api.call("GET", f"/guilds/{guild_id(a.guild)}/channels") or [], ref)["id"]


def cmd_read(api, a):
    for m in reversed(api.call("GET", f"/channels/{resolve(api, a, a.channel)}/messages?limit={a.limit}") or []):
        print(f"[{m['id']}] {m['author']['username']}: {m['content']}")


def cmd_send(api, a):
    text = sys.stdin.read() if a.text == "-" else a.text
    cid = resolve(api, a, a.channel)
    for part in chunk_text(text):
        api.call("POST", f"/channels/{cid}/messages", {"content": part, "allowed_mentions": {"parse": []}})


def cmd_react(api, a):
    from urllib.parse import quote
    api.call("PUT", f"/channels/{resolve(api, a, a.channel)}/messages/{a.message}/reactions/{quote(a.emoji)}/@me")


def cmd_thread(api, a):
    api.call("POST", f"/channels/{resolve(api, a, a.channel)}/threads",
             {"name": a.name[:100], "message": {"content": chunk_text(a.text)[0]}})


def cmd_purge(api, a):
    guard(a, "delete messages")
    cid = resolve(api, a, a.channel)
    for m in api.call("GET", f"/channels/{cid}/messages?limit={a.limit}") or []:
        if a.author and m["author"]["id"] != a.author:
            continue
        api.call("DELETE", f"/channels/{cid}/messages/{m['id']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="discord-admin", description=__doc__)
    p.add_argument("--guild")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--yes", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ls", help="list channels").set_defaults(fn=cmd_ls)
    s = sub.add_parser("read", help="show recent messages"); s.set_defaults(fn=cmd_read)
    s.add_argument("channel"); s.add_argument("--limit", type=int, default=20)
    s = sub.add_parser("send", help="send text ('-' = stdin), auto-chunked"); s.set_defaults(fn=cmd_send)
    s.add_argument("channel"); s.add_argument("text")
    s = sub.add_parser("react", help="add a reaction"); s.set_defaults(fn=cmd_react)
    s.add_argument("channel"); s.add_argument("message"); s.add_argument("emoji")
    s = sub.add_parser("thread", help="create a forum post / thread"); s.set_defaults(fn=cmd_thread)
    s.add_argument("channel"); s.add_argument("name"); s.add_argument("text")
    s = sub.add_parser("purge", help="delete recent messages (needs --yes)"); s.set_defaults(fn=cmd_purge)
    s.add_argument("channel"); s.add_argument("--limit", type=int, default=10); s.add_argument("--author")
    return p


def main(argv=None) -> None:
    a = build_parser().parse_args(argv)
    a.fn(DiscordREST(dry_run=a.dry_run), a)


if __name__ == "__main__":
    main()
