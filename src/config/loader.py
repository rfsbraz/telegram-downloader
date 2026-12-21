"""
Configuration loader with environment variable and YAML support.

Supports two configuration methods, which can be combined:
1. YAML configuration file
2. Environment variables with TDL_ prefix (preferred for Docker)

Each environment variable overrides the matching setting from the file;
settings it does not touch keep the file's value. Sources are one setting:
if any TDL_SOURCES_* variable is set, the env sources replace the file's.

Environment variable format:
- TDL_API_ID=12345
- TDL_API_HASH=abc123
- TDL_TEST_MODE=true (connects to Telegram test servers)
- TDL_SOURCES_0_URL=https://t.me/channel
- TDL_SOURCES_0_FILTERS_EXTENSIONS=.pdf,.epub,.mobi
- TDL_DAEMON_ENABLED=true
- TDL_METRICS_ENABLED=true
- TDL_METRICS_PORT=9184
"""
import logging
import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .schema import Config


class ConfigError(Exception):
    """User-friendly configuration error.

    errors lists the failing settings as {"path": "sources[0].url", "message": ...}
    when the cause is known. It is empty otherwise.
    """

    def __init__(self, message: str = "", errors: list[dict] | None = None, kind: str | None = None):
        super().__init__(message)
        self.errors = errors or []
        self.kind = kind


def _field_path(loc: tuple) -> str:
    """('sources', 0, 'url') -> 'sources[0].url'."""
    path = ""
    for part in loc:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else str(part)
    return path


def _env_field_path(key_path: str) -> str:
    """Config field path for a TDL_ variable name given without the prefix, lowercased."""
    if key_path in NESTED_MAPPINGS:
        return ".".join(NESTED_MAPPINGS[key_path])
    match = re.match(r"sources_(\d+)_(.+)$", key_path)
    if match:
        index, rest = match.groups()
        if rest.startswith("filters_"):
            rest = "filters." + rest[len("filters_"):]
        return f"sources[{index}].{rest}"
    return key_path


def _field_errors(exc: Exception) -> list[dict]:
    if not isinstance(exc, ValidationError):
        return []
    return [{"path": _field_path(e["loc"]), "message": e["msg"]} for e in exc.errors()]


# Fields that should be parsed as comma-separated lists
LIST_FIELDS = {
    "extensions",
    "archive_exts",
    "include_patterns",
    "exclude_patterns",
    "topics",
    "ebook_exts",
}

# Fields that should be parsed as booleans
# Spellings accepted for boolean environment variables, compared case-insensitively
BOOL_TRUE = ("true", "1", "yes", "on")
BOOL_FALSE = ("false", "0", "no", "off")

# Boolean environment variables, by exact key or by suffix after sources_N_.
# Matching a bare suffix such as "enabled" would also catch unrelated
# variables like TDL_CUSTOM_ENABLED.
BOOL_KEYS = {
    "dry_run",
    "test_mode",
    "track_downloads",
    "daemon_enabled",
    "notifications_enabled",
    "metrics_enabled",
    "global_filters_allow_archives",
    "global_filters_include_photos",
    "allow_archives",
}
BOOL_SOURCE_SUFFIXES = ("_filters_allow_archives", "_filters_include_photos")


def is_bool_key(key: str) -> bool:
    if key in BOOL_KEYS:
        return True
    match = re.match(r"sources_\d+(_filters_.+)$", key)
    return bool(match) and match.group(1) in BOOL_SOURCE_SUFFIXES


BOOL_FIELDS = {
    "enabled",
    "allow_archives",
    "test_mode",
    "track_downloads",
    "include_photos",
    "dry_run",
}

# Full field names that should be parsed as integers
INT_FIELDS = {
    "api_id",
    "chat_id",
    "topic_id",
    "check_interval",
    "throttle_seconds",
    "max_concurrent_downloads",
    "max_downloads_per_run",
    "max_retries",
    "base_delay",
    "max_delay",
}

# Field name endings that indicate integers (for nested fields)
INT_SUFFIXES = {"_id", "_interval", "_seconds", "_downloads", "_retries", "_delay", "_timeout", "_port"}

