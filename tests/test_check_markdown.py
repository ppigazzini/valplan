"""Tests of the Markdown checker: what a page may not hold, and what it may."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def checker(monkeypatch):
    """Return the checker, run from the root of the tree as its command is."""
    path = ROOT / "tools" / "check_markdown.py"
    spec = importlib.util.spec_from_file_location("check_markdown", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(ROOT)
    return module


@pytest.fixture
def problems(checker, tmp_path):
    """Return a reader of what the checker finds in a page of the text given."""

    def found(text):
        page = tmp_path / "page.md"
        page.write_text(text, encoding="utf-8")
        return checker.check(page)

    return found


class TestPages:
    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            ("The driver is `tools/absent.py`.", "names a file the tree lacks -> tools/absent.py"),
            ("See `docs/absent/`.", "names a file the tree lacks -> docs/absent/"),
            ("See [it](absent.md).", "dead link -> absent.md"),
            ("The search previously stopped.", "a word of history -> previously"),
        ],
    )
    def test_a_page_out_of_step_with_the_tree_is_refused(self, problems, text, problem):
        (found,) = problems(text)
        assert found.endswith(problem)

    @pytest.mark.parametrize(
        "text",
        [
            "The driver is `tools/bench.py`, over `examples/helpdesk/`.",
            "A library is an MCP `tools/list` result.",
            "It is [`docs/absent.md`](https://example.org/docs/absent.md) of another tree.",
            "The word `previously` is quoted.",
        ],
    )
    def test_a_file_of_the_tree_a_method_and_another_trees_page_are_named(self, problems, text):
        assert problems(text) == []

    def test_every_page_of_the_tree_passes(self, checker):
        assert checker.main([]) == 0
