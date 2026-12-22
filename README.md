# Alune: Discord automation for a university class

Alune is a small, production-run toolkit that automates a university cohort's Discord server. It mirrors course materials from the LMS into Discord forum threads and a Notion database, forwards @mentions to an AI-agent webhook, and gives admins a safe CLI for routine server work.

It was built to fix a real problem: course files, announcements and questions were scattered across the LMS, chat and personal notes. Now one sync keeps everything in one place, and the bot answers questions in the server.

## What it does

| Module | Purpose |
|---|---|
| `alune/listener.py` | Gateway bot. Forwards allowed mentions, replies and DMs to an agent webhook, and catches up on mentions it missed while offline. |
| `alune/poll_mentions.py` | Cron-friendly fallback that prints unanswered mentions as JSON, with a cursor that never skips messages. |
| `alune/lms_discord_post.py` | Posts new or changed LMS files into each course's forum thread. |
| `alune/lms_notion_sync.py` | Renders the same materials as Notion pages (Markdown and code become native blocks). |
| `alune/notion_upload.py` | Uploads a file through a Notion file-upload slot without leaking its signed URL or headers. |
| `alune/discord_admin.py` | `discord-admin` CLI: `ls`, `read`, `send`, `react`, `thread` and `purge`, with `--dry-run` everywhere. |

## Architecture

```mermaid
flowchart LR
    LMS[(LMS course mirror)] --> P[lms_discord_post]
    LMS --> N[lms_notion_sync]
    P -->|REST + attachments| DF[Discord forum threads]
    N -->|Notion API| ND[(Notion database)]
    U[Students] -->|@mention / reply / DM| GW[Discord Gateway]
    GW --> L[listener]
    L -->|auth policy + dedup| WH[Agent webhook]
    POLL[poll_mentions cron] -->|missed mentions| WH
    WH -->|answers| CLI[discord_admin CLI]
    CLI --> DF
    ST[(state/*.json)] -.-> P & N & L & POLL
```

## Engineering highlights

- **Idempotent by design.** Every sync keeps a content hash (or a message ID) in `state/`. State is written atomically and checkpointed after every post, so a crash or a re-run never posts duplicates. Changed files are re-synced, and Notion pages are updated in place.
- **Webhook auth.** Supports Bearer, raw key and `X-Webhook-Key` headers, plus HMAC-SHA256 request signing with a replay window and constant-time comparison.
- **Discord safety.** Messages are chunked at 2000 characters on paragraph, then line, then word boundaries. 429 and 5xx responses are retried with `retry_after` and backoff. `allowed_mentions` is empty, so a sync can never mass-ping the server.
- **Safe operations.** Write commands support `--dry-run`. Destructive commands need `--yes`. Ambiguous channel names are refused instead of guessed.
- **Config separate from code.** Secrets come from environment variables, and IDs come from `config.json` and `access.json` (both git-ignored). The access policy and the mention selection are pure functions with unit tests.

## Quickstart

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && cp config.example.json config.json && cp access.example.json access.json
set -a && . ./.env && set +a

python -m alune.discord_admin --dry-run send 000000000000000000 "hello"   # preview, no network writes
python -m alune.lms_discord_post --dry-run
python -m alune.listener                                                 # run the bot
```

## Tests

```bash
python -m pytest -q
```

The tests cover chunking, snowflake timestamps, the dedup store, atomic state, HMAC verification, the access policy, the mention cursor, CLI parsing and guards, Notion block rendering, and idempotent sync planning. They make no Discord or Notion calls.

## Note

All IDs, tokens and URLs in this repository are placeholders (`000000000000000000`, `<NOTION_TOKEN>`, …). This is a cleaned-up, generalized version of a private deployment. No server data, member data or course content is included.

## License

MIT
