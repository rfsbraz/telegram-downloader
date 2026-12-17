# Telegram Media Downloader

[![CI](https://github.com/rfsbraz/telegram-downloader/actions/workflows/ci.yml/badge.svg)](https://github.com/rfsbraz/telegram-downloader/actions/workflows/ci.yml)
[![Docker](https://github.com/rfsbraz/telegram-downloader/actions/workflows/docker.yml/badge.svg)](https://github.com/rfsbraz/telegram-downloader/actions/workflows/docker.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Docker Pulls](https://img.shields.io/docker/pulls/rfsbraz/telegram-downloader)](https://hub.docker.com/r/rfsbraz/telegram-downloader)

A self-hosted daemon that automatically downloads media from Telegram channels, groups, and forum topics. Configure once, run forever.

Looking for a telegram-download-daemon alternative? See [Moving from telegram-download-daemon](https://rfsbraz.github.io/telegram-downloader/migrating-from-telegram-download-daemon/) for a settings map and a before and after `docker-compose.yml`.

[**Documentation**](https://rfsbraz.github.io/telegram-downloader/) | [**Quick Start**](#quick-start) | [**Examples**](#examples)

## Why?

Telegram is great for sharing files, but manually downloading from multiple sources is tedious. This tool runs in the background and:

- Downloads new files as they're posted
- Filters by extension, size, date, or filename pattern
- Organizes files into folders by source
- Skips duplicates automatically
- Tracks downloads persistently so files aren't re-downloaded after being moved or renamed
- Sends notifications when downloads complete

## Features

| Feature | Description |
|---------|-------------|
| **Multi-Source** | Channels, groups, supergroups, forum topics, private chats |
| **Smart Filtering** | By extension, file size, date range, filename patterns |
| **Auto-Organization** | Per-source folders, duplicate detection, conflict resolution, persistent download tracking |
| **Daemon Mode** | Runs continuously with configurable check intervals |
| **Notifications** | Discord webhooks, generic HTTP POST |
| **Metrics** | Opt-in Prometheus `/metrics` endpoint |
| **Docker Native** | Multi-arch images (amd64/arm64), health checks, non-root |

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Telegram API credentials from [my.telegram.org/apps](https://my.telegram.org/apps)
- Telegram account with access to the channels/groups you want to download from

<img src=".github/images/channel-url.png" alt="Where to find the channel URL" width="400">

### Setup

```bash
mkdir telegram-downloader && cd telegram-downloader

cat > docker-compose.yml << 'EOF'
services:
  telegram-downloader:
    image: rfsbraz/telegram-downloader:latest
    restart: unless-stopped
    environment:
      - TDL_API_ID=YOUR_API_ID
      - TDL_API_HASH=YOUR_API_HASH
      - TDL_PHONE_NUMBER=+1234567890
      - TDL_DAEMON_ENABLED=true
      - TDL_DAEMON_CHECK_INTERVAL=300
      - TDL_SOURCES_0_URL=https://t.me/example_channel
    volumes:
      - ./downloads:/downloads
      - ./sessions:/app/.sessions
    stdin_open: true
    tty: true
EOF

docker compose run --rm -e TDL_DRY_RUN=false -e TDL_VERBOSITY=normal -e TDL_DAEMON_LOG_LEVEL=INFO telegram-downloader
```

On first run, you'll be prompted for the Telegram verification code sent to your phone. After authentication, restart with `docker compose up -d` for daemon mode. If an agent will read the logs, first set `TDL_VERBOSITY=normal`, `TDL_DAEMON_LOG_LEVEL=INFO` and `TDL_DRY_RUN=false` in the service's Compose environment, because `docker compose up` has no `-e` option.

Installing on Unraid? See [Install on Unraid](#install-on-unraid) for the template and the first-run login steps.

## Configuration

All configuration is done via environment variables with the `TDL_` prefix. See the [full configuration reference](https://rfsbraz.github.io/telegram-downloader/configuration/) for all options. A [JSON Schema](https://rfsbraz.github.io/telegram-downloader/config.schema.json) describes `config.yaml` for editors and AI agents.

### Sources

```yaml
# Public channel
- TDL_SOURCES_0_URL=https://t.me/channel_name

# Private channel/group (use the t.me/c/ link format)
- TDL_SOURCES_1_URL=https://t.me/c/1234567890/1

# Forum topic (chat_id/topic_id)
- TDL_SOURCES_2_URL=https://t.me/c/1234567890/123
```

### Filters

```yaml
# File extensions (comma-separated)
- TDL_SOURCES_0_FILTERS_EXTENSIONS=.pdf,.epub,.mobi

# Size limits
- TDL_SOURCES_0_FILTERS_MIN_SIZE=100KB
- TDL_SOURCES_0_FILTERS_MAX_SIZE=500MB

# Global defaults (apply to all sources)
- TDL_GLOBAL_FILTERS_EXTENSIONS=.pdf,.epub

# Compressed Telegram photos (opt-in, default off)
- TDL_GLOBAL_FILTERS_INCLUDE_PHOTOS=true
```

### AI agents

An agent can write the config for you. Give it [llms.txt](https://rfsbraz.github.io/telegram-downloader/llms.txt), the [config JSON Schema](https://rfsbraz.github.io/telegram-downloader/config.schema.json) and the [recipes](https://rfsbraz.github.io/telegram-downloader/recipes/), or install the setup skill:

```bash
npx skills add rfsbraz/telegram-downloader --skill telegram-downloader-setup
```

The skill drafts the settings, runs `--validate` and `--preview`, and asks before the first real run.

### Validate

Check the config, the Telegram login, the sources and the storage paths without running anything:

```bash
docker compose run --rm telegram-downloader python3 -m src.main --validate
```

Errors are listed by field path, `--json` prints them as JSON, and the exit code is 1 when a check fails. It downloads nothing, leaves your files, session and state as they are, and never starts a login.

### Dry run

For a structured report of the same preview, run `docker compose run --rm -e TDL_VERBOSITY=normal -e TDL_DAEMON_LOG_LEVEL=INFO telegram-downloader python3 -m src.main --preview --json`. It lists each file with the action and the reason for a skip. It downloads nothing, leaves your files, session and state as they are, and never starts a login.

Preview what a run would download without writing anything:

```yaml
- TDL_DRY_RUN=true
- TDL_DAEMON_ENABLED=false
```

Use this with a single-shot run to check filters first. Nothing is downloaded, and the session directory, `state.db`, cursors, history, and the pending queue are left unchanged. The preview tracks planned files in memory so duplicates and name collisions match a real run. It scans from the current cursor only (pending retries are not included) and does not apply `max_downloads_per_run`, so every match is listed. If dry-run is left on in daemon mode, every check logs a warning.

### Daemon Mode

```yaml
- TDL_DAEMON_ENABLED=true
- TDL_DAEMON_CHECK_INTERVAL=300  # seconds between checks
```

### Post-Download Hook

Run a command after each successful download - extract archives, convert
formats, trigger library scans, move files to watch folders:

```yaml
- TDL_POST_DOWNLOAD_HOOK=unrar x "{file}" "{dir}"
- TDL_POST_DOWNLOAD_HOOK_TIMEOUT=300  # seconds, default 300
```

Available placeholders: `{file}` (absolute path), `{dir}` (parent directory),
`{filename}`, `{extension}`, `{source}` (source display name), `{size}` (bytes).

The command runs without a shell (filenames can't inject arguments) and a
hook failure never marks the download as failed.

### Scheduling & Bandwidth

Control when checks run and how fast downloads go - useful for metered
connections or shared networks:

```yaml
# Only run download checks inside these windows (24h, local time via TZ).
# Multiple windows and cross-midnight windows are supported.
- TDL_SCHEDULE_ACTIVE_HOURS=02:00-08:00,22:00-23:59

# Cap aggregate download speed across all concurrent downloads
- TDL_MAX_DOWNLOAD_SPEED=5MB
```

Outside active hours the daemon stays alive (health checks keep passing)
but skips download checks. A download already in flight when a window
closes is never interrupted. Both settings default to unrestricted.

### Notifications

```yaml
- TDL_NOTIFICATIONS_ENABLED=true
- TDL_NOTIFICATIONS_DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
```

### Metrics

Off by default. When enabled, Prometheus can scrape `/metrics` on port 9184:

```yaml
- TDL_METRICS_ENABLED=true
- TDL_METRICS_PORT=9184
```

See the [metrics guide](https://rfsbraz.github.io/telegram-downloader/metrics/) for the scrape config, the metric list, and a starter Grafana dashboard.

### Docker Environment

```yaml
# User/group ID for file permissions (arr-stack compatible)
- PUID=1000
- PGID=1000

# Timezone
- TZ=Europe/Lisbon

# Store all files in download_dir without per-channel subfolders
- TDL_FLAT_STRUCTURE=true

# Persistent download tracking (enabled by default)
# When enabled, files won't be re-downloaded after being moved/renamed
- TDL_TRACK_DOWNLOADS=true
```

## Examples

Complete Docker Compose configurations for common use cases:

| Example | Description |
|---------|-------------|
| [ebook-forum.yml](examples/ebook-forum.yml) | Download ebooks from forum topics |
| [youtube-archiver.yml](examples/youtube-archiver.yml) | Archive YouTube mirror channels |
| [news-aggregator.yml](examples/news-aggregator.yml) | Aggregate media from news channels |
| [personal-backup.yml](examples/personal-backup.yml) | Backup your saved messages |

## Docker Images

Available from Docker Hub and GitHub Container Registry:

```bash
# Docker Hub
docker pull rfsbraz/telegram-downloader:latest

# GitHub Container Registry
docker pull ghcr.io/rfsbraz/telegram-downloader:latest
```

| Tag | Description |
|-----|-------------|
| `latest` | Latest stable release |
| `edge` | Latest main branch (may be unstable) |
| `v1.2.3` | Specific version |
| `v1.2` | Latest patch for minor version |
| `v1` | Latest minor for major version |
| `sha-abc1234` | Specific commit |

Multi-arch: `linux/amd64` and `linux/arm64` (Raspberry Pi 4+, Apple Silicon, AWS Graviton).

## Install on Unraid

This repository includes a Community Applications XML template at [templates/telegram-downloader.xml](templates/telegram-downloader.xml). It is not listed in the Community Applications store yet. Install it as a user template.

### Add the template

1. Copy `templates/telegram-downloader.xml` to `/boot/config/plugins/dockerMan/templates-user/telegram-downloader.xml` on your Unraid server.
2. Open the **Docker** tab and click **Add Container**.
3. Select **telegram-downloader** from the **Template** dropdown.
4. Set **API ID**, **API Hash**, and **Phone Number** from [my.telegram.org/apps](https://my.telegram.org/apps).
5. Set at least one source URL (`TDL_SOURCES_0_URL`).
6. Confirm the **Downloads** and **Sessions** host paths. The Sessions path also stores download state. Back it up.
7. Click **Apply**.

If the container starts before a session file exists, stop it before the next step.

### First-run authentication

Unraid's container console opens a new shell. It does not attach to the app's stdin, so you cannot enter the Telegram login code there.

Authenticate with a one-shot container that uses the same Sessions path and `PUID`/`PGID` as the template:

```bash
docker run --rm -it \
  -e PUID=99 \
  -e PGID=100 \
  -e TDL_API_ID=YOUR_API_ID \
  -e TDL_API_HASH=YOUR_API_HASH \
  -e TDL_PHONE_NUMBER=+1234567890 \
  -e TDL_DAEMON_ENABLED=false \
  -v /mnt/user/appdata/telegram-downloader:/app/.sessions \
  rfsbraz/telegram-downloader:latest
```

Enter the login code Telegram sends to your account. If two-factor authentication is enabled, enter that password too.

You can omit source URLs in this one-shot command. After login the process exits with an error that no sources are configured. That is expected. The session file is already saved in the Sessions path as `telegram_downloader.session`.

Start the template container after login completes. It reuses the session and runs in daemon mode.

If you later see `AUTH_KEY_UNREGISTERED`, delete `telegram_downloader.session` from the Sessions path, run the one-shot command again, then restart the container.

## Troubleshooting

| Error | Solution |
|-------|----------|
| `PEER_ID_INVALID` | The chat ID is invalid or you haven't joined the chat. Open it in Telegram first. |
| `FloodWait X` | Rate limited by Telegram. The daemon waits automatically. Increase check interval if persistent. |
| `AUTH_KEY_UNREGISTERED` | Session expired or revoked, at startup or mid-run. The daemon notifies once, marks the container unhealthy and waits instead of restarting. Delete `./sessions/telegram_downloader.session`, re-authenticate, then restart. |
| Health check failing | Check logs with `docker compose logs -f` |

See the [troubleshooting guide](https://rfsbraz.github.io/telegram-downloader/troubleshooting/) for more.

## Development

```bash
git clone https://github.com/rfsbraz/telegram-downloader.git
cd telegram-downloader
pip install -r requirements.txt
```

```bash
make test          # all tests with coverage
make unit          # unit tests only
make integration   # integration tests only
make build         # build Docker image
make run           # build + docker compose up
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for full development guidelines.

## License

MIT - see [LICENSE](LICENSE) for details.

## Acknowledgments

- [Kurigram](https://docs.kurigram.icu/) - Telegram MTProto API framework, a maintained fork of [Pyrogram](https://docs.pyrogram.org/)
- [Pydantic](https://docs.pydantic.dev/) - Data validation
- [docker/metadata-action](https://github.com/docker/metadata-action) - Docker tagging

## ☕ Support

If you find this useful and want to support development, you can [buy me a coffee](https://buymeacoffee.com/rfsbraz) - no pressure at all, just a nice way to say thanks.
