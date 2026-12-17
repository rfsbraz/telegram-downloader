"""
python -m src.main --preview (issue #144).

Runs one dry-run check and reports each file the run would download or skip,
with the reason and destination. It downloads nothing, marks nothing, and
never starts the daemon, metrics server or notifications.
"""
import json
import logging
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src import main as main_module
from src.cli import parse_args
from src.config.loader import ConfigError
from src.config.schema import Config
from src.main import main, run_check, run_preview, setup_logging, startup_validation as REAL_STARTUP
from src.preview import build_report
from tests.unit.test_dry_run import YieldingSource, make_msg, make_run_args
from tests.unit.test_dry_run import DummyClient, _list_state_artifacts
from src.config.schema import GlobalFilters, SourceConfig
from src.config.source_parser import build_filters


class TestReportEntries:
    @pytest.mark.asyncio
    async def test_download_entry_has_name_size_and_destination(self, tmp_path, monkeypatch):
        args, *_ = make_run_args(tmp_path, [make_msg(10, "book.pdf", 2048, "u1")], monkeypatch)
        files: list[dict] = []

        await run_check(*args, report=files)

        assert files == [
            {
                "source": "Preview Channel",
                "file": "book.pdf",
                "size": 2048,
                "action": "download",
                "reason": None,
                "destination": str(tmp_path / "Preview_Channel" / "book.pdf"),
            }
        ]

    @pytest.mark.asyncio
    async def test_skips_carry_a_reason_and_no_destination(self, tmp_path, monkeypatch):
        msgs = [
            make_msg(1, "notes.txt", 100, "u1"),
            make_msg(2, "book.pdf", 100, "u2"),
        ]
        args, *_ = make_run_args(tmp_path, msgs, monkeypatch)
        files: list[dict] = []

        await run_check(*args, report=files)

        by_name = {f["file"]: f for f in files}
        assert by_name["notes.txt"]["action"] == "skip"
        assert by_name["notes.txt"]["reason"] == "extension"
        assert by_name["notes.txt"]["destination"] is None
        assert by_name["book.pdf"]["action"] == "download"

    @pytest.mark.asyncio
    async def test_already_tracked_and_duplicate_reasons(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock

        history = MagicMock()
        history.contains.side_effect = lambda unique: unique == "seen"
        existing = tmp_path / "Preview_Channel"
        existing.mkdir()
        (existing / "same.pdf").write_bytes(b"x" * 100)
        msgs = [
            make_msg(1, "old.pdf", 100, "seen"),
            make_msg(2, "same.pdf", 100, "u2"),
        ]
        args, *_ = make_run_args(tmp_path, msgs, monkeypatch, history=history)
        files: list[dict] = []

        await run_check(*args, report=files)

        reasons = {f["file"]: f["reason"] for f in files}
        assert reasons == {"old.pdf": "already tracked", "same.pdf": "duplicate"}

    @pytest.mark.asyncio
    async def test_without_a_report_the_run_is_unchanged(self, tmp_path, monkeypatch, caplog):
        args, *_ = make_run_args(tmp_path, [make_msg(10, "book.pdf")], monkeypatch)

        with caplog.at_level(logging.INFO):
            summary = await run_check(*args)

        assert "Would download: book.pdf" in caplog.text
        assert summary["files_downloaded"] == 1 and summary["dry_run"] is True


class TestPhotosDisabledEntries:
    @pytest.mark.asyncio
    async def test_report_has_the_photo_name_and_size_not_a_placeholder(self, tmp_path, monkeypatch, caplog):
        from src.media import photo_filename
        from tests.unit.media.test_include_photos import photo_msg

        msg = photo_msg(msg_id=30, file_unique_id="photo-a", file_size=80000)
        args, *_ = make_run_args(tmp_path, [msg], monkeypatch, include_photos=False)
        files: list[dict] = []

        with caplog.at_level(logging.INFO):
            await run_check(*args, report=files)

        assert files == [
            {
                "source": "Preview Channel",
                "file": photo_filename(msg),
                "size": 80000,
                "action": "skip",
                "reason": "photos disabled",
                "destination": None,
            }
        ]
        # The existing log line is unchanged
        assert "Would skip (photos disabled): message_30 (0 B) from Preview Channel" in caplog.text


class TestBuildReport:
    def test_summary_counts_and_bytes(self):
        files = [
            {"source": "A", "file": "a.pdf", "size": 10, "action": "download", "reason": None, "destination": "/d/a.pdf"},
            {"source": "A", "file": "b.pdf", "size": 5, "action": "download", "reason": None, "destination": "/d/b.pdf"},
            {"source": "B", "file": "c.txt", "size": 7, "action": "skip", "reason": "extension", "destination": None},
        ]

        report = build_report(files, {"sources_checked": 2, "sources_failed": 0})

        assert report["ok"] is True and report["dry_run"] is True
        assert report["summary"] == {
            "sources_checked": 2,
            "sources_failed": 0,
            "would_download": 2,
            "would_skip": 1,
            "bytes_to_download": 15,
        }
        assert report["files"] == files

    def test_a_failed_source_makes_the_report_not_ok(self):
        report = build_report([], {"sources_checked": 2, "sources_failed": 1})

        assert report["ok"] is False
        assert "1 of 2" in report["error"]


def preview_config(tmp_path: Path) -> Config:
    return Config(
        api_id=12345,
        api_hash="dummyhash",
        sources=[{"url": "https://t.me/example"}],
        session_dir=tmp_path / "sessions",
        download_dir=tmp_path / "downloads",
        log_file=tmp_path / "logs" / "tdl.log",
        daemon={"enabled": True},
        metrics={"enabled": True},
        notifications={"enabled": True, "discord_webhook_url": "https://example.com/hook"},
    )


class PreviewClient(DummyClient):
    """Records the order of client calls. Logged in unless told otherwise."""

    def __init__(self, logged_in=True):
        self.logged_in = logged_in
        self.calls = []

    async def connect(self):
        self.calls.append("connect")
        return self.logged_in

    async def disconnect(self):
        self.calls.append("disconnect")

    async def __aenter__(self):
        self.calls.append("start")
        return self


def patch_preview_io(monkeypatch, cfg, messages, client=None):
    seen = {}
    client = client or PreviewClient()
    source = YieldingSource("Preview Channel", messages)
    filt = build_filters(GlobalFilters(extensions=[".pdf"]))
    sources = [(source, filt, SourceConfig(url="https://t.me/example"))]

    async def startup(config, log, client):
        return sources

    def fake_notifications(config, log):
        seen["notifications_enabled"] = config.notifications.enabled
        return None

    def fake_metrics(enabled, port=None):
        seen["metrics_started"] = True
        return SimpleNamespace(port=port)

    download = AsyncMock()
    monkeypatch.setattr(main_module, "load_config", lambda _path: cfg)
    monkeypatch.setattr(main_module, "create_client", lambda _cfg: client)
    monkeypatch.setattr(main_module, "startup_validation", startup)
    monkeypatch.setattr(main_module, "build_notification_manager", fake_notifications)
    monkeypatch.setattr(main_module, "configure_metrics", fake_metrics)
    monkeypatch.setattr(main_module, "download_media_with_retry", download)
    return seen, download


def tree(root: Path) -> dict:
    return {
        str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
    }


class TestMainInPreviewMode:
    @pytest.mark.asyncio
    async def test_downloads_nothing_and_writes_nothing(self, tmp_path, monkeypatch):
        cfg = preview_config(tmp_path)
        seen, download = patch_preview_io(
            monkeypatch, cfg, [make_msg(10, "book.pdf", 2048, "u1"), make_msg(11, "x.txt")]
        )
        before = tree(tmp_path)
        preview = {"files": []}

        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml", preview=preview)

        assert tree(tmp_path) == before
        assert _list_state_artifacts(tmp_path) == []
        download.assert_not_awaited()
        assert {f["file"]: f["action"] for f in preview["files"]} == {
            "book.pdf": "download",
            "x.txt": "skip",
        }
        assert preview["summary"]["sources_checked"] == 1

    @pytest.mark.asyncio
    async def test_never_starts_the_daemon_metrics_or_notifications(self, tmp_path, monkeypatch):
        cfg = preview_config(tmp_path)
        seen, _ = patch_preview_io(monkeypatch, cfg, [make_msg(10)])

        class NoDaemon:
            def __init__(self, *a, **k):
                raise AssertionError("preview must not start the daemon")

        monkeypatch.setattr("src.daemon.DaemonService", NoDaemon)
        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml", preview={"files": []})

        assert "metrics_started" not in seen
        assert seen["notifications_enabled"] is False

    @pytest.mark.asyncio
    async def test_does_not_write_the_log_file(self, tmp_path, monkeypatch):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [make_msg(10)])

        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml", preview={"files": []})

        assert not (tmp_path / "logs").exists()

    @pytest.mark.asyncio
    async def test_without_preview_a_config_with_dry_run_off_is_untouched(self, tmp_path, monkeypatch):
        """Backward compatibility: main() keeps its old behaviour when preview is not given."""
        base = preview_config(tmp_path)
        cfg = base.model_copy(
            update={"daemon": base.daemon.model_copy(update={"enabled": False}), "log_file": None}
        )
        seen, _ = patch_preview_io(monkeypatch, cfg, [])
        calls = []

        async def fake_run_check(*args, **kwargs):
            calls.append((args[0].dry_run, kwargs))
            return {"sources_checked": 0}

        monkeypatch.setattr(main_module, "run_check", fake_run_check)
        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml")

        assert calls == [(False, {})]
        assert seen["metrics_started"] is True
        assert seen["notifications_enabled"] is True