# Top-level fields that should NOT be nested (underscore is part of name)
FLAT_FIELDS = {
    "api_id",
    "api_hash",
    "phone_number",
    "test_mode",
    "download_dir",
    "session_dir",
    "log_file",
    "state_file",
    "verbosity",
    "schedule_active_hours",
    "max_download_speed",
    "min_free_space",
    "max_concurrent_downloads",
    "max_downloads_per_run",
    "max_retries",
    "base_delay",
    "max_delay",
    "chat_id",
    "chat_username",
    "chat_title_hint",
    "topics",
    "ebook_exts",
    "allow_archives",
    "archive_exts",
    "track_downloads",
    "dry_run",
    "post_download_hook",
    "post_download_hook_timeout",
}

# Two-level nested fields (parent_child format)
NESTED_MAPPINGS = {
    "daemon_enabled": ("daemon", "enabled"),
    "daemon_check_interval": ("daemon", "check_interval"),
    "daemon_check_timeout": ("daemon", "check_timeout"),
    "daemon_health_file": ("daemon", "health_file"),
    "daemon_log_level": ("daemon", "log_level"),
    "notifications_enabled": ("notifications", "enabled"),
    "notifications_detail_level": ("notifications", "detail_level"),
    "notifications_throttle_seconds": ("notifications", "throttle_seconds"),
    "notifications_discord_webhook_url": ("notifications", "discord_webhook_url"),
    "notifications_discord_username": ("notifications", "discord_username"),
    "notifications_generic_webhook_url": ("notifications", "generic_webhook_url"),
    "metrics_enabled": ("metrics", "enabled"),
    "metrics_port": ("metrics", "port"),
    "global_filters_extensions": ("global_filters", "extensions"),
    "global_filters_allow_archives": ("global_filters", "allow_archives"),
    "global_filters_archive_exts": ("global_filters", "archive_exts"),
    "global_filters_min_size": ("global_filters", "min_size"),
    "global_filters_max_size": ("global_filters", "max_size"),
    "global_filters_include_patterns": ("global_filters", "include_patterns"),
    "global_filters_exclude_patterns": ("global_filters", "exclude_patterns"),
    "global_filters_only_after": ("global_filters", "only_after"),
    "global_filters_only_before": ("global_filters", "only_before"),
    "global_filters_include_photos": ("global_filters", "include_photos"),
}


def _parse_value(key: str, value: str) -> Any:
    """Parse string value to appropriate type based on field name."""
    # Check if it's a list field. Match the whole field name at the end of
    # the key, since list fields like include_patterns contain underscores.
    if any(key == f or key.endswith("_" + f) for f in LIST_FIELDS):
        return [v.strip() for v in value.split(",") if v.strip()]

    # Check if it's a boolean field. Match the whole field name at the end of
    # the key, since fields like include_photos and allow_archives contain
    # underscores. The last token alone ("photos", "archives") is not enough.
    if is_bool_key(key):
        lowered = value.lower()
        if lowered in BOOL_TRUE:
            return True
        # An empty value was read as false before, so keep that
        if lowered in BOOL_FALSE or lowered == "":
            return False
        raise ConfigError(f"Invalid boolean value for {key}: {value}", kind="boolean")

    # Check if it's an integer field (full match or suffix match)
    if key in INT_FIELDS or any(key.endswith(suffix) for suffix in INT_SUFFIXES):
        try:
            return int(value)
        except ValueError:
            raise ConfigError(f"Invalid integer value for {key}: {value}", kind="integer")

    return value


def _set_nested(data: dict, keys: list[str], value: Any) -> None:
    """Set a value in a nested dictionary structure, handling arrays."""
    for i, key in enumerate(keys[:-1]):
        # Check if next key is numeric (array index)
        if keys[i + 1].isdigit():
            if key not in data:
                data[key] = []
            data = data[key]
            # Ensure list is long enough
            idx = int(keys[i + 1])
            while len(data) <= idx:
                data.append({})
            # Skip to array element
            continue

        # Current key is numeric (we're indexing into array)
        if key.isdigit():
            data = data[int(key)]
            continue

        # Regular nested dict
        if key not in data:
            data[key] = {}
        data = data[key]

    # Set the final value
    final_key = keys[-1]
    if final_key.isdigit():
        # Setting array element directly (shouldn't happen often)
        data[int(final_key)] = value
    else:
        data[final_key] = value


