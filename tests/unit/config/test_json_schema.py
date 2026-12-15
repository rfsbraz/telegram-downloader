"""
The committed JSON Schema (docs/config.schema.json) must match the config
models, describe each setting's TDL_ variable accurately, and accept the
configs the docs and examples show.
"""
import json
import os
import re
from pathlib import Path

import pytest
import yaml

import jsonschema

from src.config.loader import _load_from_env
from src.config.schema import Config
from src.config.schema_export import SCHEMA_PATH, build_schema, render_schema

ROOT = Path(__file__).resolve().parents[3]
CONFIG_DOC = ROOT / "docs" / "configuration.md"
COMPOSE_EXAMPLES = sorted((ROOT / "examples").glob("*.yml"))

SAMPLE = {"integer": "5", "boolean": "true", "string": "x", "array": "a,b"}


def validator():
    return jsonschema.Draft202012Validator(build_schema())


def clear_tdl_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("TDL_"):
            monkeypatch.delenv(key)


def docs_yaml_example() -> dict:
    text = CONFIG_DOC.read_text(encoding="utf-8")
    block = text.split("## config.yaml Example", 1)[1]
    return yaml.safe_load(re.search(r"```yaml\n(.*?)```", block, re.S).group(1))


def leaf_type(prop: dict) -> str:
    options = prop.get("anyOf", [prop])
    return next(o["type"] for o in options if o.get("type") not in (None, "null"))


def env_leaves(schema: dict):
    """Yield (env name, path in the loader dict, json type) for every scalar setting."""
    defs = schema["$defs"]
    for name, prop in schema["properties"].items():
        ref = prop.get("$ref")
        if ref:
            for child, cprop in defs[ref.split("/")[-1]]["properties"].items():
                if "x-env" in cprop:
                    yield cprop["x-env"], (name, child), leaf_type(cprop)
        elif "x-env" in prop and "<" not in prop["x-env"]:
            yield prop["x-env"], (name,), leaf_type(prop)


class TestCommittedSchema:
    def test_file_matches_the_models(self):
        """This is the CI staleness check: regenerate with python -m src.config.schema_export."""
        assert SCHEMA_PATH.read_text(encoding="utf-8") == render_schema(), (
            "docs/config.schema.json is stale. Run: python -m src.config.schema_export"
        )

    def test_is_a_valid_json_schema(self):
        jsonschema.Draft202012Validator.check_schema(build_schema())

    def test_is_published_with_the_docs(self):
        assert SCHEMA_PATH == ROOT / "docs" / "config.schema.json"
        assert build_schema()["$id"] == (
            "https://rfsbraz.github.io/telegram-downloader/config.schema.json"
        )

    def test_requires_the_telegram_credentials(self):
        assert set(build_schema()["required"]) == {"api_id", "api_hash"}


class TestExistingConfigsStillValidate:
    def test_docs_config_yaml_example(self):
        assert list(validator().iter_errors(docs_yaml_example())) == []

    @pytest.mark.parametrize("path", COMPOSE_EXAMPLES, ids=lambda p: p.name)
    def test_compose_example_environment(self, path, monkeypatch):
        service = yaml.safe_load(path.read_text())["services"]["telegram-downloader"]
        clear_tdl_env(monkeypatch)
        for item in service.get("environment", []):
            key, _, value = item.partition("=")
            # Skip the YOUR_... placeholders, they are not valid values
            if key.startswith("TDL_") and not value.startswith("YOUR_"):
                monkeypatch.setenv(key, re.sub(r"\$\{[^}]*\}", "1", value))
        data = _load_from_env()
        # The examples ship placeholder credentials
        data.setdefault("api_id", 1)
        data.setdefault("api_hash", "x")
        # The loader leaves some values as strings for the models to coerce
        settings = Config.model_validate(data).model_dump(mode="json", exclude_unset=True)
        assert [e.message for e in validator().iter_errors(settings)] == []


class TestRejectsBadConfigs:
    def test_missing_credentials(self):
        assert list(validator().iter_errors({"sources": []}))

    @pytest.mark.parametrize(
        "patch",
        [
            {"daemon": {"check_interval": 5}},
            {"metrics": {"port": 70000}},
            {"verbosity": "loud"},
            {"notifications": {"detail_level": "all"}},
            {"max_concurrent_downloads": 50},
            {"sources": [{"name": "no url or chat id"}]},
        ],
    )
    def test_invalid_values(self, patch):
        config = {"api_id": 1, "api_hash": "x", **patch}
        assert list(validator().iter_errors(config))


class TestEnvVarNames:
    def test_schema_names_the_variable_for_each_setting(self):
        names = {name for name, _, _ in env_leaves(build_schema())}
        assert {
            "TDL_API_ID",
            "TDL_DRY_RUN",
            "TDL_DAEMON_CHECK_INTERVAL",
            "TDL_GLOBAL_FILTERS_EXTENSIONS",
            "TDL_NOTIFICATIONS_DISCORD_WEBHOOK_URL",
        } <= names

    @pytest.mark.parametrize("name,path,kind", sorted(env_leaves(build_schema())))
    def test_loader_maps_each_variable_to_the_documented_field(
        self, name, path, kind, monkeypatch
    ):
        clear_tdl_env(monkeypatch)
        monkeypatch.setenv(name, SAMPLE[kind])
        data = _load_from_env()
        for key in path:
            assert key in data, f"{name} did not reach {'.'.join(path)}"
            data = data[key]

    def test_sources_describe_their_indexed_variables(self):
        schema = build_schema()
        assert schema["properties"]["sources"]["x-env"] == "TDL_SOURCES_<n>_<FIELD>"
        filters = schema["$defs"]["SourceConfig"]["properties"]["filters"]
        assert filters["x-env"] == "TDL_SOURCES_<n>_FILTERS_<FIELD>"
