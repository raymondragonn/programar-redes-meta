# programar-redes-meta

An Agent Skill for coding agents (Claude Code, Codex, Cursor...) that schedules organic posts on a **Facebook Page and an Instagram professional account** through Meta's Graph API, with no paid services and no Meta Business Suite.

**Category:** Personal · Open-source Agent Skill
**Status:** Completed (v1.0.0)
**Stack:** Python 3.9+ (standard library only) · Meta Graph API · cron

> The skill itself (`SKILL.md`, script messages and CLI subcommands) is written in **Spanish**. This README is the English overview.

## Features

- Image, carousel (2 to 10 slides) and reel posts.
- Facebook image and carousel posts are scheduled natively (`scheduled_publish_time`), so they show up under "Scheduled posts" in Meta.
- Instagram has no scheduling API, so posts go into a local queue (`datos/schedule.json`) that a cron job publishes every 10 minutes: it creates the container, waits for `FINISHED` and calls `media_publish`.
- One retry on failure, then a notification through any command you configure (email, Telegram, ntfy...). A lock prevents two runs from publishing the same item.
- Checks with `HEAD` that every media URL is publicly reachable before scheduling.
- A single script with no dependencies, plus a self-test.

| Network | Image | Carousel | Reel |
|---|---|---|---|
| Facebook | native schedule | native schedule | not possible via API (share manually) |
| Instagram | queue + cron | queue + cron | queue + cron |

## Install

```bash
npx skills add raymondragonn/programar-redes-meta
```

Or copy `skills/programar-redes-meta/` into `~/.claude/skills/`.

## Setup

1. A Meta app (Business type) with `pages_manage_posts`, `pages_read_engagement`, `instagram_basic`, `instagram_content_publish` and `business_management`. The Instagram account must be professional and linked to the Page.
2. A non-expiring Page token (ideally a Business Manager system user).
3. Copy `scripts/.env.example` to `scripts/.env` (`chmod 600`) and fill in `META_TOKEN`, `PAGE_ID`, `IG_USER_ID`, `GRAPH_VERSION`, `SOCIAL_TZ`, `GRACE_HOURS` and optionally `SOCIAL_DATA` and `NOTIFY_CMD`.
4. Test: `python3 scripts/test_meta_social.py` should print `ok`, and `python3 scripts/meta_social.py estado` should run without errors.
5. Cron on an always-on server:

```
*/10 * * * * /usr/bin/python3 /path/scripts/meta_social.py publicar >/dev/null 2>&1
```

Full setup notes, media requirements and known API limitations are in [SKILL.md](skills/programar-redes-meta/SKILL.md) (Spanish).

## Usage

```bash
S=scripts/meta_social.py
python3 $S programar --id 07-topic --at "2026-12-10 13:00" --tipo carousel \
    --caption-file caption.txt --media https://cdn.example.com/07-1.jpg https://cdn.example.com/07-2.jpg
python3 $S estado            # scheduled and published items
python3 $S cancelar 07-topic # deletes the Facebook scheduled post and removes it from the queue
```

`--solo-fb` or `--solo-ig` publish to a single network. Media must be public URLs; Meta does not accept local files.

## License

MIT
