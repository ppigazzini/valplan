"""Tests of what a tool reported: the values its schema lists, and the keys its result may lack."""

import json
from pathlib import Path
from typing import ClassVar

import pytest

from valplan.contracts import task, tools
from valplan.program import (
    Among,
    Call,
    Has,
    Return,
    ShapeError,
    Stop,
    Test,
    calls,
    from_json,
    prune,
    render,
    sink,
    stops,
    to_json,
)
from valplan.run import ContractError, run
from valplan.synth import Planner, gaps, witnesses
from valplan.verify import block, verify

STUDIES = Path(__file__).parent.parent / "docs" / "studies"


def _id(letter):
    return {"type": "string", "pattern": f"^{letter}_[0-9]+$"}


def _object(fields, required=None, **more):
    held = list(fields) if required is None else required
    return {"type": "object", "properties": fields, "required": held, **more}


def _tool(name, takes, gives):
    gives = gives if "type" in gives else _object(gives)
    return {"name": name, "inputSchema": _object(takes), "outputSchema": gives}


def _read(specs, inputs, goal):
    return tools({"tools": specs}), task({"name": "t", "inputs": _object(inputs), "goal": goal})


def _planned(specs, inputs, goal, depth=5):
    """Return the planner, its program, and the program's text, each link of it proven."""
    lib, goal_task = _read(specs, inputs, goal)
    planner = Planner(lib, goal_task, witnesses(lib, goal_task))
    program = planner.plan(depth, weak=True)
    assert program is not None
    relations = {c.relation for c in verify(lib, goal_task, program)}
    assert relations <= {"subset", "uncovered"}
    return planner, program, render(program)


GET = {"id": _id("a")}
START = {"start": _id("a")}


class TestLanguage:
    PROGRAM = (
        Call("c1", "get", (("id", "start"),)),
        Test(
            "c1.$",
            Has("note"),
            (Return("c1.note"),),
            (
                Test(
                    "c1.home",
                    Among((None,), outside=True),
                    (Return("c1.home.zip"),),
                    (Test("c1.v", Among(("x", 1)), (Return("c1.v"),), (Stop("c1.v"),)),),
                ),
            ),
        ),
    )

    def test_each_test_round_trips_through_json(self):
        steps = json.loads(json.dumps(to_json(self.PROGRAM)))
        assert from_json(steps) == self.PROGRAM
        assert steps[1]["has"] == "note"
        assert steps[1]["else"][0]["not in"] == [None]
        assert steps[1]["else"][0]["else"][0]["in"] == ["x", 1]

    def test_each_test_reads_as_python_writes_it(self):
        text = render(self.PROGRAM)
        assert "if 'note' in c1.$:" in text
        assert "if c1.home not in (None,):" in text
        assert "if c1.v in ('x', 1):" in text

    @pytest.mark.parametrize(
        "asked",
        [
            {},
            {"in": []},
            {"in": 3},
            {"has": 3},
            {"has": ["k"]},
            {"not in": "t.arg"},
            {"in": ["x"], "has": "k"},
        ],
    )
    def test_a_test_that_names_no_one_set_is_refused(self, asked):
        step = {"if": "v", **asked, "then": [{"return": "v"}], "else": [{"stop": "v"}]}
        with pytest.raises(ShapeError, match="unknown step"):
            from_json([step])

    def test_a_call_whose_key_alone_is_tested_is_kept_and_follows_its_new_label(self):
        program = (
            Call("c1", "unused", ()),
            Call("c2", "get", ()),
            Test("c2.$", Has("k"), (Return("c2.k"),), (Stop("c2.$"),)),
        )
        found = sink(prune(program))
        assert calls(found) == 1
        assert found[-1] == Test("c1.$", Has("k"), (Return("c1.k"),), (Stop("c1.$"),))


