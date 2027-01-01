"""
Read-only configuration check behind `python -m src.main --validate`.

Checks, in order: the config, the storage paths, the Telegram login and each
source. It reports problems by field path and never downloads or writes
anything: the session is opened from a throwaway copy (the same read-only
path dry-run uses), directories are not created, and no state is touched.
"""
import json
import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path

from src.client import create_client, diskspace
from src.client.errors import AUTH_ERRORS
from src.config import ConfigError, load_config
from src.config.loader import boolean_env_errors
from src.config.source_parser import (
    build_filters,
    configured_topic_id,
    parse_sources,
    validate_source_access,
)
from src.config.url_parser import parse_telegram_url
from src.filters.pattern import regex_error
from src.sources.forum_topic import forum_topic_problem

NOT_LOGGED_IN = "The session is not logged in. Run the downloader once interactively to log in."
CHECKS = ("config", "storage", "telegram", "sources")
SESSION_FILE = "telegram_downloader.session"


class _Report:
    def __init__(self) -> None:
        self.status = {name: "skipped" for name in CHECKS}
        self.errors: list[dict] = []
        self.warnings: list[str] = []

    def error(self, check: str, path: str | None, message: str) -> None:
        self.status[check] = "error"
        self.errors.append({"check": check, "path": path, "message": message})

    def done(self, check: str) -> None:
        if self.status[check] != "error":
            self.status[check] = "ok"

    def as_dict(self) -> dict:
        return {
            "ok": not self.errors,
            "checks": [{"name": n, "status": self.status[n]} for n in CHECKS],
            "errors": self.errors,
            "warnings": self.warnings,
        }


