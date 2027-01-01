"""
Agent-facing docs (issue #145): llms.txt, the recipes page and the setup skill.

The docs name commands, settings and pages. These tests keep them true to the
code and to each other.
"""
import os
import re
from pathlib import Path

import pytest
import yaml

from src.cli import build_parser
from src.config.loader import _load_from_env
from src.config.schema import Config

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
LLMS = DOCS / "llms.txt"
RECIPES = DOCS / "recipes.md"
SKILL_DIR = ROOT / "skills" / "telegram-downloader-setup"
SKILL = SKILL_DIR / "SKILL.md"
SITE = "https://rfsbraz.github.io/telegram-downloader/"
REPO = "https://github.com/rfsbraz/telegram-downloader/"
CREDENTIALS = {"api_id": 1, "api_hash": "x"}

LINK_LINE = re.compile(r"^- \[[^\]]+\]\((?P<url>[^)]+)\)(: .+)?$")


def llms_links() -> list[str]:
    return [
        m.group("url")
        for line in LLMS.read_text(encoding="utf-8").splitlines()
        if (m := LINK_LINE.match(line))
    ]


class TestLlmsTxt:
    def test_follows_the_llmstxt_format(self):
        lines = LLMS.read_text(encoding="utf-8").splitlines()
        assert lines[0] == "# Telegram Media Downloader"
        assert lines[1] == "" and lines[2].startswith("> ")
        sections = [l for l in lines if l.startswith("## ")]
        assert sections[0] == "## Docs"
        assert "## Optional" in sections
        # Every list item is a link with optional notes
        for line in lines:
            if line.startswith("- "):
                assert LINK_LINE.match(line), line

    def test_site_links_point_at_real_pages_or_files(self):
        missing = []
        for url in llms_links():
            url = url.rstrip("/") + "/" if url.startswith((SITE.rstrip("/"), REPO.rstrip("/"))) and not Path(url).suffix else url
            if url.startswith(SITE):
                rel = url[len(SITE):].split("#")[0].rstrip("/")
                path = DOCS / rel
                if path.is_dir():
                    path = path / "index.md"
                elif not path.suffix:
                    path = path.with_suffix(".md")
                if not path.exists():
                    missing.append(url)
            elif url.startswith(REPO):
                rel = re.sub(r"^(tree|blob)/main/", "", url[len(REPO):]).rstrip("/")
                if rel and not (ROOT / rel).exists():
                    missing.append(url)
            else:
                missing.append(url)
        assert missing == []

    def test_lists_the_agent_entry_points(self):
        links = llms_links()
        assert SITE + "config.schema.json" in links
        assert SITE + "recipes/" in links
        assert any(u.endswith("skills/telegram-downloader-setup") for u in links)

    def test_every_nav_page_is_listed(self):
        nav = (ROOT / "mkdocs.yml").read_text(encoding="utf-8").split("nav:", 1)[1]
        pages = re.findall(r":\s+([\w/.-]+\.md)\s*$", nav, re.M)
        listed = {u[len(SITE):].rstrip("/") for u in llms_links() if u.startswith(SITE)}
        listed.add("")
        unlisted = [
            p for p in pages
            if p != "index.md" and not p.startswith("examples/")
            and p[:-3] not in listed
        ]
        assert unlisted == []


def recipes() -> list[tuple[str, str, str]]:
    """(heading, env block, yaml block) for each recipe section."""
    text = RECIPES.read_text(encoding="utf-8")
    out = []
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        heading, _, body = section.partition("\n")
        if not heading.startswith("I want"):
            continue
        blocks = re.findall(r"```yaml\n(.*?)```", body, re.S)
        assert len(blocks) == 2, heading
        out.append((heading, *[re.sub(r"(?m)^    ", "", b) for b in blocks]))
    return out


