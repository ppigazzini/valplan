"""The pages quote the counts the study files hold, so a regenerated study fails a stale page."""

import importlib.util
import itertools
import json
import re
import tomllib
from pathlib import Path

import pytest

import valplan

ROOT = Path(__file__).resolve().parent.parent


def _page(name):
    """Return a page with every run of whitespace one space: wrapping is not content."""
    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


def _study(name):
    return json.loads((ROOT / "docs" / "studies" / name).read_text(encoding="utf-8"))


def _span(values):
    low, high = min(values), max(values)
    return f"{low}" if low == high else f"{low} to {high}"


class TestVersions:
    """One release is named in several files, and each names the same one."""

    def _project(self):
        return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    def test_the_package_and_the_citation_state_the_projects_version(self):
        version = self._project()["version"]
        assert valplan.__version__ == version
        assert f"\nversion: {version}\n" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")

    @pytest.mark.parametrize("name", ["valgebra", "valgebra-jsonschema", "valgebra-planning"])
    def test_the_citation_names_the_release_each_range_begins_at(self, name):
        (floor,) = [
            found[1]
            for dependency in self._project()["dependencies"]
            if (found := re.fullmatch(rf"{name}>=([0-9.]+),<[0-9.]+", dependency))
        ]
        citation = _page("CITATION.cff")
        assert f"title: {name} version: {floor} repository-code:" in citation


