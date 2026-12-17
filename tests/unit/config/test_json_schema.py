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

CREDENTIALS = {"api_id": 1, "api_hash": "x"}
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

    def ref(prop):
        options = prop.get("anyOf", [prop])
        return next((o["$ref"].split("/")[-1] for o in options if "$ref" in o), None)

    def walk(props, path):
        for name, prop in props.items():
            section = ref(prop)
            if section:
                yield from walk(defs[section]["properties"], path + (name,))
            elif "x-env" in prop and "<" not in prop["x-env"]:
                yield prop["x-env"], path + (name,), leaf_type(prop)
            elif prop.get("x-env", "").startswith("TDL_SOURCES_<n>_<FIELD>"):
                yield from walk(defs["SourceConfig"]["properties"], (name, 0))
            elif "x-env" in prop:
                yield prop["x-env"].replace("<n>", "0"), path + (name,), leaf_type(prop)

    yield from walk(schema["properties"], ())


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


def model_accepts(config: dict) -> bool:
    try:
        Config.model_validate({**CREDENTIALS, **config})
    except Exception:
        return False
    return True


def schema_accepts(config: dict) -> bool:
    return not list(validator().iter_errors({**CREDENTIALS, **config}))


class TestSchemaAgreesWithTheModels:
    """Values the models' custom validators check must get the same answer here."""

    @pytest.mark.parametrize(
        "config",
        [
            *({"daemon": {"log_level": v}} for v in ["DEBUG", "debug", "Warning", " info ", "", "LOUD", "trace"]),
            *({"schedule_active_hours": v} for v in [
                "", "02:00-08:00", "2:00-8:00", "02:00-08:00,22:00-23:59", "02:00-08:00, 22:00-23:59",
                "23:00-06:00", "not-a-window", "25:00-08:00", "02:00-08:60", "02:00", "02:00-08:00;22:00-23:00",
            ]),
            *({"max_download_speed": v} for v in [
                "", "5MB", "500KB", "500kb/s", "1.5mb", "100", "10B", "0MB", "0", "fast", "5TB", "MB", "-5MB",
            ]),
            *({"min_free_space": v} for v in [
                "", "0", " 0 ", " ", "  ", "1GB", "5gb", "1.5TB", "500MB", "100B", "5", "lots", "5XB", "GB",
            ]),
            *({"global_filters": {"only_after": v}} for v in [
                "2026-01-01", "2026-01-31T23:59:59", "2026-01-31T10:00", "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00+01:00", "yesterday", "01/02/2026", "2026-1-1",
                "2026-02-30", "2026-04-31", "2026-13-01", "2026-00-10", "2026-01-32", "2026-01-01T25:00:00",
                "2026-01-01T10:60", "2026-01-01 10:30", "2026-02-28",
            ]),
            {"sources": [{"url": "https://t.me/example", "filters": {"only_before": "2026-01-31"}}]},
            {"sources": [{"url": "https://t.me/example", "filters": {"only_before": "later"}}]},
            {"api_hash": "   "},
        ],
        ids=lambda c: str(c)[:60],
    )
    def test_same_verdict(self, config):
        assert schema_accepts(config) == model_accepts(config)


class TestSourcesNeedAnIdentifier:
    @pytest.mark.parametrize(
        "source",
        [
            {"url": None, "chat_id": None},
            {"url": ""},
            {"name": "only a name"},
            {"chat_id": None},
            {},
        ],
    )
    def test_rejected(self, source):
        assert not schema_accepts({"sources": [source]})

    @pytest.mark.parametrize(
        "source",
        [{"url": "https://t.me/example"}, {"chat_id": -100123}, {"url": "https://t.me/e", "chat_id": None}],
    )
    def test_accepted(self, source):
        assert schema_accepts({"sources": [source]})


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
            assert key in data or isinstance(data, list), f"{name} did not reach {path}"
            data = data[key]

    def test_sources_are_covered_with_their_filters(self):
        names = {name for name, _, _ in env_leaves(build_schema())}
        assert {
            "TDL_SOURCES_0_URL",
            "TDL_SOURCES_0_CHAT_ID",
            "TDL_SOURCES_0_FILTERS_EXTENSIONS",
            "TDL_SOURCES_0_FILTERS_MIN_SIZE",
        } <= names

    def test_source_filters_do_not_claim_the_global_variables(self):
        schema = build_schema()
        source_filters = schema["$defs"]["SourceConfig"]["properties"]["filters"]["anyOf"][0]
        assert source_filters == {"$ref": "#/$defs/SourceFilters"}
        for prop in schema["$defs"]["SourceFilters"]["properties"].values():
            assert prop["x-env"].startswith("TDL_SOURCES_<n>_FILTERS_")
        for prop in schema["$defs"]["GlobalFilters"]["properties"].values():
            assert prop["x-env"].startswith("TDL_GLOBAL_FILTERS_")

    def test_schema_documents_the_indexed_form(self):
        assert build_schema()["properties"]["sources"]["x-env"] == "TDL_SOURCES_<n>_<FIELD>"
