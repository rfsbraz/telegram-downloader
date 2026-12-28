"""
Forum topic_id checks in --validate and --preview (issue #153).

A source with a topic_id used to pass when only its parent chat was
reachable. Both commands now look the topic up with get_forum_topics_by_id
and report a missing or deleted topic against sources[N].
"""
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest
from pyrogram import Client
from pyrogram.enums import ChatType

from src.main import run_preview
from src.validate import validate
from tests.unit.client.test_session_compat import FIXTURE, SESSION_NAME

FORUM = -100111


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("TDL_") or key in ("API_ID", "API_HASH", "DOWNLOAD_DIR"):
            monkeypatch.delenv(key)


def write_config(tmp_path, sources):
    lines = [
        "api_id: 12345",
        "api_hash: dummyhash",
        f"download_dir: {tmp_path / 'downloads'}",
        f"session_dir: {tmp_path / 'sessions'}",
        "min_free_space: '0'",
        "sources:",
    ]
    for source in sources:
        first = True
        for key, value in source.items():
            lines.append(f"  {'-' if first else ' '} {key}: {json.dumps(value)}")
            first = False
    path = tmp_path / "config.yaml"
    path.write_text("\n".join(lines) + "\n")
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(exist_ok=True)
    con = sqlite3.connect(session_dir / f"{SESSION_NAME}.session")
    con.executescript(FIXTURE.read_text())
    con.close()
    return str(path)


def fake_telegram(monkeypatch, *, chat_type=ChatType.FORUM, is_forum=None, topics=None, calls=None):
    """Network stand-in. topics maps topic id to "ok", "deleted" or an exception."""
    calls = calls if calls is not None else []
    topics = topics or {}

    async def connect(self):
        calls.append("connect")
        return True

    async def disconnect(self):
        calls.append("disconnect")

    async def start(self):
        calls.append("start")
        self.is_connected = True
        return self

    async def stop(self):
        calls.append("stop")
        self.is_connected = False
        return self

    async def get_me(self):
        calls.append("get_me")
        return SimpleNamespace(first_name="Test", last_name=None)

    async def get_dialogs(self):
        calls.append("get_dialogs")
        for _ in ():
            yield _

    async def get_chat(self, chat_id):
        calls.append(f"get_chat:{chat_id}")
        forum = chat_type == ChatType.FORUM if is_forum is None else is_forum
        return SimpleNamespace(id=FORUM, type=chat_type, title="Forum", is_forum=forum)

    async def get_forum_topics_by_id(self, chat_id, topic_ids):
        calls.append(f"get_forum_topics_by_id:{chat_id}:{topic_ids}")
        state = topics.get(topic_ids, "ok")
        if isinstance(state, Exception):
            raise state
        return SimpleNamespace(id=topic_ids, name="Topic", is_deleted=state == "deleted")

    async def get_forum_topics(self, chat_id):
        for _ in ():
            yield _

    async def get_chat_history(self, chat_id, *args, **kwargs):
        calls.append(f"get_chat_history:{chat_id}")
        for _ in ():
            yield _

    monkeypatch.setattr(Client, "connect", connect)
    monkeypatch.setattr(Client, "disconnect", disconnect)
    monkeypatch.setattr(Client, "start", start)
    monkeypatch.setattr(Client, "stop", stop)
    monkeypatch.setattr(Client, "get_me", get_me)
    monkeypatch.setattr(Client, "get_dialogs", get_dialogs)
    monkeypatch.setattr(Client, "get_chat", get_chat)
    monkeypatch.setattr(Client, "get_forum_topics_by_id", get_forum_topics_by_id)
    monkeypatch.setattr(Client, "get_forum_topics", get_forum_topics)
    monkeypatch.setattr(Client, "get_chat_history", get_chat_history)
    return calls


def topic_calls(calls):
    return [c for c in calls if c.startswith("get_forum_topics_by_id")]