class TestListedValues:
    def test_a_result_is_returned_where_its_own_list_tells_it_lies_in_the_goal(self):
        get = _tool("get", GET, {"state": {"enum": ["open", "done", "lost"]}})
        planner, program, text = _planned([get], START, {"enum": ["done", "lost", "sent"]})
        assert "if c1.state in ('done', 'lost'):\n    return c1.state" in text
        assert [g.describe() for g in gaps(planner, program)] == ["c1.state in {'open'}"]

    def test_an_identifier_beside_a_null_is_returned_where_it_is_none(self):
        get = _tool("get", GET, {"ref": {"anyOf": [_id("b"), {"type": "null"}]}})
        _, _, text = _planned([get], START, _id("b"))
        assert "if c1.ref not in (None,):\n    return c1.ref" in text

    def test_a_free_text_beside_a_listed_word_is_no_answer(self):
        # A text spelled `done` was not reported as one: the tool's schema lists no such value.
        get = _tool("get", GET, {"state": {"type": "string"}})
        lib, goal_task = _read([get], START, {"const": "done"})
        assert Planner(lib, goal_task).plan(5, weak=True) is None

    def test_a_task_input_is_never_tested_into_the_goal(self):
        lib, goal_task = _read([], {"v": {"enum": ["good", "bad"]}}, {"const": "good"})
        assert Planner(lib, goal_task).plan(5, weak=True) is None

    def test_a_program_goes_on_where_the_test_fails(self):
        specs = [
            _tool("get", GET, {"state": {"enum": ["open", "done"]}}),
            _tool("close", {"state": {"const": "open"}}, {"state": {"const": "done"}}),
        ]
        planner, _, text = _planned(specs, START, {"const": "done"})
        assert not planner.weak
        assert text.count("return") == 2


class TestKeys:
    def test_a_field_a_result_may_lack_is_read_past_a_test_of_its_key(self):
        gives = _object({"ref": _id("b"), "v": {"type": "null"}}, ["v"])
        planner, program, text = _planned([_tool("get", GET, gives)], START, _id("b"))
        assert text == (
            "c1 = get(id=start)\n"
            "if 'ref' in c1.$:\n"
            "    return c1.ref\n"
            "else:\n"
            "    stop  # c1.$ is not covered by this program"
        )
        assert [g.describe() for g in gaps(planner, program)] == ["c1.$ lacking 'ref'"]

    def test_a_key_below_one_that_may_be_lacking_is_tested_past_it(self):
        inner = _object({"ref": _id("b")}, [])
        _, _, text = _planned([_tool("get", GET, _object({"in": inner}, []))], START, _id("b"))
        assert "if 'in' in c1.$:\n    if 'ref' in c1.in:\n        return c1.in.ref" in text

    def test_a_record_or_null_is_read_past_a_test_that_it_is_none(self):
        home = {"anyOf": [_object({"ref": _id("b")}), {"type": "null"}]}
        planner, program, text = _planned([_tool("get", GET, {"home": home})], START, _id("b"))
        assert "if c1.home not in (None,):\n    return c1.home.ref" in text
        assert [g.describe() for g in gaps(planner, program)] == ["c1.home in {None}"]

    @pytest.mark.parametrize("keyword", ["anyOf", "oneOf"])
    def test_the_absence_of_one_related_key_shows_the_other_and_the_program_is_strong(
        self, keyword
    ):
        gives = _object({"one": _id("b"), "two": _id("c")}, [])
        gives[keyword] = [{"required": ["one"]}, {"required": ["two"]}]
        goal = {"anyOf": [_id("b"), _id("c")]}
        planner, program, _ = _planned([_tool("get", GET, gives)], START, goal)
        assert not planner.weak
        assert stops(program) == 0

    def test_a_key_no_result_can_carry_is_never_tested(self):
        gives = _object({"ref": _id("b"), "v": _id("c")}, ["v"], **{"not": {"required": ["ref"]}})
        lib, goal_task = _read([_tool("get", GET, gives)], START, _id("b"))
        assert Planner(lib, goal_task).plan(5, weak=True) is None

    def test_a_key_whose_values_are_none_shows_nothing(self):
        # Two multiples of 10 bound the range, so no integer lies in it.
        none = {"type": "integer", "minimum": 11, "maximum": 19, "multipleOf": 10}
        get = _tool("get", GET, _object({"n": none, "v": _id("c")}, ["v"]))
        lib, goal_task = _read([get], START, {"type": "integer"})
        assert Planner(lib, goal_task).plan(5, weak=True) is None

    def test_a_call_is_not_repeated_with_the_same_arguments(self):
        # A read asked again what it answered: a program would hope for another answer.
        get = _tool("get", GET, {"state": {"enum": ["open", "done"]}})
        _, program, _ = _planned([get], START, {"const": "done"})
        assert calls(program) == 1