@contextmanager
def _captured_errors(name: str):
    """Collect the error messages a logger emits, without printing them."""
    messages: list[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.ERROR:
                messages.append(record.getMessage())

    logger = logging.getLogger(name)
    handler = Collect()
    propagate = logger.propagate
    logger.addHandler(handler)
    logger.propagate = False
    try:
        yield messages
    finally:
        logger.removeHandler(handler)
        logger.propagate = propagate


def _check_patterns(filters, prefix: str, report: _Report) -> None:
    """A regex that does not compile fails its source at match time, so say so now."""
    for field in ("include_patterns", "exclude_patterns"):
        for i, pattern in enumerate(getattr(filters, field, None) or []):
            message = regex_error(pattern)
            if message:
                report.error("config", f"{prefix}.{field}[{i}]", message)


def _check_config_sources(cfg, report: _Report) -> None:
    """Offline checks on sources and filters, with their field paths."""
    if not cfg.sources:
        report.error("config", "sources", "At least one source is required")
    try:
        build_filters(cfg.global_filters)
    except Exception as e:
        report.error("config", "global_filters", str(e))
    _check_patterns(cfg.global_filters, "global_filters", report)
    for i, source in enumerate(cfg.sources):
        if source.url:
            try:
                parse_telegram_url(source.url)
            except Exception as e:
                report.error("config", f"sources[{i}].url", str(e))
        elif source.chat_id is None:
            report.error("config", f"sources[{i}]", "Either url or chat_id must be provided")
        if source.filters:
            try:
                build_filters(source.filters)
            except Exception as e:
                report.error("config", f"sources[{i}].filters", str(e))
            _check_patterns(source.filters, f"sources[{i}].filters", report)


def _check_storage(cfg, report: _Report) -> bool:
    """Read-only checks on the paths. Returns False when no session is available."""
    download_dir = Path(cfg.download_dir)
    nearest = download_dir
    try:
        while not nearest.exists() and not nearest.is_symlink() and nearest != nearest.parent:
            nearest = nearest.parent
        if not nearest.is_dir():
            report.error("storage", "download_dir", f"{nearest} is not a directory, so {download_dir} cannot be created")
        elif not os.access(nearest, os.W_OK | os.X_OK):
            report.error("storage", "download_dir", f"{download_dir} is not writable (checked {nearest})")
    except OSError as e:
        report.error("storage", "download_dir", f"Cannot inspect {download_dir}: {e}")
    try:
        reserve = diskspace.reserve_bytes(cfg)
        free = diskspace.free_bytes(download_dir)
    except Exception as e:
        report.error("storage", "min_free_space", str(e))
    else:
        if reserve and free < reserve:
            report.error(
                "storage",
                "min_free_space",
                f"Free space on {nearest} is {free} bytes, below the reserve of {reserve} bytes",
            )

    session_ok = True
    if not getattr(cfg, "session_string", None):
        session_dir = Path(cfg.session_dir)
        session_file = session_dir / SESSION_FILE
        try:
            if not session_file.is_file():
                session_ok = False
                report.error(
                    "storage",
                    "session_dir",
                    f"No session file at {session_file}. Run the downloader once "
                    "interactively to log in.",
                )
            elif not os.access(session_file, os.R_OK):
                session_ok = False
                report.error("storage", "session_dir", f"The session file {session_file} is not readable")
            elif not cfg.dry_run and not (
                os.access(session_file, os.W_OK) and os.access(session_dir, os.W_OK | os.X_OK)
            ):
                # A real run updates the session and creates state files beside it
                session_ok = False
                report.error("storage", "session_dir", f"{session_dir} and the session file in it must be writable")
        except OSError as e:
            session_ok = False
            report.error("storage", "session_dir", f"Cannot inspect {session_file}: {e}")
    report.done("storage")
    return session_ok


async def _check_sources(cfg, client, report: _Report) -> None:
    try:
        async for _ in client.get_dialogs():
            pass
    except Exception as e:
        report.warnings.append(f"Chat list loading failed: {e}. Private t.me/c/ links may not resolve.")

    for i, source in enumerate(cfg.sources):
        one = cfg.model_copy(update={"sources": [source]})
        with _captured_errors("downloader") as logged:
            try:
                resolved = await parse_sources(one, client)
                resolved = await validate_source_access(resolved, client)
            except ConfigError as e:
                report.error("sources", f"sources[{i}]", str(e))
                continue
        if not resolved:
            message = logged[0] if logged else "Source could not be resolved"
            message = re.sub(r"^Source \d+", f"Source {i + 1}", message)
            report.error("sources", f"sources[{i}]", message)
            continue
        topic_id = configured_topic_id(source)
        if topic_id is not None:
            problem = await forum_topic_problem(client, resolved[0][0], topic_id)
            if problem:
                report.error("sources", f"sources[{i}]", problem)
    report.done("sources")


async def validate(config_path: str = "/app/config.yaml") -> dict:
    """Run every check and return the report."""
    report = _Report()

    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        if e.errors:
            for err in e.errors:
                report.error("config", err["path"], err["message"])
        else:
            report.error("config", None, str(e))
        return report.as_dict()
    except Exception as e:
        report.error("config", None, f"Cannot load the config: {e}")
        return report.as_dict()
    for err in boolean_env_errors():
        report.error("config", err["path"], err["message"])
    _check_config_sources(cfg, report)
    report.done("config")
    if report.errors:
        return report.as_dict()

    if not _check_storage(cfg, report):
        return report.as_dict()

    # dry_run makes create_client open a throwaway copy of the session file
    try:
        client = create_client(cfg.model_copy(update={"dry_run": True}))
    except (ValueError, OSError) as e:
        report.error("telegram", None, str(e))
        return report.as_dict()
    try:
        if not await client.connect():
            report.error("telegram", None, NOT_LOGGED_IN)
            return report.as_dict()
        await client.get_me()
        report.done("telegram")
        await _check_sources(cfg, client, report)
    except AUTH_ERRORS as e:
        report.error("telegram", None, f"Telegram rejected the session: {e}")
    except Exception as e:
        report.error("telegram", None, f"Cannot reach Telegram: {e}")
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
        session_copy = getattr(client, "_dry_run_session_tmpdir", None)
        if session_copy is not None:
            session_copy.cleanup()
    return report.as_dict()


def format_report(report: dict) -> str:
    lines = [f"{c['name']:<9} {c['status'].upper()}" for c in report["checks"]]
    for err in report["errors"]:
        where = err["path"] or err["check"]
        lines.append(f"  error  {where}: {err['message']}")
    for warning in report["warnings"]:
        lines.append(f"  warning  {warning}")
    lines.append("RESULT: " + ("OK" if report["ok"] else "FAILED"))
    return "\n".join(lines)


async def run_validate(config_path: str = "/app/config.yaml", json_output: bool = False) -> int:
    """Print the report and return the exit code: 0 when everything passed, else 1."""
    report = await validate(config_path)
    print(json.dumps(report, indent=2) if json_output else format_report(report))
    return 0 if report["ok"] else 1