class TestValidateTopic:
    @pytest.mark.asyncio
    async def test_an_existing_topic_passes(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch)
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        report = await validate(path)

        assert report["ok"] is True, report
        assert topic_calls(calls) == [f"get_forum_topics_by_id:{FORUM}:5"]

    @pytest.mark.asyncio
    async def test_a_topic_from_a_private_link_is_checked(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch)
        path = write_config(tmp_path, [{"url": "https://t.me/c/111/5"}])

        report = await validate(path)

        assert report["ok"] is True, report
        assert topic_calls(calls) == [f"get_forum_topics_by_id:{FORUM}:5"]

    @pytest.mark.asyncio
    async def test_a_deleted_topic_is_reported_against_its_source(self, tmp_path, monkeypatch):
        fake_telegram(monkeypatch, topics={9: "deleted"})
        path = write_config(
            tmp_path,
            [{"url": "https://t.me/example"}, {"chat_id": FORUM, "topic_id": 9}],
        )

        report = await validate(path)

        assert report["ok"] is False
        assert [(e["check"], e["path"]) for e in report["errors"]] == [("sources", "sources[1]")]
        assert "9" in report["errors"][0]["message"]
        assert {c["name"]: c["status"] for c in report["checks"]}["sources"] == "error"

    @pytest.mark.asyncio
    async def test_a_topic_lookup_error_is_reported_against_its_source(self, tmp_path, monkeypatch):
        fake_telegram(monkeypatch, topics={9: ValueError("TOPIC_ID_INVALID")})
        path = write_config(tmp_path, [{"url": "https://t.me/c/111/9"}])

        report = await validate(path)

        assert report["ok"] is False
        assert [e["path"] for e in report["errors"]] == ["sources[0]"]
        assert "TOPIC_ID_INVALID" in report["errors"][0]["message"]

    @pytest.mark.asyncio
    async def test_a_topic_on_a_chat_that_is_not_a_forum_is_reported(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch, chat_type=ChatType.CHANNEL)
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        report = await validate(path)

        assert report["ok"] is False
        assert [e["path"] for e in report["errors"]] == ["sources[0]"]
        assert topic_calls(calls) == []


    @pytest.mark.asyncio
    async def test_a_topic_on_a_supergroup_that_is_not_a_forum_is_reported(self, tmp_path, monkeypatch):
        calls = fake_telegram(
            monkeypatch,
            chat_type=ChatType.SUPERGROUP,
            is_forum=False,
            topics={5: ValueError("CHANNEL_FORUM_MISSING")},
        )
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        report = await validate(path)

        assert report["ok"] is False
        assert [e["path"] for e in report["errors"]] == ["sources[0]"]
        assert "not a forum" in report["errors"][0]["message"]
        assert topic_calls(calls) == []

    @pytest.mark.asyncio
    async def test_a_forum_supergroup_still_checks_its_topic(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch, chat_type=ChatType.SUPERGROUP, is_forum=True)
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        report = await validate(path)

        assert report["ok"] is True, report
        assert topic_calls(calls) == [f"get_forum_topics_by_id:{FORUM}:5"]

    @pytest.mark.asyncio
    async def test_sources_without_a_topic_skip_the_lookup(self, tmp_path, monkeypatch):
        calls = fake_telegram(monkeypatch)
        path = write_config(tmp_path, [{"url": "https://t.me/example"}, {"chat_id": FORUM}])

        report = await validate(path)

        assert report["ok"] is True, report
        assert topic_calls(calls) == []


async def preview(path, capsys):
    code = await run_preview(path, json_output=True)
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.err


class TestPreviewTopic:
    @pytest.mark.asyncio
    async def test_an_existing_topic_passes(self, tmp_path, monkeypatch, capsys):
        calls = fake_telegram(monkeypatch)
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        code, report, _err = await preview(path, capsys)

        assert code == 0 and report["ok"] is True, report
        assert topic_calls(calls) == [f"get_forum_topics_by_id:{FORUM}:5"]

    @pytest.mark.asyncio
    async def test_a_deleted_topic_fails_its_source_and_names_it(self, tmp_path, monkeypatch, capsys):
        fake_telegram(monkeypatch, topics={9: "deleted"})
        path = write_config(
            tmp_path,
            [{"url": "https://t.me/example"}, {"chat_id": FORUM, "topic_id": 9}],
        )

        code, report, _err = await preview(path, capsys)

        assert code == 1 and report["ok"] is False
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (2, 1)
        assert "sources[1]" in _err

    @pytest.mark.asyncio
    async def test_a_topic_lookup_error_fails_its_source(self, tmp_path, monkeypatch, capsys):
        fake_telegram(monkeypatch, topics={9: ValueError("TOPIC_ID_INVALID")})
        path = write_config(tmp_path, [{"url": "https://t.me/c/111/9"}])

        code, report, _err = await preview(path, capsys)

        assert code == 1 and report["ok"] is False

    @pytest.mark.asyncio
    async def test_every_topic_bad_keeps_the_counts(self, tmp_path, monkeypatch, capsys):
        fake_telegram(monkeypatch, topics={9: "deleted"})
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 9}])

        code, report, _err = await preview(path, capsys)

        assert code == 1 and report["ok"] is False
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (1, 1)

    @pytest.mark.asyncio
    async def test_a_topic_on_a_chat_that_is_not_a_forum_fails_its_source(self, tmp_path, monkeypatch, capsys):
        calls = fake_telegram(monkeypatch, chat_type=ChatType.CHANNEL)
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        code, report, _err = await preview(path, capsys)

        assert code == 1 and report["ok"] is False
        assert topic_calls(calls) == []


    @pytest.mark.asyncio
    async def test_a_topic_on_a_supergroup_that_is_not_a_forum_fails_its_source(self, tmp_path, monkeypatch, capsys):
        calls = fake_telegram(
            monkeypatch,
            chat_type=ChatType.SUPERGROUP,
            is_forum=False,
            topics={5: ValueError("CHANNEL_FORUM_MISSING")},
        )
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 5}])

        code, report, err = await preview(path, capsys)

        assert code == 1 and report["ok"] is False
        assert "not a forum" in err
        assert topic_calls(calls) == []

    @pytest.mark.asyncio
    async def test_the_log_summary_counts_sources_dropped_for_a_bad_topic(self, tmp_path, monkeypatch, capsys):
        fake_telegram(monkeypatch, topics={9: "deleted"})
        path = write_config(tmp_path, [{"chat_id": FORUM, "topic_id": 9}])

        code, report, err = await preview(path, capsys)

        assert code == 1
        assert (report["summary"]["sources_checked"], report["summary"]["sources_failed"]) == (1, 1)
        assert "Sources checked:    1" in err
        assert "Sources failed:     1" in err

    @pytest.mark.asyncio
    async def test_sources_without_a_topic_skip_the_lookup(self, tmp_path, monkeypatch, capsys):
        calls = fake_telegram(monkeypatch)
        path = write_config(tmp_path, [{"url": "https://t.me/example"}])

        code, report, _err = await preview(path, capsys)

        assert code == 0 and report["ok"] is True, report
        assert topic_calls(calls) == []
