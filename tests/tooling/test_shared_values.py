"""Every copy of a value that two or more files write out is the same.

Some values have to be restated: one copy lives where the other cannot import it (a JSON Schema, a workflow, a shell
script, a Meson file), or nothing wires the import up. A test that pins each copy to its own literal list stays green
while the copies drift apart, because nothing compares them with each other. The catalog taxonomy is the case that
prompted this file (#543): `catalog.schema.json` and `dailies.core.models` each list the category, difficulty and status
ids, and `from_id` maps an id the app lacks to a fallback, so a schema-only addition files every game that uses it under
the fallback (Trivia, Medium, Broken) and fails nothing else.

A new shared value is a row in `SHARED_VALUES`: its name and one extractor per file that holds a copy. An extractor
reads its copy or fails naming the place it no longer finds, so a copy that moves fails here instead of dropping out of
the check. Add an extractor kind (a regex for a file Python cannot parse, say) when a row needs one; it must fail unless
its pattern matches exactly once.
"""

import importlib.util
import json
import re
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from enum import Enum
from pathlib import Path
from types import ModuleType

import pytest

from dailies.core import cache, web
from dailies.core.models import Category, Difficulty, Status

ROOT = Path(__file__).resolve().parents[2]
CATALOG_SCHEMA = ROOT / "data" / "v1" / "schema" / "catalog.schema.json"
CHECK_PAGES = ROOT / "scripts" / "check_pages.py"
HTTP_STATUSES = range(100, 600)


@dataclass(frozen=True)
class Copy:
    """One file's copy of a shared value: where it is, for the failure message, and how to read it."""

    where: str
    read: Callable[[], tuple[str, ...]]


def enum_values(enum: type[Enum]) -> Copy:
    """The values of a Python enum's members, in definition order."""
    return Copy(f"{enum.__module__}.{enum.__qualname__}", lambda: tuple(member.value for member in enum))


def json_node(path: Path, *keys: str) -> object:
    """The node at `keys` in the JSON file `path`; fails naming the first key it no longer finds."""
    node = json.loads(path.read_text(encoding="utf-8"))
    for depth, key in enumerate(keys):
        if not isinstance(node, dict) or key not in node:
            pytest.fail(f"{path.relative_to(ROOT)} no longer has {'/'.join(keys[: depth + 1])}")
        node = node[key]
    return node


def json_list(path: Path, *keys: str) -> Copy:
    """The list at `keys` in the JSON file `path`."""
    where = f"{path.relative_to(ROOT)} {'/'.join(keys)}"

    def read() -> tuple[str, ...]:
        node = json_node(path, *keys)
        if not isinstance(node, list):
            pytest.fail(f"{where} is no longer a list")
        return tuple(node)

    return Copy(where, read)


def json_anchored_pattern(path: Path, *keys: str) -> Copy:
    """The regex at `keys` in the JSON file `path`, without the `^` and `$` a whole-string JSON Schema pattern needs."""
    where = f"{path.relative_to(ROOT)} {'/'.join(keys)}"

    def read() -> tuple[str, ...]:
        node = json_node(path, *keys)
        if not isinstance(node, str) or not (node.startswith("^") and node.endswith("$")):
            pytest.fail(f"{where} is no longer a pattern anchored with ^ and $")
        return (node[1:-1],)

    return Copy(where, read)


def compiled_pattern(module: ModuleType, name: str) -> Copy:
    """The source of the compiled regex `name` in `module`, which the module matches with `fullmatch`."""
    where = f"{module.__name__}.{name}"

    def read() -> tuple[str, ...]:
        pattern = getattr(module, name, None)
        if not isinstance(pattern, re.Pattern):
            pytest.fail(f"{where} is no longer a compiled regex")
        return (pattern.pattern,)

    return Copy(where, read)


def catalog_enum(field: str) -> Copy:
    """The `enum` of a game field in the catalog schema."""
    return json_list(CATALOG_SCHEMA, "$defs", "game", "properties", field, "enum")


def load_script(path: Path) -> ModuleType:
    """A script under scripts/, which runs with `python3 -I` and so cannot be imported as a package module."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def statuses_where(where: str, holds: Callable[[], Callable[[int], bool]]) -> Copy:
    """The HTTP status codes, 100 to 599, for which the predicate that `holds()` returns is true."""

    def read() -> tuple[str, ...]:
        predicate = holds()
        return tuple(str(code) for code in HTTP_STATUSES if predicate(code))

    return Copy(where, read)


def check_pages_transient() -> Callable[[int], bool]:
    """Whether check_pages.py retries a request that Pages answers with a given status code."""
    script = load_script(CHECK_PAGES)

    def transient(code: int) -> bool:
        error = urllib.error.HTTPError(CHECK_PAGES.name, code, "status", Message(), None)
        return script.transient(error)

    return transient


SHARED_VALUES: dict[str, tuple[Copy, ...]] = {
    "catalog category ids, in sidebar order": (enum_values(Category), catalog_enum("category")),
    "catalog difficulty ids, easiest first": (enum_values(Difficulty), catalog_enum("difficulty")),
    "catalog status ids": (enum_values(Status), catalog_enum("status")),
    "catalog game id pattern": (
        json_anchored_pattern(CATALOG_SCHEMA, "$defs", "game", "properties", "id", "pattern"),
        compiled_pattern(web, "_GAME_ID"),
    ),
    "HTTP statuses that fail over to the next data URL": (
        statuses_where("dailies.core.cache.fails_over", lambda: cache.fails_over),
        statuses_where("scripts/check_pages.py transient", check_pages_transient),
    ),
}


@pytest.mark.parametrize("copies", SHARED_VALUES.values(), ids=SHARED_VALUES.keys())
def test_every_copy_of_a_shared_value_is_the_same(copies: tuple[Copy, ...]) -> None:
    assert len(copies) >= 2, "a shared value needs at least two copies to compare"
    first, *others = copies
    expected = first.read()
    for other in others:
        assert other.read() == expected, f"{other.where} differs from {first.where}"
