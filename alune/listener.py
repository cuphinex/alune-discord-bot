"""Gateway listener: forwards allowed mentions/DMs to an agent webhook.

Env: DISCORD_BOT_TOKEN, WEBHOOK_URL, WEBHOOK_KEY, optional WEBHOOK_AUTH (bearer|raw|xkey|hmac).
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import sys

from .common import AUTH_MODES, SeenStore, auth_headers, load_access, sign_body, state_dir

log = logging.getLogger("alune")


def is_allowed(access: dict, *, is_dm: bool, author_id: str, channel_id: str, parent_id: str = "",
               mentioned: bool = False, reply_to_bot: bool = False) -> bool:
    """Pure access policy, kept separate from discord.py so it is unit-testable."""
    if is_dm:
        return author_id in access.get("allowFrom", [])
    groups = access.get("groups", {})
    group = groups.get(channel_id) or groups.get(parent_id)
    if group is None:
        return False
    allow = group.get("allowFrom") or []
    if allow and author_id not in allow:
        return False
    return (mentioned or reply_to_bot) if group.get("requireMention", True) else True


async def post(payload: dict) -> tuple[str | None, int | None]:
    """POST to the webhook with retry/backoff; falls back across auth modes on 401/403."""
    import aiohttp
    url, key = os.environ["WEBHOOK_URL"], os.environ["WEBHOOK_KEY"]
    first = os.environ.get("WEBHOOK_AUTH", "bearer")
    order = [first] + [m for m in AUTH_MODES if m != first] if first != "hmac" else ["hmac"]
    body = json.dumps(payload).encode()
    status = None
    async with aiohttp.ClientSession() as session:
        for mode in order:
            headers = sign_body(key, body) if mode == "hmac" else auth_headers(mode, key)
            headers["Content-Type"] = "application/json"
            for attempt in range(4):
                try:
                    async with session.post(url, data=body, headers=headers,
                                            timeout=aiohttp.ClientTimeout(total=20)) as r:
                        status = r.status
                        if status == 429 or status >= 500:
                            await asyncio.sleep(float(r.headers.get("Retry-After", 2 ** attempt)))
                            continue
                except Exception as exc:  # network errors: back off and retry
                    log.warning("post error %s", type(exc).__name__)
                    await asyncio.sleep(2 ** attempt)
                    continue
                break
            log.info("webhook auth=%s status=%s", mode, status)
            if status is not None and (200 <= status < 300 or status not in (401, 403)):
                return mode, status
    return None, status


def build_client():
    import discord
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)
    seen = SeenStore(state_dir() / "forwarded.json")

    async def forward(msg):
        if not seen.add(msg.id):
            return
        ref = msg.reference.resolved if msg.reference else None
        await post({
            "channel_id": str(msg.channel.id), "message_id": str(msg.id),
            "guild_id": str(msg.guild.id) if msg.guild else None,
            "author_id": str(msg.author.id), "author_name": msg.author.name,
            "content": msg.content, "is_dm": msg.guild is None,
            "referenced_message_content": ref.content if isinstance(ref, discord.Message) else None,
        })

    def allowed(msg) -> bool:
        ref = msg.reference.resolved if msg.reference else None
        return is_allowed(load_access(), is_dm=msg.guild is None, author_id=str(msg.author.id),
                          channel_id=str(msg.channel.id),
                          parent_id=str(getattr(msg.channel, "parent_id", None) or ""),
                          mentioned=client.user in msg.mentions,
                          reply_to_bot=isinstance(ref, discord.Message) and ref.author.id == client.user.id)

    async def catchup(hours: int = 24):
        """On (re)connect, forward unanswered mentions missed while offline."""
        since = discord.utils.utcnow() - datetime.timedelta(hours=hours)
        for cid in load_access().get("groups", {}):
            ch = client.get_channel(int(cid))
            if ch is None or not hasattr(ch, "history"):
                continue
            msgs = [m async for m in ch.history(limit=50, after=since, oldest_first=True)]
            bot_ids = [m.id for m in msgs if m.author.id == client.user.id]
            for m in msgs:
                if m.author.bot or m.id in seen or any(b > m.id for b in bot_ids):
                    continue
                if allowed(m):
                    await forward(m)

    @client.event
    async def on_ready():
        log.info("ready as %s, guilds=%d", client.user, len(client.guilds))
        asyncio.create_task(catchup())

    @client.event
    async def on_message(msg):
        if not msg.author.bot and allowed(msg):
            await forward(msg)

    return client


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if sys.argv[1:] == ["test"]:
        print(asyncio.run(post({"message_id": "test", "content": "[test] connectivity check", "is_dm": True})))
        return
    build_client().run(os.environ["DISCORD_BOT_TOKEN"], log_handler=None, reconnect=True)


if __name__ == "__main__":
    main()