class TestRunPreview:
    @pytest.mark.asyncio
    async def test_json_goes_to_stdout_and_logs_to_stderr(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf", 2048, "u1")])

        code = await run_preview(json_output=True)

        captured = capsys.readouterr()
        report = json.loads(captured.out)
        assert code == 0
        assert report["ok"] is True
        assert report["summary"]["would_download"] == 1
        assert report["summary"]["bytes_to_download"] == 2048
        assert "Would download" in captured.err

    @pytest.mark.asyncio
    async def test_report_file_is_written(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf")])
        out = tmp_path / "out" / "preview.json"
        out.parent.mkdir()

        code = await run_preview(report_path=str(out))

        assert code == 0
        assert json.loads(out.read_text())["files"][0]["file"] == "book.pdf"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [ConfigError("bad config"), RuntimeError("login failed"), ValueError("needs a session"), SystemExit(1)],
    )
    async def test_failure_is_json_with_exit_code_1(self, error, monkeypatch, capsys):
        async def broken(*args, **kwargs):
            raise error

        monkeypatch.setattr(main_module, "main", broken)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False and report["error"]


class TestPreviewNeverStartsALogin:
    """A session that is not logged in must stop the preview before the client starts.

    Starting the client would ask Telegram to send a login code to the configured
    phone, or stop at a phone prompt that also breaks --json.
    """

    @pytest.mark.asyncio
    async def test_not_logged_in_stops_before_the_client_starts(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path).model_copy(update={"phone_number": "+15550100"})
        client = PreviewClient(logged_in=False)
        patch_preview_io(monkeypatch, cfg, [make_msg(10)], client=client)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False
        assert "not logged in" in report["error"]
        assert "start" not in client.calls
        assert client.calls == ["connect", "disconnect"]

    @pytest.mark.asyncio
    async def test_not_logged_in_never_reaches_the_source_check(self, tmp_path, monkeypatch):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [], client=PreviewClient(logged_in=False))

        async def startup(config, log, client):
            raise AssertionError("sources must not be checked without a login")

        monkeypatch.setattr(main_module, "startup_validation", startup)

        with pytest.raises(ConfigError, match="not logged in"):
            await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml", preview={"files": []})

    @pytest.mark.asyncio
    async def test_logged_in_checks_then_disconnects_and_starts_as_before(self, tmp_path, monkeypatch):
        cfg = preview_config(tmp_path)
        client = PreviewClient()
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf")], client=client)
        preview = {"files": []}

        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml", preview=preview)

        assert client.calls == ["connect", "disconnect", "start"]
        assert [f["file"] for f in preview["files"]] == ["book.pdf"]

    @pytest.mark.asyncio
    async def test_a_normal_run_does_not_get_the_extra_connect(self, tmp_path, monkeypatch):
        base = preview_config(tmp_path)
        cfg = base.model_copy(
            update={"daemon": base.daemon.model_copy(update={"enabled": False}), "log_file": None}
        )
        client = PreviewClient(logged_in=False)
        patch_preview_io(monkeypatch, cfg, [], client=client)

        async def fake_run_check(*args, **kwargs):
            return {"sources_checked": 0}

        monkeypatch.setattr(main_module, "run_check", fake_run_check)
        await main(str(tmp_path / "config.yaml"), tmp_path / "state.yaml")

        assert client.calls == ["start"]


