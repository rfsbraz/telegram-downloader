#!/bin/sh
set -e

# Support PUID/PGID environment variables (arr-stack convention)
# Defaults to 1000:1000 if not set
PUID=${PUID:-1000}
PGID=${PGID:-1000}

# --validate and --preview only read, so they must leave file ownership alone
READ_ONLY=
for arg in "$@"; do
    case "$arg" in
        --validate|--preview) READ_ONLY=1 ;;
    esac
done

# Update appuser uid/gid if they differ from defaults
if [ "$(id -u appuser)" != "$PUID" ] || [ "$(id -g appuser)" != "$PGID" ]; then
    groupmod -o -g "$PGID" appuser 2>/dev/null || true
    usermod -o -u "$PUID" appuser 2>/dev/null || true
    [ -n "$READ_ONLY" ] || chown -R appuser:appuser /app
fi

# Ensure bind-mounted directories are writable by appuser
for dir in /downloads /app/.sessions; do
    if [ -d "$dir" ] && [ -z "$READ_ONLY" ]; then
        chown -R appuser:appuser "$dir" 2>/dev/null || true
    fi
done

exec gosu appuser "$@"