def boolean_env_errors() -> list[dict]:
    """Field-path errors for TDL_ boolean variables that are not a clear true or false.

    Startup only warns about most of them, but --validate reports every one.
    """
    errors = []
    for key, value in os.environ.items():
        if not key.startswith("TDL_"):
            continue
        try:
            _parse_value(key[len("TDL_"):].lower(), value)
        except ConfigError as e:
            if e.kind == "boolean":
                errors.append({
                    "path": _env_field_path(key[len("TDL_"):].lower()),
                    "message": "Value must be a boolean",
                })
    return errors


STRICT_BOOL_KEYS = {"dry_run", "test_mode"}


def _load_from_env() -> dict | None:
    """
    Load configuration from TDL_ prefixed environment variables.

    Returns:
        Configuration dict or None if no TDL_ vars found
    """
    prefix = "TDL_"
    env_vars = {k: v for k, v in os.environ.items() if k.startswith(prefix)}

    if not env_vars:
        return None

    data = {}

    for key, value in env_vars.items():
        # Remove prefix and convert to lowercase
        key_path = key[len(prefix):].lower()

        # Parse the value based on field type
        try:
            parsed_value = _parse_value(key_path, value)
        except ConfigError as e:
            # Startup keeps going on a misspelt boolean, except for the two that
            # decide whether anything is downloaded or which servers are used.
            if e.kind == "boolean" and key_path not in STRICT_BOOL_KEYS:
                logging.getLogger(__name__).warning(
                    f"Ignoring invalid boolean value for {key}: {value}. "
                    "Using the default instead."
                )
                continue
            raise ConfigError(
                str(e),
                [{
                    "path": _env_field_path(key_path),
                    "message": "Value must be an integer" if e.kind == "integer" else "Value must be a boolean",
                }],
            ) from None

        # Check if it's a flat top-level field
        if key_path in FLAT_FIELDS:
            data[key_path] = parsed_value
            continue

        # Check if it's a known nested mapping
        if key_path in NESTED_MAPPINGS:
            parent, child = NESTED_MAPPINGS[key_path]
            if parent not in data:
                data[parent] = {}
            data[parent][child] = parsed_value
            continue

        # Handle sources array: sources_0_url, sources_0_filters_extensions, etc.
        if key_path.startswith("sources_"):
            parts = key_path.split("_")
            # sources_0_url -> ['sources', '0', 'url']
            # sources_0_filters_extensions -> ['sources', '0', 'filters', 'extensions']
            if len(parts) >= 3 and parts[1].isdigit():
                if "sources" not in data:
                    data["sources"] = []

                idx = int(parts[1])
                while len(data["sources"]) <= idx:
                    data["sources"].append({})

                # Remaining parts after sources_N_
                remaining = "_".join(parts[2:])

                # Handle nested filters
                if remaining.startswith("filters_"):
                    filter_field = remaining[8:]  # Remove "filters_"
                    if "filters" not in data["sources"][idx]:
                        data["sources"][idx]["filters"] = {}
                    data["sources"][idx]["filters"][filter_field] = parsed_value
                else:
                    data["sources"][idx][remaining] = parsed_value
                continue

        # Fallback: treat as simple key
        data[key_path] = parsed_value

    # Compact the sources list: gaps in TDL_SOURCES_N_* numbering (e.g. a
    # commented-out source in the middle) leave empty placeholder entries
    # behind, which would otherwise fail validation with a confusing
    # "Either url or chat_id must be provided" error. Drop them and keep
    # the remaining sources in their original order.
    if "sources" in data:
        original_count = len(data["sources"])
        data["sources"] = [s for s in data["sources"] if s]
        dropped = original_count - len(data["sources"])
        if dropped:
            pass
            logging.getLogger(__name__).warning(
                f"Ignoring {dropped} gap(s) in TDL_SOURCES_N_* numbering; "
                f"{len(data['sources'])} source(s) configured"
            )

    return data


