"""
JSON Schema for the configuration, generated from the pydantic models.

The committed copy lives in docs/config.schema.json, so the docs site serves it
at https://rfsbraz.github.io/telegram-downloader/config.schema.json.
Regenerate it after changing src/config/schema.py:

    python -m src.config.schema_export
"""
import json
import sys
from pathlib import Path

from .schema import Config

SCHEMA_ID = "https://rfsbraz.github.io/telegram-downloader/config.schema.json"
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "config.schema.json"


def _ref_name(prop: dict) -> str | None:
    ref = prop.get("$ref")
    return ref.split("/")[-1] if ref else None


def build_schema() -> dict:
    """The config models as a JSON Schema, with each setting's TDL_ variable."""
    schema = Config.model_json_schema()
    defs = schema["$defs"]

    for name, prop in schema["properties"].items():
        section = _ref_name(prop)
        if section:
            # Nested sections map as TDL_<SECTION>_<KEY>
            for key, child in defs[section]["properties"].items():
                child["x-env"] = f"TDL_{name}_{key}".upper()
        elif name != "sources":
            prop["x-env"] = f"TDL_{name}".upper()

    # Sources are a list, set one item at a time
    schema["properties"]["sources"]["x-env"] = "TDL_SOURCES_<n>_<FIELD>"
    source = defs["SourceConfig"]
    source["properties"]["filters"]["x-env"] = "TDL_SOURCES_<n>_FILTERS_<FIELD>"
    # A source needs a url or a chat_id. The models only check this when a source is parsed.
    source["anyOf"] = [{"required": ["url"]}, {"required": ["chat_id"]}]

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