class TestPreviewFailureModes:
    @pytest.mark.asyncio
    async def test_a_revoked_session_does_not_touch_the_health_file(self, tmp_path, monkeypatch, capsys):
        from pyrogram.errors import AuthKeyUnregistered

        cfg = preview_config(tmp_path)
        cfg = cfg.model_copy(update={"daemon": cfg.daemon.model_copy(
            update={"health_file": tmp_path / "health" / "status.txt"}
        )})
        patch_preview_io(monkeypatch, cfg, [])

        async def revoked(config, log, client):
            raise AuthKeyUnregistered()

        monkeypatch.setattr(main_module, "startup_validation", revoked)
        before = tree(tmp_path)

        code = await run_preview(json_output=True)

        assert code == 1
        assert json.loads(capsys.readouterr().out)["ok"] is False
        assert tree(tmp_path) == before
        assert not (tmp_path / "health").exists()

    @pytest.mark.asyncio
    async def test_a_partly_failed_preview_exits_1_but_keeps_the_files(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf")])
        broken = YieldingSource("Broken Channel", [])

        async def failing_iterate(last_seen_id):
            raise RuntimeError("channel went away")
            yield

        broken.iterate_new_media = failing_iterate
        original = main_module.startup_validation

        async def two_sources(config, log, client):
            good = await original(config, log, client)
            return good + [(broken, good[0][1], good[0][2])]

        monkeypatch.setattr(main_module, "startup_validation", two_sources)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False
        assert report["summary"]["sources_failed"] == 1
        assert [f["file"] for f in report["files"]] == ["book.pdf"]

    @pytest.mark.asyncio
    async def test_a_source_dropped_at_startup_makes_the_preview_not_ok(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        cfg.sources.append(SourceConfig(url="https://t.me/inaccessible"))
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf")])

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (2, 1)
        assert [f["file"] for f in report["files"]] == ["book.pdf"]

    @pytest.mark.asyncio
    async def test_every_source_inaccessible_at_startup_keeps_the_counts(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        cfg.sources.append(SourceConfig(url="https://t.me/inaccessible"))
        client = PreviewClient()
        patch_preview_io(monkeypatch, cfg, [], client=client)

        # Real startup_validation, with every source dropped as inaccessible
        monkeypatch.setattr(main_module, "startup_validation", REAL_STARTUP)

        async def no_sources(config, client):
            return []

        async def get_me():
            from types import SimpleNamespace
            return SimpleNamespace(first_name="Test", last_name=None)

        async def get_dialogs():
            return
            yield

        client.get_me = get_me
        client.get_dialogs = get_dialogs
        monkeypatch.setattr(main_module, "parse_sources", no_sources)
        monkeypatch.setattr(main_module, "validate_source_access", no_sources)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (2, 2)

    @pytest.mark.asyncio
    async def test_a_config_error_at_startup_is_not_counted_as_rejected_sources(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [])

        async def bad_config(config, log, client):
            raise ConfigError("Failed to parse source 1: bad value")

        monkeypatch.setattr(main_module, "startup_validation", bad_config)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (0, 0)

    @pytest.mark.asyncio
    async def test_files_found_before_every_source_failed_are_kept(self, tmp_path, monkeypatch, capsys):
        cfg = preview_config(tmp_path)
        patch_preview_io(monkeypatch, cfg, [make_msg(10, "book.pdf"), make_msg(11, "next.pdf")])

        async def fail_after_first(*args, **kwargs):
            yield make_msg(10, "book.pdf")
            raise RuntimeError("channel went away")

        monkeypatch.setattr(YieldingSource, "iterate_new_media", fail_after_first)

        code = await run_preview(json_output=True)

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False and report["error"]
        assert [f["file"] for f in report["files"]] == ["book.pdf"]
        assert report["summary"]["sources_checked"] == 1
        assert report["summary"]["sources_failed"] == 1

    @pytest.mark.asyncio
    async def test_a_normal_run_still_raises_when_every_source_fails(self, tmp_path, monkeypatch):
        args, *_ = make_run_args(tmp_path, [make_msg(10, "book.pdf")], monkeypatch)

        async def broken(*a, **k):
            raise RuntimeError("channel went away")
            yield  # pragma: no cover

        monkeypatch.setattr(YieldingSource, "iterate_new_media", broken)

        with pytest.raises(RuntimeError, match="1 of 1"):
            await run_check(*args)

    @pytest.mark.asyncio
    async def test_an_unwritable_report_path_still_gives_json_and_exit_1(self, tmp_path, monkeypatch, capsys):
        patch_preview_io(monkeypatch, preview_config(tmp_path), [make_msg(10, "book.pdf")])

        code = await run_preview(json_output=True, report_path=str(tmp_path / "missing" / "out.json"))

        report = json.loads(capsys.readouterr().out)
        assert code == 1
        assert report["ok"] is False
        assert "missing" in report["error"]
        assert [f["file"] for f in report["files"]] == ["book.pdf"]


class TestSetupLoggingStream:
    def test_defaults_to_stdout(self, capsys):
        log = setup_logging("", "normal")
        log.info("hello")
        assert "hello" in capsys.readouterr().out

    def test_can_log_to_stderr(self, capsys):
        log = setup_logging("", "normal", stream=sys.stderr)
        log.info("hello")
        captured = capsys.readouterr()
        assert "hello" in captured.err and captured.out == ""


class TestCommandLine:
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

    def test_preview_options(self):
        args = parse_args(["--preview", "--json", "--report", "out.json"])
        assert args.preview and args.json and args.report == "out.json"

    def test_json_works_with_either_command(self):
        assert parse_args(["--validate", "--json"]).json
        assert parse_args(["--preview", "--json"]).json

    @pytest.mark.parametrize(
        "argv",
        [["--validate", "--preview"], ["--report", "x.json"], ["--report", ""], ["--preview", "--report", ""], ["--json"]],
    )
    def test_invalid_combinations_are_rejected(self, argv):
        with pytest.raises(SystemExit) as exit_info:
            parse_args(argv)
        assert exit_info.value.code == 2

    def test_preview_runs_the_preview_and_exits_with_its_code(self, monkeypatch):
        started = self.run_module(monkeypatch, ["--preview"])
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_module("src.main", run_name="__main__")
        assert started == ["run_preview"]
        assert exit_info.value.code == 0

    def test_no_options_still_start_the_downloader(self, monkeypatch):
        started = self.run_module(monkeypatch, [])
        runpy.run_module("src.main", run_name="__main__")
        assert started == ["main"]