def _substitute_env_vars(data: Any) -> Any:
    """
    Recursively substitute ${VAR} syntax with environment variables.
    """
    if isinstance(data, dict):
        return {k: _substitute_env_vars(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [_substitute_env_vars(item) for item in data]
    elif isinstance(data, str):
        # Replace ${VAR} or ${VAR:-default} with environment variable
        pattern = r'\$\{([^}:]+)(?::[-]([^}]*))?\}'
        def replacer(match):
            var_name = match.group(1)
            default_value = match.group(2) if match.group(2) is not None else ""
            return os.environ.get(var_name, default_value)
        return re.sub(pattern, replacer, data)
    return data


def _yaml_syntax_message(error: yaml.YAMLError) -> str:
    """Describe a YAML syntax error by line and column only.

    PyYAML's own message can quote the source: tag and alias errors repeat the
    name, and the marks can carry a snippet of the line. A mistyped api_hash
    line would then end up in the output, so none of that text is used.
    """
    mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
    if mark is None:
        return "Invalid YAML syntax"
    return f"Invalid YAML syntax at line {mark.line + 1}, column {mark.column + 1}"


def _load_from_yaml(path: str) -> dict:
    """Load configuration from YAML file."""
    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError(f"Configuration file not found: {path}")

    with open(config_path, "r", encoding="utf-8") as f:
        raw_data = yaml.safe_load(f)

    if raw_data is None:
        raise ConfigError(f"Configuration file is empty: {path}")
    if not isinstance(raw_data, dict):
        raise ConfigError(
            f"Configuration file must be a YAML mapping of settings, not a list or a value: {path}"
        )

    # Substitute environment variables in YAML values
    return _substitute_env_vars(raw_data)


def _merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base. Dicts merge, other values replace."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path: str = "/app/config.yaml") -> Config:
    """
    Load configuration from a YAML file and environment variables.

    Precedence:
    1. TDL_ prefixed environment variables, setting by setting
    2. YAML configuration file
    3. Schema defaults

    The file is optional when environment variables are set.

    Args:
        path: Path to YAML configuration file (fallback)

    Returns:
        Validated Config instance

    Raises:
        ConfigError: If configuration is invalid or cannot be loaded
    """
    env_data = _load_from_env()

    file_data: dict = {}
    if env_data is None or Path(path).exists():
        # The file is required only when no environment variables are set
        try:
            file_data = _load_from_yaml(path)
        except yaml.YAMLError as e:
            raise ConfigError(_yaml_syntax_message(e))
        except ConfigError as e:
            if env_data is None or "empty" not in str(e):
                raise
        except Exception as e:
            raise ConfigError(f"Failed to read configuration file: {e}")

    data = _merge(file_data, env_data or {})

    # Apply legacy environment variable overrides (for backward compatibility)
    if "API_ID" in os.environ and "api_id" not in data:
        try:
            data["api_id"] = int(os.environ["API_ID"])
        except ValueError:
            raise ConfigError("Environment variable API_ID must be a valid integer")

    if "API_HASH" in os.environ and "api_hash" not in data:
        data["api_hash"] = os.environ["API_HASH"]

    if "DOWNLOAD_DIR" in os.environ and "download_dir" not in data:
        data["download_dir"] = os.environ["DOWNLOAD_DIR"]

    # Validate with pydantic
    try:
        config = Config.model_validate(data)
        return config
    except Exception as e:
        error_msg = str(e)
        errors = _field_errors(e)

        # Extract the most relevant error information
        if "validation error" in error_msg.lower():
            lines = error_msg.split("\n")
            field_errors = []
            for line in lines:
                if "Field required" in line:
                    field_errors.append(line.strip())
                elif "Input should be" in line:
                    field_errors.append(line.strip())
                elif "should be greater than" in line:
                    field_errors.append(line.strip())

            if field_errors:
                raise ConfigError(
                    f"Configuration validation failed:\n" + "\n".join(field_errors), errors
                )

        raise ConfigError(f"Configuration validation failed: {error_msg}", errors)
