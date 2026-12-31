"""Streaming download manager with retry logic and FloodWait handling.

Implements robust download functionality with:
- Streaming to avoid memory exhaustion on large files (2GB+)
- FloodWait handling (respects Telegram's required delay)
- Exponential backoff for transient errors
- Temporary .partial files with atomic rename on success
- Automatic cleanup of partial downloads on failure
"""

import asyncio
import errno
import os
import logging
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Optional

from pyrogram import Client
from pyrogram.types import Message
from pyrogram.errors import FloodWait, FileReferenceExpired

from src.config.schema import Config
from src.organization.deduplicator import is_duplicate, resolve_conflict
from src.client import diskspace
from src.client.ratelimit import RateLimiter

class DiskFullError(OSError):
    """The download volume ran out of space. Retrying cannot help (issue #61)."""


# Extra seconds added to every FloodWait before retrying
FLOOD_WAIT_MARGIN = 5

# Monotonic deadline of the shared FloodWait cooldown. Every download waits
# for it before starting, so one FloodWait holds all downloads.
_cooldown_until = 0.0

# FloodWaits that pyrogram swallowed during the current download call
_swallowed: ContextVar[Optional[list]] = ContextVar("_swallowed", default=None)


class _SwallowedFloodWaitHandler(logging.Handler):
    """Capture FloodWait errors that pyrogram logs instead of raising.

    pyrogram 2.0.106 Client.get_file catches Exception and calls
    log.exception(e), so a FloodWait above sleep_threshold (for example
    during auth.ExportAuthorization) turns into a 0-byte file. The handler
    records the exception for the download running in the current context.
    """

    def emit(self, record: logging.LogRecord) -> None:
        captured = _swallowed.get()
        if captured is None or not record.exc_info:
            return
        exc = record.exc_info[1]
        if isinstance(exc, FloodWait):
            captured.append(exc)


_handler = _SwallowedFloodWaitHandler(level=logging.ERROR)
logging.getLogger("pyrogram.client").addHandler(_handler)


def _flood_seconds(exc: FloodWait) -> float:
    try:
        value = exc.value
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _message_chat_id(message: Message) -> int:
    """Return the chat id for a message, or raise if Telegram omitted it."""
    chat = message.chat
    if chat is None or chat.id is None:
        raise ValueError("Message has no chat id")
    return int(chat.id)


def _start_cooldown(seconds: float) -> float:
    """Extend the shared cooldown and return the wait for this download."""
    global _cooldown_until
    wait = seconds + FLOOD_WAIT_MARGIN
    _cooldown_until = max(_cooldown_until, time.monotonic() + wait)
    if seconds:
        from src.metrics import get_metrics
        get_metrics().record_floodwait(seconds)
    return wait


async def _wait_for_cooldown(log: logging.Logger) -> None:
    remaining = _cooldown_until - time.monotonic()
    if remaining > 0:
        log.info(f"FloodWait cooldown active, waiting {remaining:.0f}s before download")
        await asyncio.sleep(remaining)


def temp_path(dest_path: Path, message_id: int) -> Path:
    """The .partial file a download streams into before it is renamed."""
    return dest_path.with_suffix(dest_path.suffix + f".{message_id}.partial")