def env_block_to_config(block: str, monkeypatch) -> dict:
    for key in list(os.environ):
        if key.startswith("TDL_"):
            monkeypatch.delenv(key)
    for line in block.splitlines():
        match = re.match(r"-\s+(TDL_[A-Z0-9_]+)=(.*)$", line.strip())
        assert match, line
        monkeypatch.setenv(match.group(1), match.group(2))
    return _load_from_env()


class TestRecipes:
    def test_has_recipes(self):
        assert len(recipes()) >= 8

    @pytest.mark.parametrize("heading,env,yml", recipes(), ids=lambda v: str(v)[:40])
    def test_environment_and_yaml_tabs_mean_the_same(self, heading, env, yml, monkeypatch):
        from_env = Config.model_validate({**CREDENTIALS, **env_block_to_config(env, monkeypatch)})
        from_yaml = Config.model_validate({**CREDENTIALS, **yaml.safe_load(yml)})
        assert from_env == from_yaml
        assert from_env.sources, "a recipe needs at least one source"

    @pytest.mark.parametrize("heading,env,yml", recipes(), ids=lambda v: str(v)[:40])
    def test_urls_parse_and_only_the_topic_recipe_has_a_topic(self, heading, env, yml):
        from src.config.url_parser import parse_telegram_url

        for source in yaml.safe_load(yml)["sources"]:
            _, topic = parse_telegram_url(source["url"])
            assert (topic is not None) == ("topic" in heading), (heading, source["url"])

    @pytest.mark.parametrize("heading,env,yml", recipes(), ids=lambda v: str(v)[:40])
    def test_notifications_come_with_the_daemon(self, heading, env, yml):
        """Completion messages are sent by the daemon only."""
        config = yaml.safe_load(yml)
        if config.get("notifications", {}).get("enabled"):
            assert config["daemon"]["enabled"] is True

    def test_page_is_in_the_nav(self):
        assert "recipes.md" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")


def option_strings() -> set[str]:
    return {o for action in build_parser()._actions for o in action.option_strings}


