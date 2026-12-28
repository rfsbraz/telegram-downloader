"""Phone number and API hash must not reach logs or config errors (#155)."""
import logging
import traceback

import pytest

from src.config.loader import ConfigError, load_config
from src.main import setup_logging

API_HASH = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
PHONE = "+15550199999"
PHONE_DIGITS = "15550199999"
NUMERIC_HASH = "12345678901234567890123456789012"
SENTINEL = "SECRET_API_HASH_XYZ123"


@pytest.fixture(autouse=True)
def _no_config_env(clean_env):
    """Config env vars would override the YAML these tests rely on."""


def _write_config(tmp_path, phone_line: str, hash_line: str):
    path = tmp_path / "config.yaml"
    path.write_text(
        "api_id: 12345\n"
        f"{hash_line}\n"
        f"{phone_line}\n"
        "sources:\n"
        "  - url: https://t.me/example\n",
        encoding="utf-8",
    )
    return path


def _error_text(path) -> str:
    with pytest.raises(ConfigError) as exc_info:
        load_config(str(path))
    return str(exc_info.value)


class TestKurigramDebugOutput:
    def test_verbose_mode_does_not_emit_kurigram_sent_records(self, capsys):
        setup_logging("", "verbose")
        from pyrogram.raw.functions.auth import SendCode
        from pyrogram.raw.types import CodeSettings

        logger = logging.getLogger("pyrogram.session.session")
        # Stand in for any handler that ends up receiving Kurigram records.
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        pyrogram_logger = logging.getLogger("pyrogram")
        handler = Capture(level=logging.DEBUG)
        pyrogram_logger.addHandler(handler)
        try:
            logger.debug(
                "Sent: %s",
                SendCode(
                    phone_number=PHONE,
                    api_id=12345,
                    api_hash=API_HASH,
                    settings=CodeSettings(),
                ),
            )
        finally:
            pyrogram_logger.removeHandler(handler)

        output = capsys.readouterr()
        text = "\n".join(records) + output.out + output.err
        assert PHONE not in text
        assert PHONE_DIGITS not in text
        assert API_HASH not in text

    def test_verbose_mode_still_enables_debug_for_the_app(self, capsys):
        log = setup_logging("", "verbose")
        log.debug("app debug line")
        assert "app debug line" in capsys.readouterr().out


