"""
python -m src.main --validate (issue #143).

Checks the config, the Telegram login, each source and the storage paths,
reports errors by field path, and never downloads or writes anything.
"""
import json
import logging
import os
import runpy
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pyrogram import Client

from src.cli import parse_args
from src.config.loader import ConfigError, load_config
from src.validate import run_validate, validate
from tests.unit.client.test_session_compat import FIXTURE, SESSION_NAME

ENV_KEYS = ("API_ID", "API_HASH", "DOWNLOAD_DIR")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("TDL_") or key in ENV_KEYS:
            monkeypatch.delenv(key)


def write_config(tmp_path, extra=""):
    path = tmp_path / "config.yaml"
    path.write_text(
        "api_id: 12345\n"
        "api_hash: dummyhash\n"
        f"download_dir: {tmp_path / 'downloads'}\n"
        f"session_dir: {tmp_path / 'sessions'}\n"
        "min_free_space: '0'\n"
        "sources:\n"
        "  - url: https://t.me/example\n"
        + extra
    )
    return str(path)


def make_session(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session = session_dir / f"{SESSION_NAME}.session"
    con = sqlite3.connect(session)
    con.executescript(FIXTURE.read_text())
    con.close()
    return session


def snapshot(root):
    """Every path under root with its size and mtime, so any write shows up."""
    return {
        str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
    }


def fake_telegram(monkeypatch, *, authorized=True, chat_error=None, calls=None):
    """Stand in for the network only. The real client factory still runs."""
    calls = calls if calls is not None else []

    async def connect(self):
        calls.append("connect")
        return authorized

    async def disconnect(self):
        calls.append("disconnect")

    async def get_me(self):
        calls.append("get_me")
        return SimpleNamespace(first_name="Test", last_name=None)

    async def get_dialogs(self):
        calls.append("get_dialogs")
        for _ in ():
            yield _

    async def get_chat(self, chat_id):
        calls.append(f"get_chat:{chat_id}")
        if chat_error:
            raise chat_error
        from pyrogram.enums import ChatType
        return SimpleNamespace(id=-100111, type=ChatType.CHANNEL, title="Example")

    def forbidden(name):
        # validate swallows exceptions from its Telegram calls, so a raise alone
        # would be hidden. Record the call so a test can see it happened.
        def refuse(*args, **kwargs):
            calls.append(f"forbidden:{name}")
            raise AssertionError(f"validate must not call {name}")
        return refuse

    monkeypatch.setattr(Client, "connect", connect)
    monkeypatch.setattr(Client, "disconnect", disconnect)
    monkeypatch.setattr(Client, "get_me", get_me)
    monkeypatch.setattr(Client, "get_dialogs", get_dialogs)
    monkeypatch.setattr(Client, "get_chat", get_chat)
    for name in ("download_media", "stream_media", "get_messages", "get_chat_history", "read_chat_history"):
        monkeypatch.setattr(Client, name, forbidden(name))
    return calls


class TestValidateWritesNothing:
    @pytest.mark.asyncio
    async def test_a_full_run_changes_nothing_on_disk(self, tmp_path, monkeypatch):
        session = make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        config_path = write_config(tmp_path)
        before = snapshot(tmp_path)
        session_bytes = session.read_bytes()
        calls = fake_telegram(monkeypatch)

        report = await validate(config_path)

        assert report["ok"] is True, report
        assert "get_me" in calls and "get_chat:example" in calls
        assert report["warnings"] == []
        assert calls == [
            "connect", "get_me", "get_dialogs", "get_chat:example", "get_chat:-100111", "disconnect",
        ]
        assert snapshot(tmp_path) == before
        assert session.read_bytes() == session_bytes

    @pytest.mark.asyncio
    async def test_does_not_create_missing_directories(self, tmp_path, monkeypatch):
        config_path = write_config(tmp_path)
        before = snapshot(tmp_path)
        fake_telegram(monkeypatch)

        report = await validate(config_path)

        assert report["ok"] is False
        assert snapshot(tmp_path) == before
        assert not (tmp_path / "downloads").exists()
        assert not (tmp_path / "sessions").exists()

    @pytest.mark.asyncio
    async def test_uses_the_read_only_session_copy(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        seen = []
        from src import validate as validate_module

        real = validate_module.create_client
        monkeypatch.setattr(
            validate_module, "create_client", lambda cfg: (seen.append(cfg.dry_run), real(cfg))[1]
        )
        fake_telegram(monkeypatch)

        await validate(write_config(tmp_path))

        assert seen == [True]


class TestConfigErrors:
    @pytest.mark.asyncio
    async def test_reports_the_field_path(self, tmp_path, monkeypatch):
        config_path = write_config(tmp_path, "daemon:\n  check_interval: 5\n")
        fake_telegram(monkeypatch)

        report = await validate(config_path)

        assert report["ok"] is False
        assert {"check": "config", "path": "daemon.check_interval"} == {
            k: report["errors"][0][k] for k in ("check", "path")
        }
        assert "60" in report["errors"][0]["message"]

    @pytest.mark.asyncio
    async def test_indexed_paths_for_sources(self, tmp_path):
        config_path = write_config(tmp_path, "  - url: https://t.me/second\n    chat_id: abc\n")

        report = await validate(config_path)

        assert [e["path"] for e in report["errors"]] == ["sources[1].chat_id"]

    @pytest.mark.asyncio
    async def test_missing_required_setting_is_named(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("api_hash: x\n")

        report = await validate(str(path))

        assert [e["path"] for e in report["errors"]] == ["api_id"]

    @pytest.mark.asyncio
    async def test_missing_file_is_one_error_without_a_path(self, tmp_path):
        report = await validate(str(tmp_path / "nope.yaml"))

        assert report["ok"] is False
        assert report["errors"][0]["check"] == "config"
        assert report["errors"][0]["path"] is None

    @pytest.mark.asyncio
    async def test_bad_source_url_points_at_the_source(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("api_id: 1\napi_hash: x\nsources:\n  - url: not-a-telegram-link\n")

        report = await validate(str(path))

        assert [e["path"] for e in report["errors"]] == ["sources[0].url"]

    @pytest.mark.asyncio
    async def test_later_checks_are_skipped_after_a_config_error(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch)
        path = tmp_path / "config.yaml"
        path.write_text("api_hash: x\n")

        report = await validate(str(path))

        assert calls == []
        statuses = {c["name"]: c["status"] for c in report["checks"]}
        assert statuses == {
            "config": "error",
            "storage": "skipped",
            "telegram": "skipped",
            "sources": "skipped",
        }

    @pytest.mark.asyncio
    async def test_never_echoes_the_api_hash(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("api_id: nope\napi_hash: supersecretvalue\n")

        report = await validate(str(path))

        assert "supersecretvalue" not in json.dumps(report)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "content",
        [
            'api_id: 1\napi_hash: "supersecretvalue\n',
            "api_id: 1\napi_hash: 'supersecretvalue\n",
            "api_hash: !!supersecretvalue x\n",
            "api_hash: *supersecretvalue\n",
        ],
        ids=["unterminated-double-quote", "unterminated-single-quote", "unknown-tag", "undefined-alias"],
    )
    async def test_malformed_yaml_never_echoes_the_api_hash(self, tmp_path, capsys, content):
        path = tmp_path / "config.yaml"
        path.write_text(content)

        report = await validate(str(path))
        text_code = await run_validate(str(path))
        text = capsys.readouterr()
        json_code = await run_validate(str(path), json_output=True)
        as_json = capsys.readouterr()

        assert report["ok"] is False
        assert text_code == 1 and json_code == 1
        for output in (json.dumps(report), text.out + text.err, as_json.out + as_json.err):
            assert "supersecretvalue" not in output
        assert "Invalid YAML syntax" in json.dumps(report)

    def test_malformed_yaml_is_sanitized_for_normal_startup_too(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("api_hash: !!supersecretvalue x\n")

        with pytest.raises(ConfigError) as info:
            load_config(str(path))

        assert "supersecretvalue" not in str(info.value)
        assert str(info.value) == "Invalid YAML syntax at line 1, column 11"


class TestTelegramAndStorage:
    @pytest.mark.asyncio
    async def test_missing_session_file(self, tmp_path, monkeypatch):
        (tmp_path / "sessions").mkdir()
        calls = fake_telegram(monkeypatch)

        report = await validate(write_config(tmp_path))

        assert report["ok"] is False
        assert any(e["check"] == "storage" and e["path"] == "session_dir" for e in report["errors"])
        assert "connect" not in calls

    @pytest.mark.asyncio
    async def test_session_that_is_not_logged_in(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        calls = fake_telegram(monkeypatch, authorized=False)

        report = await validate(write_config(tmp_path))

        assert report["ok"] is False
        assert [e["check"] for e in report["errors"]] == ["telegram"]
        assert "get_me" not in calls
        assert "disconnect" in calls

    @pytest.mark.asyncio
    async def test_inaccessible_source_is_reported_by_path(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        fake_telegram(monkeypatch, chat_error=Exception("CHAT_FORBIDDEN"))

        report = await validate(write_config(tmp_path))

        assert report["ok"] is False
        assert [e["path"] for e in report["errors"]] == ["sources[0]"]
        assert "forbidden" in report["errors"][0]["message"].lower()

    @pytest.mark.asyncio
    async def test_low_free_space_is_an_error(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        fake_telegram(monkeypatch)
        path = Path(write_config(tmp_path))
        path.write_text(path.read_text().replace("min_free_space: '0'", "min_free_space: 900TB"))

        report = await validate(str(path))

        assert [e["path"] for e in report["errors"]] == ["min_free_space"]


class TestMoreFailureModes:
    @pytest.mark.asyncio
    async def test_download_dir_that_is_a_file(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        (tmp_path / "downloads").write_text("not a directory")
        fake_telegram(monkeypatch)

        report = await validate(write_config(tmp_path))

        assert [e["path"] for e in report["errors"]] == ["download_dir"]
        assert "not a directory" in report["errors"][0]["message"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("below", [False, True])
    async def test_dangling_symlink_download_dir_is_an_error(self, tmp_path, monkeypatch, below):
        make_session(tmp_path)
        (tmp_path / "downloads").symlink_to(tmp_path / "missing-target")
        path = Path(write_config(tmp_path))
        if below:
            path.write_text(path.read_text().replace("downloads", "downloads/sub"))
        fake_telegram(monkeypatch)

        report = await validate(str(path))

        assert [e["path"] for e in report["errors"]] == ["download_dir"]

    @pytest.mark.asyncio
    async def test_download_dir_below_a_file(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        (tmp_path / "downloads").write_text("not a directory")
        path = Path(write_config(tmp_path))
        path.write_text(path.read_text().replace("downloads", "downloads/sub"))
        fake_telegram(monkeypatch)

        report = await validate(str(path))

        assert [e["path"] for e in report["errors"]] == ["download_dir"]

    @pytest.mark.asyncio
    async def test_session_that_cannot_be_copied_is_a_report_not_a_traceback(
        self, tmp_path, monkeypatch
    ):
        make_session(tmp_path)
        fake_telegram(monkeypatch)
        from src import validate as validate_module

        def denied(cfg):
            raise PermissionError("[Errno 13] Permission denied")

        monkeypatch.setattr(validate_module, "create_client", denied)

        report = await validate(write_config(tmp_path))

        assert report["ok"] is False
        assert [e["check"] for e in report["errors"]] == ["telegram"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
    @pytest.mark.asyncio
    async def test_unreadable_session_file(self, tmp_path, monkeypatch):
        session = make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        session.chmod(0)
        fake_telegram(monkeypatch)
        try:
            report = await validate(write_config(tmp_path))
        finally:
            session.chmod(0o600)

        assert [(e["check"], e["path"]) for e in report["errors"]] == [("storage", "session_dir")]

    @pytest.mark.asyncio
    async def test_invalid_regex_filter_is_a_config_error(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        fake_telegram(monkeypatch)
        config = write_config(tmp_path, "    filters:\n      include_patterns: ['[']\n")
        report = await validate(config)

        assert report["ok"] is False
        assert [(e["check"], e["path"]) for e in report["errors"]] == [
            ("config", "sources[0].filters.include_patterns[0]")
        ]
        assert "[" in report["errors"][0]["message"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "pattern",
        ["a{4294967296}", "(" * 600 + "a" + ")" * 600],
        ids=["repeat-too-large", "deeply-nested-groups"],
    )
    async def test_regex_that_cannot_be_compiled_is_a_field_path_error(
        self, tmp_path, monkeypatch, capsys, pattern
    ):
        make_session(tmp_path)
        fake_telegram(monkeypatch)
        config = write_config(tmp_path)
        with open(config, "a") as f:
            f.write(f"global_filters:\n  include_patterns: ['{pattern}']\n")

        code = await run_validate(config, json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert [(e["check"], e["path"]) for e in report["errors"]] == [
            ("config", "global_filters.include_patterns[0]")
        ]

    @pytest.mark.asyncio
    async def test_bad_wildcard_explains_why_it_was_a_regex(self, tmp_path, monkeypatch):
        make_session(tmp_path)
        fake_telegram(monkeypatch)
        config = write_config(tmp_path)
        with open(config, "a") as f:
            f.write("global_filters:\n  exclude_patterns: ['*.tmp', '*(1)*']\n")
        report = await validate(config)

        assert [(e["check"], e["path"]) for e in report["errors"]] == [
            ("config", "global_filters.exclude_patterns[1]")
        ]
        message = report["errors"][0]["message"]
        assert "*(1)*" in message
        assert "contains '('" in message
        assert "treated as a regex" in message

    @pytest.mark.asyncio
    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
    async def test_session_that_a_real_run_could_not_update(self, tmp_path, monkeypatch):
        session = make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        session.chmod(0o400)
        fake_telegram(monkeypatch)
        try:
            report = await validate(write_config(tmp_path))
        finally:
            session.chmod(0o600)

        assert [(e["check"], e["path"]) for e in report["errors"]] == [("storage", "session_dir")]

    @pytest.mark.asyncio
    async def test_read_only_session_is_fine_for_a_dry_run(self, tmp_path, monkeypatch):
        session = make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        session.chmod(0o400)
        monkeypatch.setenv("TDL_DRY_RUN", "true")
        fake_telegram(monkeypatch)
        try:
            report = await validate(write_config(tmp_path))
        finally:
            session.chmod(0o600)

        assert report["errors"] == []

    @pytest.mark.asyncio
    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
    @pytest.mark.parametrize("setting, path", [("download_dir", "download_dir"), ("session_dir", "session_dir")])
    async def test_directory_that_cannot_be_searched_is_a_report(self, setting, path, tmp_path, monkeypatch):
        locked = tmp_path / "locked"
        locked.mkdir()
        fake_telegram(monkeypatch)
        config = Path(write_config(tmp_path))
        config.write_text(
            config.read_text().replace(str(tmp_path / ("downloads" if setting == "download_dir" else "sessions")), str(locked / "inner"))
        )
        locked.chmod(0)
        try:
            report = await validate(str(config))
        finally:
            locked.chmod(0o700)

        assert report["ok"] is False
        assert path in [e["path"] for e in report["errors"]]

    @pytest.mark.asyncio
    async def test_yaml_that_is_not_a_mapping(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("- foo\n- bar\n")

        report = await validate(str(path))

        assert report["ok"] is False
        assert report["errors"][0]["check"] == "config"
        assert "mapping" in report["errors"][0]["message"]

    @pytest.mark.asyncio
    async def test_unexpected_loader_failure_is_still_a_report(self, tmp_path, monkeypatch):
        from src import validate as validate_module

        def boom(path):
            raise RuntimeError("something odd")

        monkeypatch.setattr(validate_module, "load_config", boom)

        report = await validate(str(tmp_path / "config.yaml"))

        assert report["ok"] is False and "something odd" in report["errors"][0]["message"]


class TestEnvironmentErrorPaths:
    """Bad values in TDL_ variables fail before pydantic sees them, but keep their field path."""

    @pytest.mark.parametrize(
        "variable,path",
        [
            ("TDL_API_ID", "api_id"),
            ("TDL_SOURCES_1_CHAT_ID", "sources[1].chat_id"),
            ("TDL_SOURCES_0_TOPIC_ID", "sources[0].topic_id"),
            ("TDL_DAEMON_CHECK_INTERVAL", "daemon.check_interval"),
            ("TDL_METRICS_PORT", "metrics.port"),
            ("TDL_MAX_RETRIES", "max_retries"),
        ],
    )
    @pytest.mark.asyncio
    async def test_integer_variable(self, variable, path, monkeypatch, tmp_path):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.setenv(variable, "abc")

        report = await validate(str(tmp_path / "missing.yaml"))

        assert [e["path"] for e in report["errors"]] == [path]
        assert "abc" not in report["errors"][0]["message"]


BOOL_ENV_PATHS = [
    ("TDL_DRY_RUN", "dry_run"),
    ("TDL_TEST_MODE", "test_mode"),
    ("TDL_TRACK_DOWNLOADS", "track_downloads"),
    ("TDL_DAEMON_ENABLED", "daemon.enabled"),
    ("TDL_NOTIFICATIONS_ENABLED", "notifications.enabled"),
    ("TDL_METRICS_ENABLED", "metrics.enabled"),
    ("TDL_GLOBAL_FILTERS_ALLOW_ARCHIVES", "global_filters.allow_archives"),
    ("TDL_GLOBAL_FILTERS_INCLUDE_PHOTOS", "global_filters.include_photos"),
    ("TDL_SOURCES_0_FILTERS_ALLOW_ARCHIVES", "sources[0].filters.allow_archives"),
    ("TDL_SOURCES_0_FILTERS_INCLUDE_PHOTOS", "sources[0].filters.include_photos"),
]


class TestStrictBooleanEnvironmentValues:
    """A misspelt boolean such as TDL_DRY_RUN=ture must not be read as false."""

    @pytest.mark.parametrize("variable,path", BOOL_ENV_PATHS)
    @pytest.mark.parametrize("json_output", [False, True])
    @pytest.mark.asyncio
    async def test_validate_reports_a_misspelt_boolean_by_field_path(
        self, variable, path, json_output, monkeypatch, tmp_path, capsys
    ):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.setenv(variable, "ture")

        code = await run_validate(str(tmp_path / "missing.yaml"), json_output=json_output)

        out = capsys.readouterr().out
        assert code == 1
        if json_output:
            report = json.loads(out)
            assert report["ok"] is False
            boolean_errors = [e for e in report["errors"] if e["message"] == "Value must be a boolean"]
            assert [e["path"] for e in boolean_errors] == [path]
        else:
            assert path in out

    @pytest.mark.parametrize("variable", ["TDL_DRY_RUN", "TDL_TEST_MODE"])
    def test_startup_rejects_a_misspelt_safety_boolean(self, variable, monkeypatch, tmp_path):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.setenv(variable, "ture")

        with pytest.raises(ConfigError, match="boolean"):
            load_config(str(tmp_path / "missing.yaml"))

    @pytest.mark.parametrize(
        "variable,read",
        [
            ("TDL_TRACK_DOWNLOADS", lambda c: c.track_downloads),
            ("TDL_DAEMON_ENABLED", lambda c: c.daemon.enabled),
            ("TDL_NOTIFICATIONS_ENABLED", lambda c: c.notifications.enabled),
            ("TDL_METRICS_ENABLED", lambda c: c.metrics.enabled),
            ("TDL_GLOBAL_FILTERS_ALLOW_ARCHIVES", lambda c: c.global_filters.allow_archives),
            ("TDL_GLOBAL_FILTERS_INCLUDE_PHOTOS", lambda c: c.global_filters.include_photos),
        ],
    )
    def test_startup_warns_and_uses_the_default_for_other_booleans(
        self, variable, read, monkeypatch, tmp_path, caplog
    ):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.delenv(variable, raising=False)
        default = read(load_config(str(tmp_path / "missing.yaml")))
        monkeypatch.setenv(variable, "ture")

        with caplog.at_level(logging.WARNING):
            cfg = load_config(str(tmp_path / "missing.yaml"))

        assert read(cfg) is default
        assert variable in caplog.text

    @pytest.mark.parametrize(
        "variable,field",
        [
            ("TDL_SOURCES_0_FILTERS_ALLOW_ARCHIVES", "allow_archives"),
            ("TDL_SOURCES_0_FILTERS_INCLUDE_PHOTOS", "include_photos"),
        ],
    )
    def test_startup_warns_and_ignores_a_misspelt_per_source_boolean(
        self, variable, field, monkeypatch, tmp_path, caplog
    ):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.setenv("TDL_SOURCES_0_URL", "https://t.me/example")
        monkeypatch.setenv(variable, "ture")

        with caplog.at_level(logging.WARNING):
            cfg = load_config(str(tmp_path / "missing.yaml"))

        filters = cfg.sources[0].filters
        assert filters is None or getattr(filters, field) is None
        assert variable in caplog.text

    @pytest.mark.parametrize(
        "value,expected",
        [("true", True), ("TRUE", True), ("1", True), ("yes", True), ("on", True),
         ("false", False), ("False", False), ("0", False), ("no", False), ("off", False)],
    )
    def test_documented_spellings_still_work(self, value, expected, monkeypatch, tmp_path):
        monkeypatch.setenv("TDL_API_ID", "1")
        monkeypatch.setenv("TDL_API_HASH", "x")
        monkeypatch.setenv("TDL_DRY_RUN", value)

        assert load_config(str(tmp_path / "missing.yaml")).dry_run is expected


FALLBACK_BOOL_ENV = [
    ("TDL_TRACK_DOWNLOADS", lambda c: c.track_downloads, False),
    ("TDL_DAEMON_ENABLED", lambda c: c.daemon.enabled, False),
    ("TDL_NOTIFICATIONS_ENABLED", lambda c: c.notifications.enabled, False),
    ("TDL_METRICS_ENABLED", lambda c: c.metrics.enabled, False),
    ("TDL_GLOBAL_FILTERS_ALLOW_ARCHIVES", lambda c: c.global_filters.allow_archives, False),
    ("TDL_GLOBAL_FILTERS_INCLUDE_PHOTOS", lambda c: c.global_filters.include_photos, False),
]


def set_base_env(monkeypatch):
    monkeypatch.setenv("TDL_API_ID", "1")
    monkeypatch.setenv("TDL_API_HASH", "x")
    monkeypatch.setenv("TDL_SOURCES_0_URL", "https://t.me/example")


class TestEmptyAndUnrelatedBooleanEnvironmentValues:
    """An empty boolean value behaved as false on main, and only known boolean settings are booleans."""

    @pytest.mark.parametrize("variable", ["TDL_DRY_RUN", "TDL_TEST_MODE"])
    def test_startup_treats_an_empty_safety_boolean_as_false_like_main(
        self, variable, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv(variable, "")

        cfg = load_config(str(tmp_path / "missing.yaml"))

        assert getattr(cfg, variable[4:].lower()) is False

    @pytest.mark.parametrize("variable,read,main_value", FALLBACK_BOOL_ENV)
    def test_startup_treats_an_empty_fallback_boolean_as_false_like_main(
        self, variable, read, main_value, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv(variable, "")

        assert read(load_config(str(tmp_path / "missing.yaml"))) is main_value

    @pytest.mark.parametrize(
        "variable",
        ["TDL_DRY_RUN", "TDL_TEST_MODE", "TDL_TRACK_DOWNLOADS", "TDL_DAEMON_ENABLED"],
    )
    @pytest.mark.asyncio
    async def test_validate_accepts_an_empty_boolean_like_main(
        self, variable, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv(variable, "")

        report = await validate(str(tmp_path / "missing.yaml"))

        assert not [e for e in report["errors"] if e["message"] == "Value must be a boolean"]

    @pytest.mark.parametrize("value", ["", "enabled", "ture"])
    def test_unrelated_variable_ending_in_enabled_is_not_a_boolean(
        self, value, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_CUSTOM_ENABLED", value)

        load_config(str(tmp_path / "missing.yaml"))

    @pytest.mark.parametrize("value", ["", "enabled", "ture"])
    @pytest.mark.asyncio
    async def test_validate_ignores_an_unrelated_variable_ending_in_enabled(
        self, value, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_CUSTOM_ENABLED", value)

        report = await validate(str(tmp_path / "missing.yaml"))

        assert "custom_enabled" not in [e["path"] for e in report["errors"]]

    @pytest.mark.parametrize("value", ["integer", "int", "boolean"])
    @pytest.mark.asyncio
    async def test_validate_calls_a_bad_boolean_a_boolean_whatever_the_value(
        self, value, monkeypatch, tmp_path
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_DRY_RUN", value)

        report = await validate(str(tmp_path / "missing.yaml"))

        assert [(e["path"], e["message"]) for e in report["errors"]] == [
            ("dry_run", "Value must be a boolean")
        ]

    @pytest.mark.asyncio
    async def test_validate_still_calls_a_bad_integer_an_integer(self, monkeypatch, tmp_path):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_API_ID", "boolean")

        report = await validate(str(tmp_path / "missing.yaml"))

        assert ("api_id", "Value must be an integer") in [
            (e["path"], e["message"]) for e in report["errors"]
        ]


class TestLegacyAllowArchivesEnvironmentValue:
    """Legacy TDL_ALLOW_ARCHIVES is a boolean like the other fallback booleans."""

    @pytest.mark.parametrize("value", ["", "ture", " true "])
    def test_startup_does_not_fail_on_an_empty_or_invalid_value(
        self, value, monkeypatch, tmp_path, caplog
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_ALLOW_ARCHIVES", value)

        with caplog.at_level(logging.WARNING):
            cfg = load_config(str(tmp_path / "missing.yaml"))

        assert cfg.allow_archives is False
        if value != "":
            assert "TDL_ALLOW_ARCHIVES" in caplog.text

    @pytest.mark.parametrize("value", ["ture", " true "])
    @pytest.mark.parametrize("json_output", [False, True])
    @pytest.mark.asyncio
    async def test_validate_rejects_an_invalid_value_by_field_path(
        self, value, json_output, monkeypatch, tmp_path, capsys
    ):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_ALLOW_ARCHIVES", value)

        code = await run_validate(str(tmp_path / "missing.yaml"), json_output=json_output)

        out = capsys.readouterr().out
        assert code == 1
        if json_output:
            report = json.loads(out)
            assert ("allow_archives", "Value must be a boolean") in [
                (e["path"], e["message"]) for e in report["errors"]
            ]
        else:
            assert "allow_archives" in out and "Value must be a boolean" in out

    @pytest.mark.asyncio
    async def test_validate_accepts_an_empty_value_like_main(self, monkeypatch, tmp_path):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_ALLOW_ARCHIVES", "")

        report = await validate(str(tmp_path / "missing.yaml"))

        assert not [e for e in report["errors"] if e["message"] == "Value must be a boolean"]

    @pytest.mark.parametrize("value,expected", [("true", True), ("false", False), ("yes", True)])
    def test_valid_values_still_work(self, value, expected, monkeypatch, tmp_path):
        set_base_env(monkeypatch)
        monkeypatch.setenv("TDL_ALLOW_ARCHIVES", value)

        assert load_config(str(tmp_path / "missing.yaml")).allow_archives is expected


class TestOutputAndExitCode:
    @pytest.mark.asyncio
    async def test_json_output_and_exit_code_on_failure(self, tmp_path, capsys):
        code = await run_validate(str(tmp_path / "nope.yaml"), json_output=True)

        out = capsys.readouterr().out
        assert code == 1
        assert json.loads(out)["ok"] is False

    @pytest.mark.asyncio
    async def test_json_output_and_exit_code_on_success(self, tmp_path, monkeypatch, capsys):
        make_session(tmp_path)
        (tmp_path / "downloads").mkdir()
        fake_telegram(monkeypatch)

        code = await run_validate(write_config(tmp_path), json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 0
        assert report["ok"] is True and report["errors"] == []
        assert [c["name"] for c in report["checks"]] == [
            "config", "storage", "telegram", "sources",
        ]

    @pytest.mark.asyncio
    async def test_text_output_lists_each_error(self, tmp_path, capsys):
        path = tmp_path / "config.yaml"
        path.write_text("api_hash: x\n")

        code = await run_validate(str(path), json_output=False)

        out = capsys.readouterr().out
        assert code == 1
        assert "api_id" in out and "FAILED" in out


class TestCommandLine:
    """The program without options behaves exactly as before."""

    def run_module(self, monkeypatch, argv):
        started = []

        def fake_run(coro):
            started.append(coro.__name__)
            coro.close()
            return 0

        monkeypatch.setattr(sys, "argv", ["src.main", *argv])
        monkeypatch.setattr("asyncio.run", fake_run)
        monkeypatch.delitem(sys.modules, "src.main", raising=False)
        return started

    def test_no_options_start_the_downloader_as_before(self, monkeypatch):
        started = self.run_module(monkeypatch, [])
        runpy.run_module("src.main", run_name="__main__")
        assert started == ["main"]

    def test_validate_runs_the_check_and_exits_with_its_code(self, monkeypatch):
        started = self.run_module(monkeypatch, ["--validate", "--json"])
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_module("src.main", run_name="__main__")
        assert started == ["run_validate"]
        assert exit_info.value.code == 0

    def test_parse_args_defaults(self):
        args = parse_args([])
        assert args.validate is False and args.json is False

    def test_json_needs_a_command(self, capsys):
        with pytest.raises(SystemExit) as exit_info:
            parse_args(["--json"])
        assert exit_info.value.code == 2

    def test_abbreviated_option_is_rejected(self):
        """The entrypoint only recognises the exact flag, so --val must not select it."""
        with pytest.raises(SystemExit) as exit_info:
            parse_args(["--val"])
        assert exit_info.value.code == 2

    def test_unknown_option_is_rejected(self):
        with pytest.raises(SystemExit) as exit_info:
            parse_args(["--validte"])
        assert exit_info.value.code == 2


class TestConfigErrorPaths:
    def test_config_error_keeps_the_message_and_adds_paths(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("api_id: 1\napi_hash: x\nverbosity: loud\n")

        with pytest.raises(ConfigError) as exc:
            load_config(str(path))

        assert exc.value.errors[0]["path"] == "verbosity"
        assert str(exc.value).startswith("Configuration validation failed")