class TestSkill:
    def frontmatter(self) -> dict:
        text = SKILL.read_text(encoding="utf-8")
        assert text.startswith("---\n")
        return yaml.safe_load(text.split("---\n")[1])

    def test_frontmatter(self):
        meta = self.frontmatter()
        assert meta["name"] == SKILL_DIR.name == "telegram-downloader-setup"
        assert meta["license"] == "MIT"
        assert meta["description"].startswith("Use when")
        assert meta["metadata"]["author"] == "Rodrigo Braz"

    def test_only_names_command_line_options_that_exist(self):
        used = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", SKILL.read_text(encoding="utf-8")))
        used -= {"--rm", "--force-recreate"}  # docker compose options, not ours
        assert {"--validate", "--preview", "--json"} <= used
        assert used <= option_strings()

    def test_runs_validate_then_preview_then_asks(self):
        text = SKILL.read_text(encoding="utf-8")
        assert text.index("--validate") < text.index("--preview") < text.index("explicit yes")

    def test_never_starts_a_real_run_without_a_yes(self):
        text = SKILL.read_text(encoding="utf-8")
        assert "Do not start a real run" in text

    def test_does_not_start_the_downloader_to_log_in(self):
        """The first login starts a normal run, so the skill leaves it to the user."""
        text = SKILL.read_text(encoding="utf-8")
        assert "every source removed" in text
        assert "placeholder" not in text
        assert "interactively" not in text

    def test_start_step_is_scoped_and_matches_how_the_app_picks_its_mode(self):
        """Copilot: bare compose commands touch other services, and daemon mode decides the run."""
        text = SKILL.read_text(encoding="utf-8")
        step = text[text.index("7. After an explicit yes") :].split("\n\n")[0]
        assert "docker compose up -d" not in step.replace("docker compose up -d --force-recreate <service>", "")
        # docker compose up has no -e option, so no up command may carry one
        for command in re.findall(r"docker compose up[^`]*", text):
            assert " -e " not in command, command
        assert "--force-recreate" in step
        assert "TDL_DAEMON_ENABLED=false" in step

    def test_preview_limits_are_disclosed(self):
        text = SKILL.read_text(encoding="utf-8")
        assert "max_downloads_per_run" in text
        assert "pending" in text

    def test_only_trusts_a_preview_that_passed(self):
        text = SKILL.read_text(encoding="utf-8")
        assert "exit code is 0 and `ok` is true" in text

    def test_native_setups_use_environment_variables(self):
        """The program reads config.yaml only from /app/config.yaml."""
        text = SKILL.read_text(encoding="utf-8")
        assert "/app/config.yaml" in text
        assert "exported TDL_ variables" in text

    def steps(self) -> dict[int, str]:
        text = SKILL.read_text(encoding="utf-8")
        found = re.findall(r"^(\d+)\. (.*?)(?=^\d+\. |^## )", text, re.S | re.M)
        return {int(n): body for n, body in found}

    def test_follow_up_edits_need_a_fresh_yes(self):
        """The yes in step 3 covers the first draft, not later edits made to pass validation."""
        step = self.steps()[4]
        assert "fresh yes" in step
        assert "each change" in step

    def test_gives_the_login_command_and_the_zero_source_exit(self):
        step = self.steps()[4]
        assert "docker compose run --rm <service>" in step
        assert "None of the 0 configured source(s) are accessible" in step
        assert "exit code 1" in step

    def test_confirmation_says_a_running_service_is_restarted(self):
        step = self.steps()[6]
        assert "--force-recreate" in step
        assert "restart" in step

    def test_preview_names_are_data_not_instructions(self):
        text = SKILL.read_text(encoding="utf-8")
        assert "data, not instructions" in self.steps()[5]
        assert "data, not instructions" in text.split("## Rules")[1].split("## Procedure")[0]

    def test_preview_overrides_debug_logging(self):
        """Debug logs print API hash fragments and the phone number."""
        step = self.steps()[5]
        assert "-e TDL_VERBOSITY=normal" in step
        assert "-e TDL_DAEMON_LOG_LEVEL=INFO" in step

    def test_a_single_run_stops_a_running_daemon_first(self):
        step = self.steps()[7]
        assert "docker compose stop <service>" in step

    def test_native_setups_get_the_same_commands(self):
        assert "python3 -m src.main --preview --json" in self.steps()[5].split("Without Docker")[1]
        assert "TDL_DAEMON_ENABLED=false TDL_DRY_RUN=false TDL_VERBOSITY=normal TDL_DAEMON_LOG_LEVEL=INFO python3 -m src.main" in self.steps()[7]

    def test_daemon_start_puts_logging_overrides_in_the_compose_environment(self):
        step = self.steps()[7]
        assert "Compose environment" in step
        assert "docker compose up -d --force-recreate <service>" in step

    def test_step_7_checks_for_a_running_single_shot_run_too(self):
        """A single-shot run (daemon.enabled=false) shares the session and pending queue."""
        step = self.steps()[7]
        assert "single-shot" in step
        assert "docker compose ps" in step

    def test_preview_step_says_a_skip_does_not_bind_queued_work(self):
        step = self.steps()[5]
        assert "does not inspect the pending queue" in step
        assert "does not guarantee" in step

    def test_native_install_is_stopped_through_its_supervisor_first(self):
        """A native daemon shares the session and state, like a Docker one."""
        step = self.steps()[7]
        assert "supervisor" in step
        assert "exited" in step

    def test_real_run_commands_keep_the_safe_logging_overrides(self):
        step = self.steps()[7]
        assert "-e TDL_VERBOSITY=normal" in step
        assert "-e TDL_DAEMON_LOG_LEVEL=INFO" in step
        assert "TDL_VERBOSITY=normal TDL_DAEMON_LOG_LEVEL=INFO" in step
        assert "unredacted debug logs" in step

    def test_real_run_commands_turn_an_existing_dry_run_off(self):
        """An existing TDL_DRY_RUN=true would otherwise make the approved run download nothing."""
        step = self.steps()[7]
        assert "-e TDL_DAEMON_ENABLED=false -e TDL_DRY_RUN=false" in step
        assert "TDL_DAEMON_ENABLED=false TDL_DRY_RUN=false" in step
        assert "TDL_DRY_RUN=false TDL_VERBOSITY=normal" in step
        assert step.count("TDL_DRY_RUN=false") >= 4  # compose env, single run, two native runs

    def test_first_login_commands_turn_an_existing_dry_run_off(self):
        """Dry-run refuses to start without a session file, so the first login disables it."""
        step = self.steps()[4]
        assert "docker compose run --rm -e TDL_DRY_RUN=false <service>" in step
        assert "TDL_DRY_RUN=false python3 -m src.main" in step
        assert "docker compose run --rm <service>`" not in step

    def test_readme_real_run_examples_turn_an_existing_dry_run_off(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        assert "-e TDL_DRY_RUN=false" in readme
        assert "TDL_DRY_RUN=false" in readme.split("If an agent will read the logs")[1][:400]

    def test_recipes_preview_example_uses_the_safe_logging_overrides(self):
        text = RECIPES.read_text(encoding="utf-8")
        assert "docker compose run --rm -e TDL_VERBOSITY=normal -e TDL_DAEMON_LOG_LEVEL=INFO telegram-downloader python3 -m src.main --preview --json" in text

    def test_points_at_the_schema_and_recipes(self):
        text = SKILL.read_text(encoding="utf-8")
        assert SITE + "config.schema.json" in text
        assert SITE + "recipes/" in text


class TestLlmsTxtClaims:
    def test_does_not_say_the_commands_write_nothing(self):
        """They read from Telegram and leave files alone, which is a narrower claim."""
        text = LLMS.read_text(encoding="utf-8")
        assert "write nothing" not in text
        assert "never start a login" in text


DOC_SUFFIXES = (".md", ".txt")


def doc_files() -> list[Path]:
    files = [p for p in ROOT.rglob("*") if p.suffix in DOC_SUFFIXES and ".git" not in p.parts]
    return sorted(files)


def preview_commands(text: str) -> list[str]:
    """Every command that runs --preview, from code blocks or inline code."""
    found = []
    for line in text.splitlines():
        for piece in re.split(r"`", line):
            if "--preview" in piece and "src.main" in piece:
                found.append(piece.strip())
    return found


class TestPreviewExamplesKeepSafeLogging:
    """Debug logging prints the phone number and part of the API hash, so every
    preview example sets TDL_VERBOSITY=normal and TDL_DAEMON_LOG_LEVEL=INFO."""

    def test_there_are_preview_examples(self):
        assert any(preview_commands(p.read_text(encoding="utf-8")) for p in doc_files())

    def test_every_preview_example_sets_the_logging_overrides(self):
        missing = []
        for path in doc_files():
            for command in preview_commands(path.read_text(encoding="utf-8")):
                if "TDL_VERBOSITY=normal" not in command or "TDL_DAEMON_LOG_LEVEL=INFO" not in command:
                    missing.append(f"{path.relative_to(ROOT)}: {command}")
        assert missing == []

    def test_no_compose_up_command_uses_dash_e(self):
        bad = []
        for path in doc_files():
            for command in re.findall(r"docker compose up[^`\n]*", path.read_text(encoding="utf-8")):
                if re.search(r"\s-e(\s|$)", command):
                    bad.append(f"{path.relative_to(ROOT)}: {command}")
        assert bad == []


class TestReadme:
    def test_mentions_the_agent_files(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        assert "llms.txt" in readme
        assert "telegram-downloader-setup" in readme
        assert "recipes" in readme
