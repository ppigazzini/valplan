"""The tools a program can use, the bound on its steps, and the calls guarded by several tests."""

import json
import math
from pathlib import Path

import pytest

from valplan.contracts import task as read_task
from valplan.contracts import tools as read_tools
from valplan.program import Return, render
from valplan.reach import Steps, relevant
from valplan.synth import Planner, cut, witnesses
from valplan.verify import verify

STUDIES = Path(__file__).parent.parent / "docs" / "studies"


def _id(prefix):
    return {"type": "string", "pattern": f"^{prefix}_[0-9]+$"}


def _record(properties, required=None):
    names = list(properties) if required is None else required
    return {"type": "object", "properties": properties, "required": names}


def _tool(name, args, results, required=None):
    return {
        "name": name,
        "inputSchema": _record(args, required),
        "outputSchema": _record(results),
    }


def _read(specs, inputs, goal):
    lib = read_tools({"tools": specs})
    return lib, read_task({"name": "t", "inputs": _record(inputs), "goal": goal})


def _planned(specs, inputs, goal, depth=6, *, weak=True):
    lib, task = _read(specs, inputs, goal)
    planner = Planner(lib, task, witnesses(lib, task))
    program = planner.plan(depth, weak=weak)
    if program is not None:
        assert all(c.holds or c.relation == "uncovered" for c in verify(lib, task, program))
    return planner, program


class TestRelevance:
    CHAIN = (
        _tool("one", {"id": _id("a")}, {"id": _id("b")}),
        _tool("two", {"id": _id("b")}, {"id": _id("c")}),
    )

    def _names(self, *more):
        lib, task = _read([*self.CHAIN, *more], {"start": _id("a")}, _id("c"))
        return {t.name for t in relevant(lib, task)}

    def test_a_tool_no_held_value_can_call_is_left_out(self):
        assert self._names(_tool("stray", {"id": _id("z")}, {"id": _id("c")})) == {"one", "two"}

    def test_a_tool_whose_results_nothing_reads_is_left_out(self):
        assert self._names(_tool("dead", {"id": _id("a")}, {"id": _id("z")})) == {"one", "two"}

    def test_a_tool_feeding_only_an_uncallable_one_is_left_out(self):
        feeder = _tool("feeder", {"id": _id("a")}, {"id": _id("y")})
        blocked = _tool("blocked", {"id": _id("y"), "key": _id("z")}, {"id": _id("c")})
        assert self._names(feeder, blocked) == {"one", "two"}

    def test_a_tool_feeding_only_an_optional_argument_is_left_out(self):
        # A program binds the required arguments, so nothing reads the note.
        noter = _tool("noter", {"id": _id("a")}, {"note": _id("y")})
        noted = _tool("noted", {"id": _id("b"), "note": _id("y")}, {"id": _id("c")}, ["id"])
        assert self._names(noter, noted) == {"one", "two", "noted"}

    def test_the_cells_of_a_library_do_not_grow_with_tools_no_program_calls(self):
        strays = [_tool(f"s{i}", {"id": _id(f"p{i}")}, {"id": _id(f"q{i}")}) for i in range(20)]
        few, _ = _planned(list(self.CHAIN), {"start": _id("a")}, _id("c"))
        many, program = _planned([*self.CHAIN, *strays], {"start": _id("a")}, _id("c"))
        assert many.abstraction.counts() == few.abstraction.counts()
        assert render(program).endswith("return c2.id")

    def test_a_slot_nothing_reads_is_cut_by_no_predicate(self):
        lib, task = _read(
            [_tool("one", {"id": _id("a")}, {"id": _id("c"), "extra": _id("z")})],
            {"start": _id("a")},
            _id("c"),
        )
        extra = next(r for r in lib[0].results if r.name == "extra")
        assert extra.schema not in cut(lib, task)

    def test_a_task_no_tool_answers_is_searched_in_no_state(self):
        planner, program = _planned(
            [_tool("dead", {"id": _id("a")}, {"id": _id("z")})], {"start": _id("a")}, _id("c")
        )
        assert program is None
        assert planner.expanded == 0


class TestStepBound:
    A, B, C = frozenset({1}), frozenset({2}), frozenset({3, 4})
    #: One tool from a to b, and one from b to a value that only meets c.
    TOOLS = (([A], [(B, True)], []), ([B], [(frozenset({4, 5}), True)], []))

    def test_the_fewest_calls_and_tests_are_counted(self):
        steps = Steps(self.C, self.TOOLS)
        assert steps.least([(self.C, True)]) == 0
        assert steps.least([(self.B, True)]) == 2  # the call, then a test of its result
        assert steps.least([(self.A, True)]) == 3
        assert steps.least([(frozenset({9}), True)]) == math.inf

    def test_a_value_a_program_may_not_return_is_no_return(self):
        assert Steps(self.C, self.TOOLS).least([(self.C, False)]) == math.inf

    def test_a_chain_with_no_test_is_searched_in_one_state_a_call(self):
        rows = json.loads((STUDIES / "planners.json").read_text(encoding="utf-8"))["rows"]
        chain = [r for r in rows if "chain" in r["library"] and r["planner"] == "valplan"]
        assert {r["expanded"] for r in chain} == {4}


