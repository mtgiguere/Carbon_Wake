"""The documentation must not go stale in the ways it already has (RIGOR rule 13).

By 2026-12-31 the docs said "we are here" in three places, named a map
library we never shipped, and gave a test count less than half the real one.
Facts that move belong where they are computed; these checks keep them out.

Written test-first per TDD_CONTRACT.md.
"""

import re
from pathlib import Path

import pytest

_REPO = Path(__file__).parents[2]
_DOCS = sorted([*_REPO.glob("*.md"), *(_REPO / "docs").glob("*.md")])
#: Living documents describe the project now. The others are dated records.
_LIVING = [_REPO / name for name in ("README.md", "CONTRIBUTING.md", "docs/ARCHITECTURE.md")]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", _LIVING, ids=lambda p: p.name)
@pytest.mark.parametrize(
    "stale",
    [r"we are here", r"\b\d{2,} tests\b", r"Mapbox GL", r"is loading", r"four gates"],
)
def test_living_documents_carry_nothing_that_goes_stale(path, stale):
    assert re.findall(stale, _text(path), re.IGNORECASE) == []


def test_every_decision_a_document_cites_exists():
    recorded = set(re.findall(r"^## .*(ADR-\d{4})", _text(_REPO / "docs" / "DECISIONS.md"), re.M))
    cited = {adr for path in _DOCS for adr in re.findall(r"ADR-\d{4}", _text(path))}
    cited |= {
        adr
        for path in (_REPO / "src").rglob("*.py")
        for adr in re.findall(r"ADR-\d{4}", _text(path))
    }
    assert cited <= recorded


def test_every_repository_file_a_document_names_exists():
    named = {
        name
        for path in _DOCS
        for name in re.findall(
            r"\b((?:docs|src|tests|tools)/[\w./-]+\.(?:md|py|js|html|sql|yml|toml))", _text(path)
        )
    }
    assert named
    assert [name for name in sorted(named) if not (_REPO / name).exists()] == []


def test_every_api_route_is_described_in_the_architecture():
    routes = re.findall(r'path\("(api/[^"]+)"', _text(_REPO / "src/carbon_atlas/web/urls.py"))
    architecture = _text(_REPO / "docs" / "ARCHITECTURE.md")
    readable = {re.sub(r"<(?:int:)?(\w+)>", r"<\1>", route) for route in routes}
    readable = {route.replace("<run_id>", "<id>") for route in readable}
    assert [route for route in sorted(readable) if f"/{route}" not in architecture] == []


@pytest.mark.parametrize("script", ["atlas.js", "cells.js", "tour.js"])
def test_every_top_level_script_function_says_what_it_is_for(script):
    """Ruff requires this of Python; nothing did of the page's scripts."""
    lines = _text(_REPO / "src/carbon_atlas/web/static" / script).splitlines()
    functions = [i for i, line in enumerate(lines) if re.match(r"  function \w+", line)]
    assert functions
    assert [lines[i].strip() for i in functions if not lines[i - 1].startswith("  //")] == []
