# Recipes

Plain-English setups paired with the settings that do them. Each recipe shows the environment variables and the same settings in `config.yaml`. Add your credentials and paths as in the [quick start](quickstart.md). The [configuration reference](configuration.md) lists every setting.

!!! note
    Sources are one setting. If any `TDL_SOURCES_N_*` variable is set, the sources from the environment replace the `sources` list in `config.yaml`.

## With an AI agent

You can describe what you want and let an agent write the config. The files an agent needs:

- [llms.txt](llms.txt) is the index of the docs.
- [config.schema.json](config.schema.json) describes every setting and names its `TDL_` variable.
- The `telegram-downloader-setup` skill drives the whole flow: it drafts the config, runs `--validate`, runs `--preview`, and asks before the first real run.

Install the skill with the [skills CLI](https://github.com/vercel-labs/skills):

```bash
npx skills add rfsbraz/telegram-downloader --skill telegram-downloader-setup
```

Then ask your agent something like "set up Telegram Media Downloader to grab the PDFs from this channel". The Telegram login is the one step you do yourself, because it needs the code Telegram sends you.

## Check a recipe before running it

Both commands read only. They download nothing, leave your files, session and state as they are, and never start a login.

```bash
docker compose run --rm telegram-downloader python3 -m src.main --validate
docker compose run --rm -e TDL_VERBOSITY=normal -e TDL_DAEMON_LOG_LEVEL=INFO telegram-downloader python3 -m src.main --preview --json
```

See [Validate the config](configuration.md#validate-the-config) and [Preview report](configuration.md#preview-report).

## I want only the PDFs and EPUBs from one channel

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_SOURCES_0_FILTERS_EXTENSIONS=.pdf,.epub
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
        filters:
          extensions: [".pdf", ".epub"]
    ```

## I want videos between 50 MB and 2 GB from a channel

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_videos
    - TDL_SOURCES_0_FILTERS_EXTENSIONS=.mp4,.mkv
    - TDL_SOURCES_0_FILTERS_MIN_SIZE=50MB
    - TDL_SOURCES_0_FILTERS_MAX_SIZE=2GB
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_videos
        filters:
          extensions: [".mp4", ".mkv"]
          min_size: 50MB
          max_size: 2GB
    ```

## I want two channels with different rules

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_SOURCES_0_FILTERS_EXTENSIONS=.pdf,.epub
    - TDL_SOURCES_1_URL=https://t.me/example_music
    - TDL_SOURCES_1_FILTERS_EXTENSIONS=.mp3,.flac
    - TDL_SOURCES_1_FILTERS_MAX_SIZE=200MB
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
        filters:
          extensions: [".pdf", ".epub"]
      - url: https://t.me/example_music
        filters:
          extensions: [".mp3", ".flac"]
          max_size: 200MB
    ```

## I want only files posted since the start of 2026

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_GLOBAL_FILTERS_ONLY_AFTER=2026-01-01
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
    global_filters:
      only_after: "2026-01-01"
    ```

## I want to skip any file with sample or trailer in the name

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_videos
    - TDL_GLOBAL_FILTERS_EXTENSIONS=.mp4,.mkv
    - TDL_GLOBAL_FILTERS_EXCLUDE_PATTERNS=*sample*,*trailer*
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_videos
    global_filters:
      extensions: [".mp4", ".mkv"]
      exclude_patterns: ["*sample*", "*trailer*"]
    ```

## I want the photos from a family group as well as its documents

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/c/1234567890
    - TDL_GLOBAL_FILTERS_EXTENSIONS=.pdf
    - TDL_GLOBAL_FILTERS_INCLUDE_PHOTOS=true
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/c/1234567890
    global_filters:
      extensions: [".pdf"]
      include_photos: true
    ```

## I want one topic of a forum group

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/c/1234567890/123
    - TDL_SOURCES_0_NAME=Ebook Releases
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/c/1234567890/123
        name: Ebook Releases
    ```

## I want it to check every hour, only at night, at no more than 5 MB/s

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_DAEMON_ENABLED=true
    - TDL_DAEMON_CHECK_INTERVAL=3600
    - TDL_SCHEDULE_ACTIVE_HOURS=01:00-07:00
    - TDL_MAX_DOWNLOAD_SPEED=5MB
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
    daemon:
      enabled: true
      check_interval: 3600
    schedule_active_hours: "01:00-07:00"
    max_download_speed: 5MB
    ```

## I want a Discord message when downloads finish

Notifications are sent by daemon mode, so this recipe turns it on.

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_DAEMON_ENABLED=true
    - TDL_NOTIFICATIONS_ENABLED=true
    - TDL_NOTIFICATIONS_DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/123/abc
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
    daemon:
      enabled: true
    notifications:
      enabled: true
      discord_webhook_url: https://discord.com/api/webhooks/123/abc
    ```

## I want all files in one folder, without a subfolder per channel

=== "Environment Variables"

    ```yaml
    - TDL_SOURCES_0_URL=https://t.me/example_books
    - TDL_FLAT_STRUCTURE=true
    ```

=== "config.yaml"

    ```yaml
    sources:
      - url: https://t.me/example_books
    flat_structure: true
    ```