class TestGuardedCalls:
    FIND = _tool(
        "find",
        {"id": _id("a")},
        {
            "state": {"enum": ["in", "out", "lost"]},
            "grams": {"type": "integer", "minimum": 1, "maximum": 30},
        },
    )

    @staticmethod
    def _book(name, low, high):
        grams = {"type": "integer", "minimum": low, "maximum": high}
        return _tool(name, {"state": {"const": "in"}, "grams": grams}, {"id": _id("c")})

    def test_a_call_two_of_whose_arguments_are_only_overlapped_is_guarded_by_two_tests(self):
        planner, program = _planned(
            [self.FIND, self._book("light", 1, 20), self._book("heavy", 21, 30)],
            {"start": _id("a")},
            _id("c"),
        )
        assert planner.weak
        assert render(program) == (
            "c1 = find(id=start)\n"
            "if c1.state in heavy.state:\n"
            "    if c1.grams in heavy.grams:\n"
            "        c2 = heavy(state=c1.state, grams=c1.grams)\n"
            "        return c2.id\n"
            "    else:\n"
            "        c2 = light(state=c1.state, grams=c1.grams)\n"
            "        return c2.id\n"
            "else:\n"
            "    stop  # c1.state is not covered by this program"
        )

    def test_one_variable_two_arguments_overlap_is_tested_for_each(self):
        listed = {"enum": ["a", "b", "c"]}
        both = _tool(
            "both", {"x": {"enum": ["a", "b"]}, "y": {"enum": ["b", "c"]}}, {"id": _id("c")}
        )
        _, program = _planned(
            [_tool("get", {"id": _id("a")}, {"v": listed}), both], {"start": _id("a")}, _id("c")
        )
        assert "both(x=c1.v, y=c1.v)" in render(program)


class TestReturns:
    """A value a test puts inside the goal is returned only where its tool lists it."""

    def _else(self, out):
        """Plan past a tool returning ``out``, whose one test leaves the goal's values outside."""
        specs = [
            _tool("get", {"id": _id("a")}, {"v": out}),
            _tool("fix", {"v": {"const": "bad"}}, {"id": {"const": "good"}}),
        ]
        return _planned(specs, {"start": _id("a")}, {"enum": ["good", "bad2"]})

    def test_a_listed_result_past_a_test_is_returned(self):
        planner, program = self._else({"enum": ["good", "bad"]})
        assert not planner.weak
        assert "if c1.v in ('good',):\n    return c1.v\n" in render(program)

    def test_a_task_input_past_a_test_is_not_returned(self):
        fix = _tool("fix", {"v": {"const": "bad"}}, {"id": {"const": "good"}})
        planner, program = _planned([fix], {"v": {"enum": ["good", "bad"]}}, {"const": "good"})
        assert planner.weak
        assert "return v" not in render(program)

    def test_an_input_inside_the_goal_is_returned(self):
        _, program = _planned([], {"v": {"const": "good"}}, {"enum": ["good", "bad"]})
        assert program == (Return("v"),)


class TestPlannersStudy:
    """valplan's planner rests on valgebra-planning's contracts, and is no weaker on any task."""

    ROWS = json.loads((STUDIES / "planners.json").read_text(encoding="utf-8"))["rows"]
    RANK = ("none", "weak", "strong")

    def _pairs(self):
        found = {}
        for row in self.ROWS:
            found.setdefault((row["library"], row["task"]), {})[row["planner"]] = row
        return {task: (rows["valplan"], rows["valgebra-planning"]) for task, rows in found.items()}

    def test_every_task_gets_as_strong_a_program(self):
        weaker = [
            task
            for task, (ours, theirs) in self._pairs().items()
            if self.RANK.index(ours["program"]) < self.RANK.index(theirs["program"])
        ]
        assert weaker == []

    @pytest.mark.parametrize("count", ["stops", "cells", "undecided cells", "expanded"])
    def test_no_task_takes_more(self, count):
        more = [
            task for task, (ours, theirs) in self._pairs().items() if ours[count] > theirs[count]
        ]
        assert more == []

    def test_every_link_of_every_program_is_proven(self):
        assert all(row["proven"] == row["links"] for row in self.ROWS)