class TestConfigErrorsHideCredentials:
    @pytest.mark.parametrize(
        "phone_line",
        [
            f"phone_number: {PHONE}",
            f"phone_number: {PHONE_DIGITS}",
            f"phone_number: !!int {PHONE}",
        ],
    )
    def test_unquoted_phone_number_is_not_printed(self, tmp_path, phone_line):
        path = _write_config(tmp_path, phone_line, f'api_hash: "{API_HASH}"')
        message = _error_text(path)
        assert PHONE_DIGITS not in message
        assert "phone_number" in message

    @pytest.mark.parametrize(
        "hash_line",
        [
            f"api_hash: {NUMERIC_HASH}",
            f"api_hash: !!int {NUMERIC_HASH}",
            "api_hash: !!float 1.5e3",
            "api_hash: !!bool yes",
        ],
    )
    def test_numeric_api_hash_is_not_printed(self, tmp_path, hash_line):
        path = _write_config(tmp_path, f'phone_number: "{PHONE}"', hash_line)
        message = _error_text(path)
        assert NUMERIC_HASH not in message
        assert "1500" not in message
        assert "api_hash" in message

    @pytest.mark.parametrize(
        "line,secret",
        [
            (f"api_hash: !!int {API_HASH}", API_HASH),
            (f"api_hash: !!float {API_HASH}", API_HASH),
            (f"api_hash: !!bool {API_HASH}", API_HASH),
            (f"phone_number: !!int {PHONE_DIGITS}x", PHONE_DIGITS),
            (f"api_hash: !!timestamp {API_HASH}", API_HASH),
        ],
    )
    def test_bad_yaml_type_tag_value_is_not_printed(self, tmp_path, line, secret):
        key = line.split(":")[0]
        if key == "api_hash":
            path = _write_config(tmp_path, f'phone_number: "{PHONE}"', line)
        else:
            path = _write_config(tmp_path, line, f'api_hash: "{API_HASH}"')
        message = _error_text(path)
        assert secret not in message

    def test_missing_field_error_does_not_echo_the_other_credentials(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text(
            f'api_hash: "{API_HASH}"\nphone_number: "{PHONE}"\n',
            encoding="utf-8",
        )
        message = _error_text(path)
        assert API_HASH not in message
        assert PHONE_DIGITS not in message


def _raised_error(path) -> ConfigError:
    with pytest.raises(ConfigError) as exc_info:
        load_config(str(path))
    return exc_info.value


class TestYamlSyntaxErrorsHideCredentials:
    @pytest.mark.parametrize(
        "bad_line",
        [
            f"api_hash: *{SENTINEL}",
            f'api_hash: "{SENTINEL}',
            f"api_hash: &{SENTINEL} [",
            f"api_hash: !!{SENTINEL} x",
        ],
    )
    def test_syntax_error_reports_only_line_and_column(self, tmp_path, bad_line):
        path = _write_config(tmp_path, f'phone_number: "{PHONE}"', bad_line)
        message = _error_text(path)
        assert SENTINEL not in message
        assert message.startswith("Invalid YAML syntax at line ")
        assert ", column " in message


class TestConfigErrorsDoNotChainTheOriginalException:
    @pytest.mark.parametrize(
        "lines",
        [
            # pydantic validation error
            f"api_id: 12345\napi_hash: {NUMERIC_HASH}\n",
            # YAML syntax error
            f"api_id: 12345\napi_hash: *{SENTINEL}\n",
            # YAML constructor error from an explicit type tag
            f"api_id: 12345\napi_hash: !!int {SENTINEL}\n",
        ],
    )
    def test_original_exception_is_not_chained(self, tmp_path, lines):
        path = tmp_path / "config.yaml"
        path.write_text(lines, encoding="utf-8")
        error = _raised_error(path)
        assert error.__cause__ is None
        assert error.__suppress_context__ is True


class TestOtherConfigErrorsHideRejectedValues:
    @pytest.mark.parametrize(
        "setting",
        [
            "daemon:\n  log_level: {secret}",
            "schedule_active_hours: {secret}",
            "max_download_speed: {secret}",
            "min_free_space: {secret}",
        ],
    )
    def test_custom_validator_does_not_echo_the_value(self, tmp_path, setting):
        path = tmp_path / "config.yaml"
        path.write_text(
            f'api_id: 12345\napi_hash: "{API_HASH}"\n'
            + setting.format(secret=SENTINEL)
            + "\n",
            encoding="utf-8",
        )
        message = _error_text(path)
        assert SENTINEL not in message
        assert "Configuration validation failed" in message

    def test_invalid_integer_env_var_does_not_echo_the_value(self, tmp_path, monkeypatch):
        monkeypatch.setenv("TDL_API_ID", SENTINEL)
        path = _write_config(tmp_path, f'phone_number: "{PHONE}"', f'api_hash: "{API_HASH}"')
        message = _error_text(path)
        assert SENTINEL not in message
        assert "api_id" in message

    @pytest.mark.parametrize("variable", ["TDL_API_ID", "API_ID"])
    def test_invalid_integer_env_var_traceback_does_not_show_the_value(
        self, tmp_path, monkeypatch, variable
    ):
        monkeypatch.setenv(variable, SENTINEL)
        # The legacy API_ID is only read when the file has no api_id.
        path = tmp_path / "config.yaml"
        path.write_text(
            f'api_hash: "{API_HASH}"\nphone_number: "{PHONE}"\nsources:\n  - url: https://t.me/example\n',
            encoding="utf-8",
        )
        error = _raised_error(path)
        assert SENTINEL not in str(error)
        assert error.__cause__ is None
        assert error.__suppress_context__ is True
        formatted = "".join(traceback.format_exception(error))
        assert SENTINEL not in formatted