def _case_tool():
    spec = importlib.util.spec_from_file_location("case", ROOT / "tools" / "case.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestHelpdesk:
    def test_the_results_page_carries_every_task_row(self):
        study = _study("helpdesk.json")
        rows = _case_tool().table(study).splitlines()[2:]
        page = _page("docs/04-results.md")
        missing = [row for row in rows if row not in page]
        assert missing == []

    def test_the_spans_quoted_are_the_studys(self):
        tasks = _study("helpdesk.json")["tasks"]
        cells = _span([t["cells"] for t in tasks])
        predicates = _span([t["predicates"] for t in tasks])
        undecided = {t["undecided"] for t in tasks}
        page, readme = _page("docs/04-results.md"), _page("README.md")
        assert f"The predicates number {predicates} per task" in page
        assert f"the cells number {cells}" in page
        assert f"{cells} cells per task" in readme
        quoted = "none of them" if undecided == {0} else f"{_span(sorted(undecided))} of them"
        assert f"{quoted} undecided" in readme


class TestBenchmark:
    def test_the_results_page_carries_every_size_of_both_families(self):
        rows = _study("bench.json")["rows"]
        page = _page("docs/04-results.md")
        missing = []
        ordered = sorted(rows, key=lambda r: (r["family"], r["tools"]))
        for _, group in itertools.groupby(ordered, key=lambda r: (r["family"], r["tools"])):
            g = list(group)
            unproven = sorted({r["checks"] - r["proven"] for r in g})
            proven = "every check" if unproven == [0] else f"all but {_span(unproven)}"
            expanded = ", ".join(str(r["expanded"]) for r in sorted(g, key=lambda r: r["expanded"]))
            row = (
                f"| {g[0]['tools']} | {_span([r['predicates'] for r in g])} "
                f"| {_span([r['cells'] for r in g])} | {_span([r['undecided'] for r in g])} "
                f"| {sum(r['found'] for r in g)} of {len(g)} | {proven} | {expanded} |"
            )
            if row not in page:
                missing.append(row)
        assert missing == []


def test_the_program_verified_from_elsewhere_proves_every_check_but_its_stop():
    from valplan.contracts import task, tools  # noqa: PLC0415
    from valplan.program import from_json  # noqa: PLC0415
    from valplan.verify import verify  # noqa: PLC0415

    text = (ROOT / "docs" / "00-using.md").read_text(encoding="utf-8")
    block = text.split("## Verify a program from elsewhere")[1].split("```json")[1].split("```")[0]
    library = ROOT / "examples" / "helpdesk"
    lib = tools(json.loads((library / "tools.json").read_text(encoding="utf-8")))
    specs = json.loads((library / "tasks.json").read_text(encoding="utf-8"))["tasks"]
    escalate = task(next(s for s in specs if s["name"] == "escalate"))
    checks = verify(lib, escalate, from_json(json.loads(block)))
    assert [c.relation for c in checks if not c.holds] == ["uncovered"]


class TestRandomLibraries:
    ROWS = _study("random.json")["rows"]

    def _total(self, *counts):
        return sum(row[count] for row in self.ROWS for count in counts)

    def test_the_results_page_carries_every_familys_row(self):
        page = _page("docs/04-results.md")
        for row in self.ROWS:
            reached = [
                row[f"runs reaching the goal, {who}"] for who in ("valplan", "valgebra-planning")
            ]
            often = [row[f"reaches the goal {how} often"] for how in ("more", "as", "less")]
            assert f"| {row['family']} | {row['libraries']} | {row['none / none']} |" in page
            assert f"| {' | '.join(map(str, [*often, *reached, row['runs']]))} |" in page

    def test_the_totals_quoted_are_the_studys(self):
        stronger = self._total("weak / none", "strong / none", "strong / weak")
        found = self._total("libraries") - self._total("none / none")
        ours = self._total("runs reaching the goal, valplan")
        theirs = self._total("runs reaching the goal, valgebra-planning")
        page, readme = _page("docs/04-results.md"), _page("README.md")
        assert f"{stronger} of the {found} either planner finds" in page
        assert f"{ours} to {theirs} of {self._total('runs')}" in page
        more = self._total("reaches the goal more often")
        less = self._total("reaches the goal less often")
        assert f"On {less} libraries they reach it less often**, and on {more} more often" in page
        assert f"{self._total('libraries')} random libraries" in readme
        assert f"{ours} runs to {theirs} of {self._total('runs')}" in " ".join(readme.split())
        assert f"more often on {more} libraries and less often on {less}" in " ".join(
            readme.split()
        )


class TestReferenceAndTypings:
    REFERENCE = _study("reference.json")["rows"]
    TYPINGS = _study("typings.json")["rows"]

    def test_the_results_page_carries_what_each_planner_finds_of_what_there_is(self):
        page = _page("docs/04-results.md")
        for row in self.REFERENCE:
            for best in ("strong", "weak", "none"):
                found = [
                    row[f"best {best}, {who} {best}"] for who in ("valplan", "valgebra-planning")
                ]
                counts = " | ".join(map(str, [row[f"best {best}"], *found]))
                assert f"| {row['set']}, {row['tasks']} | {best} | {counts} |" in page

    def test_the_results_page_carries_every_typings_row(self):
        page = _page("docs/04-results.md")
        for row in self.TYPINGS:
            runs = [row[f"runs {how}"] for how in ("reaching the goal", "breaking a contract")]
            assert (
                f"| {row['set']}, {row['tasks']} | {row['typing']} | {row['programs']}"
                f" | {row['sound']} | {row['strong and sound']} of {row['called strong']}"
                f" | {row['links not proven']} of {row['links']}"
                f" | {runs[0]} | {runs[1]} | {row['runs']} |"
            ) in page

    def test_the_readme_quotes_both(self):
        readme = " ".join(_page("README.md").split())
        (drawn,) = (row for row in self.REFERENCE if row["set"] == "random libraries")
        ours, theirs = (drawn[f"best weak, {who} weak"] for who in ("valplan", "valgebra-planning"))
        assert f"{ours} of the random libraries' {drawn['best weak']} weak ones" in readme
        assert f"where valgebra-planning finds {theirs}" in readme
        (types,) = (
            row
            for row in self.TYPINGS
            if (row["set"], row["typing"]) == ("random libraries", "language types")
        )
        unsound = types["programs"] - types["sound"]
        assert f"finds {types['programs']} programs" in readme
        assert f"and {unsound} of them are unsound" in readme
