"""Filename pattern filters, including wiring through build_filters."""

import re

import pytest

from src.config.schema import GlobalFilters
from src.config.source_parser import build_filters
from src.filters.pattern import regex_error
from tests.conftest import MockDocument, MockMessage


def _msg(name: str) -> MockMessage:
    return MockMessage(document=MockDocument(file_name=name))


class TestBuildFiltersPatterns:
    """PatternFilter must accept the include/exclude fields that build_filters passes."""

    @pytest.mark.asyncio
    async def test_include_and_exclude_patterns_are_applied(self):
        filt = build_filters(
            GlobalFilters(
                include_patterns=["*book*"],
                exclude_patterns=["*draft*"],
            )
        )

        assert await filt.matches(_msg("mybook.pdf"))
        assert not await filt.matches(_msg("draft-book.pdf"))
        assert not await filt.matches(_msg("notes.pdf"))

    @pytest.mark.asyncio
    async def test_exclude_only_patterns_are_applied(self):
        filt = build_filters(GlobalFilters(exclude_patterns=["*tmp*"]))

        assert await filt.matches(_msg("book.pdf"))
        assert not await filt.matches(_msg("book.tmp.pdf"))


class TestInvalidRegex:
    """A bad regex must not stop the app from starting. It only fails matching."""

    @pytest.mark.parametrize("field", ["include_patterns", "exclude_patterns"])
    def test_bad_regex_does_not_fail_when_the_filter_is_built(self, field):
        build_filters(GlobalFilters(**{field: ["*(1)*"]}))

    @pytest.mark.asyncio
    async def test_bad_regex_fails_at_match_time_as_on_main(self):
        filt = build_filters(GlobalFilters(exclude_patterns=["*(1)*"]))

        with pytest.raises(re.error):
            await filt.matches(_msg("book.pdf"))

    def test_valid_regex_and_wildcards_still_build(self):
        build_filters(GlobalFilters(include_patterns=["^[A-Z].*\\.pdf$", "*book*"]))


class TestRegexError:
    """regex_error explains why a pattern counted as a regex when it does not compile."""

    @pytest.mark.parametrize(
        "pattern, trigger",
        [("*(1)*", "contains '('"), ("*C++*", "contains '+'"), ("[unclosed", "contains '['"),
         ("^abc(", "starts with '^'"), ("abc(def$", "ends with '$'")],
    )
    def test_names_the_reason_the_pattern_was_a_regex(self, pattern, trigger):
        message = regex_error(pattern)

        assert message is not None
        assert pattern in message
        assert trigger in message
        assert "does not compile" in message

    @pytest.mark.parametrize("pattern", ["*.pdf", "*book*", "^[A-Z].*\\.pdf$", "(?i)book", ".*\\(1\\).*"])
    def test_none_for_wildcards_and_valid_regexes(self, pattern):
        assert regex_error(pattern) is None

    @pytest.mark.parametrize(
        "pattern",
        ["a{4294967296}", "(" * 600 + "a" + ")" * 600],
        ids=["repeat-too-large", "deeply-nested-groups"],
    )
    def test_compile_failures_other_than_re_error_are_reported(self, pattern):
        """OverflowError and RecursionError from re.compile must not escape as a traceback."""
        message = regex_error(pattern)

        assert message is not None
        assert "does not compile" in message