class TestWeakChoice:
    PICK: ClassVar = {"p": {"enum": ["a", "b", "c", "d"]}}

    def test_of_programs_as_shallow_the_one_covering_more_values_is_taken(self):
        # Two steps hold one test and one call, and `first` is named first.
        specs = [
            _tool("first", {"x": {"enum": ["a"]}}, {"id": _id("c")}),
            _tool("second", {"x": {"enum": ["b", "c"]}}, {"id": _id("c")}),
        ]
        planner, program, text = _planned(specs, self.PICK, _id("c"), depth=2)
        assert text.startswith("if p in second.x:")
        assert [g.describe() for g in gaps(planner, program)] == ["p in {'a', 'd'}"]

    def test_programs_covering_as_many_values_keep_the_tools_order(self):
        specs = [
            _tool("first", {"x": {"enum": ["a"]}}, {"id": _id("c")}),
            _tool("second", {"x": {"enum": ["b"]}}, {"id": _id("c")}),
        ]
        _, _, text = _planned(specs, self.PICK, _id("c"), depth=2)
        assert text.startswith("if p in first.x:")

    def test_a_stop_before_any_call_goes_on_past_a_test_of_two_inputs(self):
        # `join` takes what `get` gives past a test of the other input.
        specs = [
            _tool("fast", {"x": {"enum": ["a"]}}, {"id": _id("c")}),
            _tool("get", {"x": _id("q")}, {"id": _id("m")}),
            _tool("join", {"x": {"enum": ["b"]}, "y": _id("m")}, {"id": _id("c")}),
        ]
        inputs = {**self.PICK, "s": {"anyOf": [_id("q"), {"type": "null"}]}}
        _, _, text = _planned(specs, inputs, _id("c"))
        assert "if p in fast.x:" in text
        assert "if s in get.x:" in text
        assert "join(x=p, y=" in text


class TestLooseTests:
    def test_a_test_for_one_tool_may_put_a_value_inside_two_arguments_of_another(self):
        # `pair` takes the value in two arguments, each of which only overlaps it, and `name`'s
        # argument is their meet: one test puts it in both, where two leave no step to return.
        def words(*listed):
            return {"enum": list(listed)}

        specs = [
            _tool("pair", {"x": words("a", "b"), "y": words("b", "c")}, {"id": _id("c")}),
            _tool("name", {"x": words("b")}, {"n": _id("d")}),
        ]
        inputs = {"v": words("a", "b", "c")}
        lib, goal_task = _read(specs, inputs, _id("c"))
        program = Planner(lib, goal_task).plan(3, weak=True)
        assert program is not None
        assert "pair(x=v, y=v)" in render(program)

    def test_a_stop_is_not_filled_by_a_free_text_that_looks_like_the_argument(self):
        inputs = {"start": _id("a"), "subject": {"type": "string"}}
        specs = [
            _tool("get", GET, {"tier": {"enum": ["free", "paid"]}}),
            _tool("open", {"tier": {"const": "paid"}}, {"id": _id("c")}),
        ]
        _, program, text = _planned(specs, inputs, _id("c"))
        assert stops(program) == 1
        assert "subject in" not in text


