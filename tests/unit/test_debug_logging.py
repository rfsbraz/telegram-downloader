"""Debug logging must not print the API hash or the phone number."""
import pytest

from src.config.schema import Config
from src.main import main
from tests.unit.test_dry_run import _patch_main_io

API_HASH = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
PHONE = "+15550142"


def _config(tmp_path) -> Config:
    return Config(
        api_id=12345,
        api_hash=API_HASH,
        phone_number=PHONE,
        sources=[{"url": "https://t.me/example"}],
        dry_run=True,
        verbosity="verbose",
        session_dir=tmp_path / "sessions",
        download_dir=tmp_path / "downloads",
        log_file=None,
    )


class TestDebugLoggingMasksCredentials:
    @pytest.mark.asyncio
    async def test_debug_logs_do_not_contain_the_phone_number_or_the_api_hash(
        self, tmp_path, monkeypatch, capsys
    ):
        _patch_main_io(monkeypatch, _config(tmp_path))

        await main(config_path=str(tmp_path / "config.yaml"), state_yaml_path=tmp_path / "state.yaml")

        output = capsys.readouterr()
        logs = output.out + output.err
        assert "AUTHENTICATION DEBUG INFO" in logs  # DEBUG level really was on
        assert PHONE not in logs
        assert PHONE[-4:] not in logs
        assert API_HASH not in logs
        assert API_HASH[:8] not in logs
        assert API_HASH[-4:] not in logs

    @pytest.mark.asyncio
    async def test_debug_logs_still_say_whether_they_are_set(self, tmp_path, monkeypatch, capsys):
        _patch_main_io(monkeypatch, _config(tmp_path))

        await main(config_path=str(tmp_path / "config.yaml"), state_yaml_path=tmp_path / "state.yaml")

        output = capsys.readouterr()
        logs = output.out + output.err
        assert "API Hash: set" in logs
        assert "Phone Number: set" in logs
        assert "API ID: 12345" in logs
