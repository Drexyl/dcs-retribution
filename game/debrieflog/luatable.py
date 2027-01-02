"""Reads the values that DCS writes as Lua source, without running them."""

from __future__ import annotations

import re
from typing import Any, TypeAlias

#: Lists are tables with the keys 1, 2, 3...
LuaTable: TypeAlias = dict[Any, Any]

#: DCS nests a few levels. Anything deeper isn't from DCS.
MAX_DEPTH = 50

_TOKEN = re.compile(
    r"""(?:\s++|--[^\n]*+)*+                      # blanks and comments
    (?: "(?P<string>(?:[^"\\]++|\\.)*+)"
      | (?P<number>[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?![\w.#]))
      | (?P<mark>[{}\[\]=,;])
      | (?P<word>[^\s{}\[\]=,;"]+)                # also -nan(ind) and 1.#INF
    )""",
    re.VERBOSE | re.DOTALL,
)
_ESCAPE = re.compile(r"\\(\d{1,3}|.)", re.DOTALL)
_WORDS = {"true": True, "false": False}
_ESCAPED = {"n": "\n", "r": "\r", "t": "\t"}


class DebriefLogError(ValueError):
    """The file is damaged, or DCS hasn't finished writing it."""


def _unescape(text: str) -> str:
    if "\\" not in text:
        return text

    def replace(match: re.Match[str]) -> str:
        code = match[1]
        if code.isdecimal():
            return chr(int(code))
        return _ESCAPED.get(code, code)

    return _ESCAPE.sub(replace, text)


class _Reader:
    def __init__(self, text: str, position: int) -> None:
        self._text = text
        self._position = position
        self._next: tuple[str, str] | None = None

    def peek(self) -> tuple[str, str]:
        """The kind and contents of the next token."""
        if self._next is None:
            match = _TOKEN.match(self._text, self._position)
            if match is None or match.lastgroup is None:
                raise DebriefLogError("The file ends too early")
            self._position = match.end()
            self._next = match.lastgroup, match[match.lastgroup]
        return self._next

    def take(self) -> tuple[str, str]:
        token = self.peek()
        self._next = None
        return token

    def expect(self, mark: str) -> None:
        if self.take() != ("mark", mark):
            raise DebriefLogError(f"Expected {mark}")

    def value(self, depth: int = 0) -> Any:
        kind, text = self.take()
        if kind == "string":
            return _unescape(text)
        if kind == "number":
            is_whole = len(text) < 20 and text.lstrip("+-").isdecimal()
            return int(text) if is_whole else float(text)
        if kind == "word":
            # Includes nil, and numbers that aren't any.
            return _WORDS.get(text)
        if text != "{" or depth >= MAX_DEPTH:
            raise DebriefLogError(f"Unexpected {text}")
        return self._rest_of_table(depth)

    def _rest_of_table(self, depth: int) -> LuaTable:
        table: LuaTable = {}
        unnamed = 0
        while self.peek() != ("mark", "}"):
            kind, text = self.peek()
            if (kind, text) == ("mark", "["):
                self.take()
                key = self.value(depth + 1)
                self.expect("]")
                if isinstance(key, dict):
                    raise DebriefLogError("A table can't be a key")
                self.expect("=")
                table[key] = self.value(depth + 1)
            elif kind == "word":
                self.take()
                if self.peek() == ("mark", "="):
                    self.take()
                    table[text] = self.value(depth + 1)
                else:
                    unnamed += 1
                    table[unnamed] = _WORDS.get(text)
            else:
                unnamed += 1
                table[unnamed] = self.value(depth + 1)
            if self.peek() in (("mark", ","), ("mark", ";")):
                self.take()
        self.take()
        return table


def read_globals(text: str, names: frozenset[str]) -> dict[str, Any]:
    """Reads the named variables. The others can be huge, and are skipped."""
    found: dict[str, Any] = {}
    # DCS indents everything inside of tables.
    for match in re.finditer(r"^([A-Za-z_]\w*)[ \t]*=", text, re.MULTILINE):
        if match[1] in names:
            found[match[1]] = _Reader(text, match.end()).value()
    return found
