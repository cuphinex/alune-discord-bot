# alune-discord-bot

**Feed your AI agent a Discord server.**

![Alune preview](preview.png)

Forwards Discord `@mentions`, replies, and DMs to an agent webhook, syncs university LMS files into Discord forum threads and Notion, and includes a safe admin CLI (`--dry-run` everywhere). All IDs and tokens here are placeholders.

## What's inside

- `alune/listener.py` — gateway bot forwarding allowed mentions/DMs to your webhook (+ offline catch-up).
- `alune/poll_mentions.py` — cron fallback outputting unanswered mentions as JSON.
- `alune/lms_discord_post.py` — syncs new/changed LMS files into Discord forum threads.
- `alune/lms_notion_sync.py` — mirrors those same files into Notion pages.
- `alune/notion_upload.py` — uploads files to Notion without leaking signed URLs.
- `alune/discord_admin.py` — CLI for `ls`, `read`, `send`, `react`, `thread`, and `purge`.

## Run

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && cp config.example.json config.json && cp access.example.json access.json
set -a && . ./.env && set +a

python -m alune.discord_admin --dry-run send 000000000000000000 "hello"
python -m alune.lms_discord_post --dry-run
python -m alune.listener
```

## Tests

```bash
python -m pytest -q
```

24 unit tests, no Discord or Notion calls needed.

MIT license.