class TestVerify:
    GIVES = _object({"ref": _id("b"), "v": {"enum": ["x", "y"]}}, ["v"])

    def _checks(self, *steps):
        lib, goal_task = _read([_tool("get", GET, self.GIVES)], START, _id("b"))
        return verify(lib, goal_task, (Call("c1", "get", (("id", "start"),)), *steps))

    def test_a_field_read_with_no_test_of_its_key_is_refuted(self):
        relations = [c.relation for c in self._checks(Return("c1.ref"))]
        assert "not_subset" in relations

    def test_the_same_field_past_the_test_is_proven(self):
        test = Test("c1.$", Has("ref"), (Return("c1.ref"),), (Stop("c1.$"),))
        assert {c.relation for c in self._checks(test)} == {"subset", "uncovered"}

    def test_a_key_holding_a_dot_is_read_as_one_key(self):
        gives = _object({"a.b": _id("b")})
        lib, goal_task = _read([_tool("get", GET, gives)], START, _id("b"))
        program = (Call("c1", "get", (("id", "start"),)), Return("c1.a.b"))
        assert {c.relation for c in verify(lib, goal_task, program)} == {"subset"}

    def test_a_program_naming_what_it_lacks_has_no_block(self):
        lib, goal_task = _read([], START, _id("b"))
        with pytest.raises(ShapeError, match="nope is bound"):
            block(lib, goal_task, (Return("nope"),))


class TestRun:
    GIVES = _object(
        {
            "ref": _id("b"),
            "n": {"enum": [1, 2]},
            "home": {"anyOf": [_object({}), {"type": "null"}]},
        },
        ["n", "home"],
    )

    def _run(self, program, result):
        lib, goal_task = _read([_tool("get", GET, self.GIVES)], START, True)
        steps = (Call("c1", "get", (("id", "start"),)), *program)
        return run(lib, goal_task, steps, {"start": "a_1"}, {"get": lambda _: result})

    def test_a_key_test_reads_whether_the_result_carries_it(self):
        program = (Test("c1.$", Has("ref"), (Return("c1.ref"),), (Return("c1.n"),)),)
        assert self._run(program, {"ref": "b_1", "n": 1, "home": None}) == "b_1"
        assert self._run(program, {"n": 1, "home": None}) == 1

    def test_listed_values_are_read_as_an_enum_reads_them(self):
        # JSON writes one number 1 and 1.0, and `true` is no number.
        program = (Test("c1.n", Among((1.0,)), (Return("start"),), (Return("c1.n"),)),)
        assert self._run(program, {"n": 1, "home": None}) == "a_1"
        assert self._run(program, {"n": 2, "home": None}) == 2
        negated = (
            Test("c1.home", Among((None,), outside=True), (Return("c1.home"),), (Stop("c1.home"),)),
        )
        assert self._run(negated, {"n": 1, "home": {}}) == {}
        with pytest.raises(ContractError, match="no contract covers"):
            self._run(negated, {"n": 1, "home": None})

    def test_a_field_the_result_lacks_is_refused_by_name(self):
        with pytest.raises(ContractError, match=r"c1\.ref is read, and the result lacks it"):
            self._run((Return("c1.ref"),), {"n": 1, "home": None})


class TestRandomStudy:
    """On every random library of the study valplan finds as strong a program, each link proven."""

    ROWS = json.loads((STUDIES / "random.json").read_text(encoding="utf-8"))["rows"]

    @pytest.mark.parametrize("row", ROWS, ids=[row["family"] for row in ROWS])
    @pytest.mark.parametrize(
        "count",
        [
            "none / weak",
            "none / strong",
            "weak / strong",
            "links not proven, valplan",
            "runs refused",
        ],
    )
    def test_no_library_counts_against_it(self, row, count):
        assert row[count] == 0

    @pytest.mark.parametrize("row", ROWS, ids=[row["family"] for row in ROWS])
    def test_its_programs_reach_the_goal_in_more_runs(self, row):
        ours, theirs = (
            row[f"runs reaching the goal, {who}"] for who in ("valplan", "valgebra-planning")
        )
        assert ours > theirs
        assert row["reaches the goal more often"] > row["reaches the goal less often"]