async def download_media_with_retry(
    client: Client,
    message: Message,
    dest_path: Path,
    config: Config,
    log: logging.Logger,
    expected_size: int = 0,
    limiter: "RateLimiter | None" = None,
) -> bool:
    """Download media with streaming, retry logic, and FloodWait handling.

    Downloads media to a temporary .partial file and atomically renames to final
    destination on success. Uses streaming to avoid loading entire file in memory.

    After download_media() returns, validates the file is non-empty. Pyrogram may
    silently handle FileReferenceExpired/FloodWait errors internally and write a
    0-byte file instead of raising an exception.

    FloodWait errors are handled specially, whether raised or swallowed and
    logged by pyrogram (see _SwallowedFloodWaitHandler):
    - Sleep for the duration Telegram specifies plus FLOOD_WAIT_MARGIN
    - Hold other downloads until the cooldown ends
    - Do NOT count against retry budget (Telegram mandates the wait)
    - Automatically retry after waiting

    Transient errors use exponential backoff:
    - Retry up to config.max_retries times
    - Delay doubles each retry: base_delay, base_delay*2, base_delay*4, etc.
    - Capped at config.max_delay

    Args:
        client: Authenticated Pyrogram client
        message: Message containing media to download
        dest_path: Final destination path for downloaded file
        config: Configuration with retry settings
        log: Logger instance for progress/error reporting
        expected_size: Expected file size in bytes (for logging context)
        limiter: Optional shared RateLimiter capping aggregate download speed

    Returns:
        True if download succeeded, False if all retries exhausted

    Example:
        >>> success = await download_media_with_retry(
        ...     client, message, Path("/downloads/file.pdf"), config, log
        ... )
        >>> if success:
        ...     print("Download complete")
        ... else:
        ...     print("Download failed after all retries")
    """
    # Create parent directories if needed
    try:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        if e.errno == errno.ENOSPC:
            raise DiskFullError(errno.ENOSPC, f"No space left for {dest_path.name}") from e
        raise

    # Use temporary .partial file during download. The message ID makes the
    # temp name unique so concurrent downloads of same-named files never
    # stream into the same file.
    dest_temp = temp_path(dest_path, message.id)

    # Track cumulative progress so the rate limiter sees byte deltas
    progress_state = {"last": 0}

    def _log_progress(current: int, total: int) -> None:
        """Log download progress at intervals."""
        if total > 0:
            percent = (current / total) * 100
            # Log every 10% to avoid spam
            if int(percent) % 10 == 0 and int(percent) > 0:
                log.debug(f"Download progress: {percent:.1f}% ({current}/{total} bytes)")

    progress_callback: Callable[[int, int], Any]
    if limiter:
        # Async callback: pyrogram awaits coroutine progress callbacks, so
        # the limiter can sleep without blocking the event loop
        async def _async_progress(current: int, total: int) -> None:
            delta = current - progress_state["last"]
            progress_state["last"] = current
            if delta > 0:
                await limiter.throttle(delta)
            _log_progress(current, total)

        progress_callback = _async_progress
    else:
        def _sync_progress(current: int, total: int) -> None:
            _log_progress(current, total)

        progress_callback = _sync_progress

    # Main download loop with retry logic
    # A while loop so FloodWait retries do not use up an attempt
    attempt = 1
    while attempt <= config.max_retries:
        # Each attempt restarts the transfer from zero
        progress_state["last"] = 0
        await _wait_for_cooldown(log)
        swallowed: list = []
        token = _swallowed.set(swallowed)
        try:
            try:
                # Stream download to temporary file
                await client.download_media(
                    message,
                    file_name=str(dest_temp),
                    progress=progress_callback
                )
            finally:
                _swallowed.reset(token)

            # pyrogram logged a FloodWait instead of raising it and wrote an
            # empty file. Wait as Telegram asked and retry the same file.
            if swallowed and (
                not dest_temp.exists() or dest_temp.stat().st_size == 0
            ):
                if dest_temp.exists():
                    dest_temp.unlink()
                wait = _start_cooldown(max(_flood_seconds(e) for e in swallowed))
                log.warning(
                    f"FloodWait during download of {dest_path.name}: "
                    f"waiting {wait:.0f}s, then retrying"
                )
                # The cooldown wait at the top of the loop does the sleeping
                continue

            # The client can log ENOSPC instead of raising it and leave an empty
            # or missing file. If the rest of the file no longer fits, the disk
            # is the cause: stop retrying so the caller keeps it pending.
            if (not dest_temp.exists() or dest_temp.stat().st_size == 0) and (
                diskspace.free_bytes(dest_path.parent) < max(expected_size or 0, 1)
            ):
                if dest_temp.exists():
                    dest_temp.unlink()
                raise DiskFullError(errno.ENOSPC, f"No space left for {dest_path.name}")

            # Validate file is non-empty (pyrogram may silently produce 0-byte
            # files when it handles FileReferenceExpired/FloodWait internally)
            if dest_temp.exists() and dest_temp.stat().st_size == 0:
                dest_temp.unlink()
                if attempt < config.max_retries:
                    delay = min(config.base_delay * (2 ** (attempt - 1)), config.max_delay)
                    log.warning(
                        f"Stale file reference for {dest_path.name}, "
                        f"refreshing and retrying in {delay}s..."
                    )
                    # Re-fetch message to get fresh file references before retry
                    try:
                        fresh = await client.get_messages(
                            chat_id=_message_chat_id(message),
                            message_ids=message.id,
                            replies=0,
                        )
                        if fresh:
                            message = fresh
                    except Exception as ref_err:
                        log.warning(f"Failed to refresh message reference: {ref_err}")
                    await asyncio.sleep(delay)
                    attempt += 1
                    continue
                else:
                    log.error(
                        f"Download produced empty file after "
                        f"{config.max_retries} retries: {dest_path.name}"
                    )
                    return False

            # Validate file size against expected (catches truncated downloads
            # from 503 recovery where pyrogram reports success)
            if expected_size > 0 and dest_temp.exists():
                actual_size = dest_temp.stat().st_size
                if actual_size < int(expected_size * 0.99):  # 1% tolerance
                    dest_temp.unlink()
                    if attempt < config.max_retries:
                        delay = min(config.base_delay * (2 ** (attempt - 1)), config.max_delay)
                        log.warning(
                            f"Size mismatch for {dest_path.name}: "
                            f"expected ~{expected_size} bytes, got {actual_size}. "
                            f"Retrying in {delay}s..."
                        )
                        # Refresh message reference before retry
                        try:
                            fresh = await client.get_messages(
                                chat_id=_message_chat_id(message),
                                message_ids=message.id,
                                replies=0,
                            )
                            if fresh:
                                message = fresh
                        except Exception as ref_err:
                            log.warning(f"Failed to refresh message reference: {ref_err}")
                        await asyncio.sleep(delay)
                        attempt += 1
                        continue
                    else:
                        log.error(
                            f"Download incomplete after {config.max_retries} retries: "
                            f"{dest_path.name} ({actual_size}/{expected_size} bytes)"
                        )
                        return False

            # Publish without clobbering. Path.rename overwrites on POSIX, so
            # two concurrent finishes that both saw dest_path absent could still
            # drop one file. Reserve the name with O_EXCL, then atomically
            # replace that empty placeholder with the finished .partial file.
            while True:
                try:
                    fd = os.open(
                        dest_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                    )
                    os.close(fd)
                except FileExistsError:
                    if is_duplicate(dest_path, dest_temp.stat().st_size):
                        dest_temp.unlink()
                        log.info(
                            f"Skip duplicate at rename: {dest_path.name} "
                            "(same size, downloaded concurrently)"
                        )
                        return True
                    resolved = resolve_conflict(dest_path)
                    log.info(
                        f"Conflict at rename: {dest_path.name} → {resolved.name}"
                    )
                    dest_path = resolved
                    continue
                try:
                    os.replace(dest_temp, dest_path)
                except Exception:
                    # Leave no empty placeholder behind if replace fails
                    try:
                        dest_path.unlink()
                    except OSError:
                        pass
                    raise
                break
            log.info(f"Download complete: {dest_path.name}")
            return True

        except FloodWait as e:
            # FloodWait is special: Telegram mandates the wait, so we MUST respect it
            # Do NOT count this against retry budget - it's not a "failure"
            if dest_temp.exists():
                dest_temp.unlink()
            wait = _start_cooldown(_flood_seconds(e))
            log.warning(f"FloodWait: Telegram requires {e.value}s wait. Sleeping {wait:.0f}s...")
            # The cooldown wait at the top of the loop does the sleeping
            # attempt is not incremented, so this does not count as a retry
            continue

        except FileReferenceExpired:
            # Pyrogram sometimes raises this instead of handling it internally.
            # Re-fetch the message to get a fresh file reference before retrying.
            if dest_temp.exists():
                dest_temp.unlink()
            if attempt < config.max_retries:
                delay = min(config.base_delay * (2 ** (attempt - 1)), config.max_delay)
                log.warning(
                    f"Stale file reference for {dest_path.name}, "
                    f"refreshing and retrying in {delay}s..."
                )
                try:
                    fresh = await client.get_messages(
                        chat_id=_message_chat_id(message),
                        message_ids=message.id,
                        replies=0,
                    )
                    if fresh:
                        message = fresh
                except Exception as ref_err:
                    log.warning(f"Failed to refresh message reference: {ref_err}")
                await asyncio.sleep(delay)
                attempt += 1
                continue
            else:
                log.error(
                    f"Download failed after {config.max_retries} retries "
                    f"(stale file reference): {dest_path.name}"
                )
                return False

        except Exception as e:
            if isinstance(e, OSError) and e.errno == errno.ENOSPC:
                # Disk full: every retry would fail the same way
                if dest_temp.exists():
                    dest_temp.unlink()
                raise DiskFullError(errno.ENOSPC, f"No space left for {dest_path.name}") from e
            # Transient errors: network issues, timeouts, etc.
            if attempt < config.max_retries:
                # Calculate exponential backoff: 2^(attempt-1) * base_delay, capped at max_delay
                delay = min(config.base_delay * (2 ** (attempt - 1)), config.max_delay)
                log.warning(
                    f"Download failed (attempt {attempt}/{config.max_retries}): {e}. "
                    f"Retrying in {delay}s..."
                )

                # Delete partial file on failure (per 01-CONTEXT.md decision)
                if dest_temp.exists():
                    dest_temp.unlink()

                await asyncio.sleep(delay)
                attempt += 1
            else:
                # All retries exhausted
                log.error(
                    f"Download failed after {config.max_retries} retries: {e}"
                )

                # Clean up partial file
                if dest_temp.exists():
                    dest_temp.unlink()

                return False

    # This should never be reached due to return statements in loop
    # But included for completeness
    return False
