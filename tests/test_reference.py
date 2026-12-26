"""Tests of the solver's reference and of the typings, and of what their studies say of valplan."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STUDIES = ROOT / "docs" / "studies"


def _tool_module(name):
    """Return the module ``tools/<name>.py``, whose siblings import one another by name."""
    if str(ROOT / "tools") not in sys.path:
        sys.path.append(str(ROOT / "tools"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def reference():
    return _tool_module("reference")


@pytest.fixture(scope="module")
def typings():
    return _tool_module("typings")


def _rows(name):
    return json.loads((STUDIES / name).read_text(encoding="utf-8"))["rows"]


def _id(letter):
    return {"type": "string", "pattern": f"^{letter}_[0-9]+$"}


def _object(fields, required=None, **more):
    held = list(fields) if required is None else required
    return {"type": "object", "properties": fields, "required": held, **more}


def _tool(name, takes, gives):
    return {"name": name, "inputSchema": _object(takes), "outputSchema": gives}


def _best(reference, specs, inputs, goal):
    return reference.Facts(
        {"tools": specs}, {"name": "t", "inputs": _object(inputs), "goal": goal}
    ).best


class TestReference:
    LOOK = _tool("look", {"x": _id("a")}, _object({"v": {"enum": ["l", "r"]}}))
    LEFT = _tool("left", {"x": {"const": "l"}}, _object({"id": _id("g")}))
    RIGHT = _tool("right", {"x": {"const": "r"}}, _object({"id": _id("g")}))

    def test_a_program_for_every_answer_is_strong(self, reference):
        specs = [self.LOOK, self.LEFT, self.RIGHT]
        assert _best(reference, specs, {"s": _id("a")}, _id("g")) == "strong"

    def test_one_for_some_answers_is_weak(self, reference):
        assert _best(reference, [self.LOOK, self.LEFT], {"s": _id("a")}, _id("g")) == "weak"

    def test_a_goal_no_answer_reaches_has_none(self, reference):
        assert _best(reference, [self.LEFT, self.RIGHT], {"s": _id("a")}, _id("g")) == "none"

    def test_a_program_longer_than_a_planners_bound_counts(self, reference):
        specs = [
            _tool(f"s{i}", {"x": _id(f"k{i}")}, _object({"y": _id(f"k{i + 1}")})) for i in range(12)
        ]
        assert _best(reference, specs, {"s": _id("k0")}, _id("k12")) == "strong"
        listing = {"tools": specs}
        spec = {"name": "t", "inputs": _object({"s": _id("k0")}), "goal": _id("k12")}
        assert reference._found(listing, spec, 6) == "none"
        assert reference._found(listing, spec, 12) == "strong"

    @pytest.mark.parametrize(("keyword", "best"), [("anyOf", "strong"), (None, "weak")])
    def test_the_keys_a_result_may_lack_are_read_as_its_contract_relates_them(
        self, reference, keyword, best
    ):
        either = [{"required": ["one"]}, {"required": ["two"]}]
        gives = _object(
            {"one": _id("g"), "two": _id("g")}, [], **({} if keyword is None else {keyword: either})
        )
        assert (
            _best(reference, [_tool("get", {"x": _id("a")}, gives)], {"s": _id("a")}, _id("g"))
            == best
        )

    def test_a_record_beside_a_null_is_read_only_where_it_is_one(self, reference):
        home = {"anyOf": [_object({"id": _id("g")}), {"type": "null"}]}
        get = _tool("get", {"x": _id("a")}, _object({"home": home}))
        assert _best(reference, [get], {"s": _id("a")}, _id("g")) == "weak"

    def test_a_free_text_or_an_input_that_looks_like_the_goal_answers_nothing(self, reference):
        get = _tool("get", {"x": _id("a")}, _object({"note": {"type": "string"}}))
        inputs = {"s": _id("a"), "word": {"enum": ["done", "open"]}}
        assert _best(reference, [get], inputs, {"const": "done"}) == "none"


class TestTypings:
    def test_a_language_type_keeps_the_kind_and_the_literals_and_no_bound(self, typings):
        schema = _object(
            {
                "id": _id("a"),
                "n": {"type": "integer", "minimum": 3},
                "plan": {"enum": ["free", "pro"]},
                "ref": {"anyOf": [_id("b"), {"type": "null"}]},
            },
            ["id"],
        )
        assert typings.erased(schema) == _object(
            {
                "id": {"type": "string"},
                "n": {"type": "integer"},
                "plan": {"enum": ["free", "pro"]},
                "ref": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
            ["id"],
        )

    def test_a_name_is_one_for_one_schema(self, typings):
        read = typings.named(_object({"a": _id("a"), "b": _id("b"), "c": _id("a")}), {})
        fields = read["properties"]
        assert fields["a"] == fields["c"]
        assert fields["a"] != fields["b"]


class TestReferenceStudy:
    ROWS = _rows("reference.json")

    @pytest.mark.parametrize("row", ROWS, ids=[row["set"] for row in ROWS])
    def test_valplan_finds_every_strong_program_there_is_and_claims_no_other(self, row):
        assert row["best strong, valplan strong"] == row["best strong"]
        for best in ("weak", "none"):
            assert row[f"best {best}, valplan strong"] == 0
        assert row["best none, valplan none"] == row["best none"]

    @pytest.mark.parametrize("row", ROWS, ids=[row["set"] for row in ROWS])
    def test_no_cell_the_reference_reads_is_undecided(self, row):
        assert row["undecided cells"] == 0

    @pytest.mark.parametrize("row", ROWS, ids=[row["set"] for row in ROWS])
    def test_every_program_it_misses_lies_past_the_bound(self, row):
        assert row["missed at the bound, found at no depth tried"] == 0

    @pytest.mark.parametrize("row", ROWS, ids=[row["set"] for row in ROWS])
    def test_it_finds_as_many_as_valgebra_planning(self, row):
        for best in ("strong", "weak"):
            name = f"best {best}, {{}} {best}"
            assert row[name.format("valplan")] >= row[name.format("valgebra-planning")]


class TestTypingsStudy:
    ROWS = _rows("typings.json")

    def test_every_program_found_over_the_sets_is_sound_and_breaks_no_contract(self):
        for row in self.ROWS:
            if row["typing"] == "sets":
                assert row["sound"] == row["programs"]
                assert row["runs breaking a contract"] == 0

    def test_the_sets_give_the_most_sound_programs_and_runs(self):
        for name in {row["set"] for row in self.ROWS}:
            rows = {row["typing"]: row for row in self.ROWS if row["set"] == name}
            ours = rows.pop("sets")
            for count in ("sound", "strong and sound", "runs reaching the goal"):
                assert all(ours[count] > row[count] for row in rows.values())
