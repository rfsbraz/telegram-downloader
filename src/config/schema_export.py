"""
JSON Schema for the configuration, generated from the pydantic models.

The committed copy lives in docs/config.schema.json, so the docs site serves it
at https://rfsbraz.github.io/telegram-downloader/config.schema.json.
Regenerate it after changing src/config/schema.py:

    python -m src.config.schema_export

pydantic cannot export what the models' custom validators check, so the
formats of the log level, dates, active hours, speed and sizes are written
here as patterns. tests/unit/config/test_json_schema.py compares the schema
with the models on sample values, so a drift shows up as a test failure.
"""
import copy
import json
import sys
from pathlib import Path

from .schema import Config

SCHEMA_ID = "https://rfsbraz.github.io/telegram-downloader/config.schema.json"
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "config.schema.json"

LOG_LEVELS = ("debug", "info", "warning", "error", "critical")


def _any_case(word: str) -> str:
    return "".join(f"[{c.upper()}{c.lower()}]" for c in word)


_HOUR_MIN = r"([01]?\d|2[0-3]):[0-5]\d"
_WINDOW = f"{_HOUR_MIN}-{_HOUR_MIN}"
_NUMBER = r"(\d+(\.\d*)?|\.\d+)"
_MONTH_DAY = (
    r"((0[13578]|1[02])-(0[1-9]|[12]\d|3[01])"
    r"|(0[469]|11)-(0[1-9]|[12]\d|30)"
    r"|02-(0[1-9]|[12]\d))"
)
_TIME = r"([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d+)?)?"
_ZERO_NUMBER = r"(?![\s0.]*[A-Za-z/]*\s*$)"

PATTERNS = {
    # Case-insensitive, blank means unset
    "log_level": r"^\s*(" + "|".join(_any_case(w) for w in LOG_LEVELS) + r")?\s*$",
    # Windows like 02:00-08:00, comma-separated, blank means no restriction
    "schedule_active_hours": rf"^\s*$|^\s*{_WINDOW}(\s*,\s*{_WINDOW})*\s*,?\s*$",
    # 500KB, 5MB, 1.5mb, optionally with /s. Zero is not allowed.
    "max_download_speed": rf"^$|^{_ZERO_NUMBER}\s*{_NUMBER}\s*({_any_case('b')}|[KkMmGg][Bb])?(/[Ss])?\s*$",
    # Blank or 0 turn the check off, otherwise a size with a unit
    "min_free_space": rf"^$|^\s*0\s*$|^\s*{_NUMBER}\s*([Bb]|[KkMmGgTt][Bb])\s*$",
    "api_hash": r"\S",
    # YYYY-MM-DD, or with a time and an optional zone. Month lengths are checked,
    # leap years are not.
    "datetime": rf"^\d{{4}}-{_MONTH_DAY}([T ]{_TIME}(Z|[+-]\d{{2}}:?\d{{2}})?)?$",
}


def _string_branch(prop: dict) -> dict:
    """The string part of a property, which may be wrapped in anyOf with null."""
    for option in prop.get("anyOf", [prop]):
        if option.get("type") == "string":
            return option
    raise KeyError(prop)


def _add_patterns(prop: dict, key: str) -> None:
    branch = _string_branch(prop)
    branch.pop("format", None)
    if key == "api_hash":
        branch.pop("minLength", None)
        prop.pop("minLength", None)
    branch["pattern"] = PATTERNS[key]


def _name_env(properties: dict, prefix: str) -> None:
    for key, prop in properties.items():
        prop["x-env"] = prefix + key.upper()


def build_schema() -> dict:
    """The config models as a JSON Schema, with each setting's TDL_ variable."""
    schema = Config.model_json_schema()
    defs = schema["$defs"]
    top = schema["properties"]

    # Source filters have the same shape as the global ones but their own variables
    source_filters = copy.deepcopy(defs["GlobalFilters"])
    source_filters["title"] = "SourceFilters"
    defs["SourceFilters"] = source_filters
    source = defs["SourceConfig"]
    source["properties"]["filters"]["anyOf"][0] = {"$ref": "#/$defs/SourceFilters"}

    for name, prop in top.items():
        section = prop.get("$ref", "").split("/")[-1]
        if section:
            # Nested sections map as TDL_<SECTION>_<KEY>
            _name_env(defs[section]["properties"], f"TDL_{name.upper()}_")
        elif name != "sources":
            prop["x-env"] = f"TDL_{name}".upper()
    top["sources"]["x-env"] = "TDL_SOURCES_<n>_<FIELD>"
    for key, prop in source["properties"].items():
        if key != "filters":
            prop["x-env"] = f"TDL_SOURCES_<n>_{key.upper()}"
    _name_env(source_filters["properties"], "TDL_SOURCES_<n>_FILTERS_")

    # What the models' custom validators check
    _add_patterns(defs["DaemonConfig"]["properties"]["log_level"], "log_level")
    for key in ("schedule_active_hours", "max_download_speed", "min_free_space", "api_hash"):
        _add_patterns(top[key], key)
    for section in ("GlobalFilters", "SourceFilters"):
        for key in ("only_after", "only_before"):
            _add_patterns(defs[section]["properties"][key], "datetime")

    # A source needs a url or a chat_id. The models only check this when a source is
    # parsed, so it is written out here.
    source["anyOf"] = [
        {"required": ["url"], "properties": {"url": {"type": "string", "minLength": 1}}},
        {"required": ["chat_id"], "properties": {"chat_id": {"type": "integer"}}},
    ]

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "Telegram Media Downloader configuration",
        "description": (
            "Settings for config.yaml. Each setting can also be set with the TDL_ "
            "variable named in x-env, which overrides the file."
        ),
        **schema,
    }


def render_schema() -> str:
    return json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    SCHEMA_PATH.write_text(render_schema(), encoding="utf-8")
    print(f"Wrote {SCHEMA_PATH}", file=sys.stderr)
