"""
Filename pattern filtering.

Filters messages based on filename patterns, supporting both simple
wildcards (user-friendly) and regex patterns (power users).
"""

import re
import fnmatch
from pyrogram.types import Message
from src.filters.base import BaseFilter
from src.media import get_media, is_photo_only, photo_filename


REGEX_INDICATORS = ('^', '$', '(', ')', '[', ']', '{', '}', '|', '+')


def regex_reason(pattern: str) -> str | None:
    """Say why a pattern is treated as a regex, or None when it is a wildcard."""
    if pattern.startswith('^'):
        return "starts with '^'"
    if pattern.endswith('$'):
        return "ends with '$'"
    for char in pattern:
        if char in REGEX_INDICATORS:
            return f"contains '{char}'"
    return None


def regex_error(pattern: str) -> str | None:
    """Explain why a regex-classified pattern does not compile, or None when it is fine."""
    reason = regex_reason(pattern)
    if reason is None:
        return None
    try:
        re.compile(pattern)
    except (re.error, OverflowError, RecursionError) as e:
        return (
            f"'{pattern}' is treated as a regex because it {reason}, but it does not "
            f"compile: {e}. Write a valid regex and escape literal characters with a backslash."
        )
    return None


class PatternFilter(BaseFilter):
    """
    Filter messages by filename patterns.

    Supports both wildcard patterns (e.g., "*book*", "*.pdf") and
    regex patterns (e.g., "^[A-Z].*\\.pdf$"). Pattern type is
    auto-detected based on regex indicators.

    Include patterns use OR logic (any match → accept).
    Exclude patterns use OR logic (any match → reject).
    Excludes are checked first for early rejection.
    """

    skip_reason = "pattern"

    def __init__(
        self,
        include: list[str] | None = None,
        exclude: list[str] | None = None
    ):
        """
        Initialize pattern filter.

        Args:
            include: Patterns to include (OR logic), None for all
            exclude: Patterns to exclude (OR logic), None for none

        Pattern auto-detection:
            - Regex: starts with ^, ends with $, or contains regex chars
            - Wildcard: everything else (user-friendly default)
        """
        self.include_patterns = self._compile_patterns(include or [])
        self.exclude_patterns = self._compile_patterns(exclude or [])

    def _compile_patterns(self, patterns: list[str]) -> list[tuple[str, bool]]:
        """
        Compile patterns and detect type (wildcard vs regex).

        Args:
            patterns: List of pattern strings

        Returns:
            List of tuples: [(pattern, is_regex), ...]
        """
        compiled = []

        for pattern in patterns:
            compiled.append((pattern, regex_reason(pattern) is not None))

        return compiled

    def _matches_pattern(self, filename: str, pattern: str, is_regex: bool) -> bool:
        """
        Check if filename matches pattern.

        Args:
            filename: Filename to check
            pattern: Pattern string
            is_regex: True for regex, False for wildcard

        Returns:
            True if filename matches pattern
        """
        if is_regex:
            # Regex pattern matching
            return re.search(pattern, filename) is not None
        else:
            # Wildcard pattern matching (case-insensitive)
            return fnmatch.fnmatch(filename.lower(), pattern.lower())

    async def matches(self, message: Message) -> bool:
        """
        Check if message filename matches pattern criteria.

        Args:
            message: Pyrogram Message to evaluate

        Returns:
            True if filename passes include/exclude filters
        """
        media_obj = get_media(message, include_photos=True)

        if not media_obj:
            return False

        filename = getattr(media_obj, "file_name", None)
        if not filename and is_photo_only(message):
            filename = photo_filename(message)
        if not filename:
            # No filename to filter - pass through
            return True

        # Check exclude patterns first (early rejection)
        for pattern, is_regex in self.exclude_patterns:
            if self._matches_pattern(filename, pattern, is_regex):
                return False

        # Check include patterns (OR logic)
        if not self.include_patterns:
            # No include patterns - accept all (that passed excludes)
            return True

        for pattern, is_regex in self.include_patterns:
            if self._matches_pattern(filename, pattern, is_regex):
                return True

        # Has include patterns but none matched
        return False
