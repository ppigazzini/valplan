"""Decide with an answer set solver which tasks have a program, and count those each planner finds.

    uv run python tools/reference.py
    uv run python tools/reference.py --json docs/studies/reference.json
    uv run python tools/reference.py --check docs/studies/reference.json

The planners search to a depth, so a failure of theirs certifies nothing. Here `clingo` (Gebser,
Kaminski, Kaufmann and Schaub 2019) decides the same question with no bound on a program's length,
over valplan's cells of every tool of the library, those its planner leaves out included.

A call takes no value away, and one made again is asked what it answered. So a strong program
exists exactly where no choice of one answer for each tool keeps the goal out of reach: against
such a choice every program fails, and where there is none, the program that calls each tool it can,
until no other can be called, holds an answer to the goal on every path. The solver is asked for
such a choice. A weak program exists where some choice puts the goal in reach.

An answer is what a program can observe of a result: which of the keys it may lack it carries, as
its contract relates them, and in which part each field lies, the parts told apart by the
arguments' sets and by the values the field's own schema lists. A field answers the task as in
valplan's planner: where its whole set lies in the goal, or a listed value tells that it does.

A miss of valplan's is planned again to depth 7, 9, 11 and 13, which says whether the bound was why.
The tasks are the 35 of `tools/planners.py`, whose study holds what each planner finds to depth 6,
and the 2100 libraries of `tools/random_libraries.py`, planned here to depth 5. The counts are the
same for every ``--jobs``.
"""

import argparse
import itertools
import json
import os
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

import clingo
import planners
import typings
from valgebra_planning.contracts import read_contract
from valgebra_planning.contracts import read_task as planning_task
from valgebra_planning.planner import plan

from valplan.contracts import Tool
from valplan.contracts import task as read_task
from valplan.contracts import tools as read_tools
from valplan.program import Among
from valplan.synth import Planner, Var, witnesses

type Schema = dict[str, Any]

FORMAT = 1
#: The depths a miss of valplan's is planned again to, in turn until it finds the best kind.
DEEPER = (7, 9, 11, 13)
#: The study holding what each planner finds on the tasks of `tools/planners.py`.
PUBLISHED = planners.ROOT / "docs" / "studies" / "planners.json"
KINDS = ("strong", "weak", "none")

#: The library as rules. A source is a tool or, called before any other, the task's inputs.
RULES = """
1 { shape(S, P) : shapes(S, P) } 1 :- source(S).
1 { part(S, F, C) : parts(S, F, C) } 1 :- shape(S, P), shows(S, P, F).
:- shape(S, P), record(S, P, F), part(S, F, C), not object(S, F, C).
:- shape(S, P), listed(S, P, F), part(S, F, C), object(S, F, C).
held(S, F, C) :- called(S), part(S, F, C).
fed(S, A) :- held(T, F, C), fits(S, A, T, F, C).
called(S) :- source(S), fed(S, A) : needs(S, A).
reached :- held(S, F, C), answers(S, F, C).
"""


class Facts:
    """The facts of a library and a task: what a tool may answer, and what an argument takes."""

    def __init__(self, listing: Schema, spec: Schema) -> None:
        tools, task = read_tools(listing), read_task(spec)
        # Cut every tool: whether the planner's own choice of tools loses a program is asked too.
        with patch("valplan.synth.relevant", lambda tools, _task: tools):
            self.planner = Planner(tools, task, witnesses(tools, task))
        self.lines: list[str] = []
        self.arguments = [
            (at, place, self._cells(slot))
            for at, tool in enumerate(self.planner.tools, 1)
            for place, slot in enumerate(tool.args)
        ]
        self.lines += [f"needs({at}, {place})." for at, place, _ in self.arguments]
        self._source(0, [((), frozenset(range(len(self.planner.start.held))))])
        for field, v in enumerate(self.planner.start.held):
            self._field(0, field, v, tested=False)
        for at, tool in enumerate(self.planner.tools, 1):
            self._tool(at, tool)

    def _cells(self, slot: Any) -> frozenset[int]:
        return self.planner.abstraction.cells_of(slot.schema)

    def _source(self, at: int, shapes: list[tuple[Any, frozenset[int]]]) -> None:
        self.lines.append(f"source({at}).")
        for place, (_, fields) in enumerate(shapes):
            self.lines.append(f"shapes({at}, {place}).")
            self.lines += [f"shows({at}, {place}, {field})." for field in sorted(fields)]

    def _field(self, at: int, field: int, v: Var, *, tested: bool) -> None:
        """State the parts of ``v`` a program tells apart, what each fits and which answer."""
        goal, objects = self.planner.goal, self.planner._objects  # noqa: SLF001
        parts: dict[tuple[bool, ...], set[int]] = {}
        for cell in v.cells:
            seen = [cell in cells for _, _, cells in self.arguments]
            seen += [v.tell is not None and cell in goal, tested and cell in objects]
            parts.setdefault(tuple(seen), set()).add(cell)
        for place, cells in enumerate(parts.values()):
            self.lines.append(f"parts({at}, {field}, {place}).")
            if cells <= objects:
                self.lines.append(f"object({at}, {field}, {place}).")
            if v.told and cells <= goal:
                self.lines.append(f"answers({at}, {field}, {place}).")
            self.lines += [
                f"fits({tool}, {argument}, {at}, {field}, {place})."
                for tool, argument, taken in self.arguments
                if cells <= taken
            ]

    def _tool(self, at: int, tool: Tool) -> None:
        """State the shapes of a result of ``tool`` and the fields each carries."""
        if not tool.plain:
            msg = f"{tool.name}: a constraint across its arguments is not encoded"
            raise ValueError(msg)
        given = self.planner._given[tool.name]  # noqa: SLF001
        shown = self.planner._shown[tool.name]  # noqa: SLF001
        fields = [*given, *itertools.chain(*shown)]
        names = {v.name: place for place, v in enumerate(fields)}
        records = {o.record for o in tool.openings if isinstance(o.against, Among)}
        for place, v in enumerate(fields):
            self._field(at, place, v, tested=v.name in records)
        shapes = []
        for passed, failed in _shapes(tool):
            carried = [*given, *(v for i in sorted(passed) for v in shown[i])]
            if all(v.cells for v in carried):
                shapes.append(((passed, failed), frozenset(names[v.name] for v in carried)))
        self._source(at, shapes)
        for place, ((passed, failed), _) in enumerate(shapes):
            for kind, tests in (("record", passed), ("listed", failed)):
                self.lines += [
                    f"{kind}({at}, {place}, {names[tool.openings[i].record]})."
                    for i in sorted(tests)
                    if tool.openings[i].record in records and tool.openings[i].record in names
                ]

    def holds(self, asked: str) -> bool:
        """Return whether some choice of answers meets the constraint ``asked``."""
        control = clingo.Control(["--warn=none"])
        control.add("base", [], "\n".join((RULES, *self.lines, asked)))
        control.ground([("base", [])])
        return bool(control.solve().satisfiable)

    @property
    def best(self) -> str:
        """Return the kind of the best program the task has, whatever its length."""
        if not self.holds(":- reached."):
            return "strong"
        return "weak" if self.holds(":- not reached.") else "none"


def _shapes(tool: Tool) -> Iterator[tuple[frozenset[int], frozenset[int]]]:
    """Yield the tests of ``tool``'s results a result passes and fails, as its contract allows.

    A test past one that failed asks of nothing, so it is neither.
    """
    places = range(len(tool.openings))
    for count in range(len(places) + 1):
        for chosen in itertools.combinations(places, count):
            passed = frozenset(chosen)
            asked = {i for i in places if passed.issuperset(tool.openings[i].after)}
            failed = frozenset(asked - passed)
            if passed <= asked and tool.passes(
                [tool.openings[i] for i in sorted(passed)],
                [tool.openings[i] for i in sorted(failed)],
            ):
                yield passed, failed


def _found(listing: Schema, spec: Schema, depth: int) -> str:
    lib, task = read_tools(listing), read_task(spec)
    planner = Planner(lib, task, witnesses(lib, task))
    if planner.plan(depth, weak=True) is None:
        return "none"
    return "weak" if planner.weak else "strong"


def _planning(listing: Schema, spec: Schema, depth: int) -> str:
    contracts = {tool["name"]: read_contract(tool) for tool in listing["tools"]}
    found = plan(contracts, planning_task(spec["name"], spec["inputs"], spec["goal"]), depth=depth)
    return "none" if found.program is None else "strong" if found.strong else "weak"


def _published() -> dict[tuple[str, str, str], str]:
    """Return the kind of program each planner finds on each task of the planners study."""
    rows = json.loads(PUBLISHED.read_text(encoding="utf-8"))["rows"]
    return {(row["library"], row["task"], row["planner"]): row["program"] for row in rows}


def _one(job: tuple[str, Schema, Schema, int]) -> Counter[str]:
    """Return what one task adds to the counts of its set."""
    name, listing, spec, depth = job
    facts, known = Facts(listing, spec), _published()
    best = facts.best
    if (name, spec["name"], "valplan") in known:
        ours, theirs = (known[name, spec["name"], who] for who in planners.PLANNERS)
    else:
        ours, theirs = _found(listing, spec, depth), _planning(listing, spec, depth)
    counts = Counter(
        {
            f"best {best}": 1,
            f"best {best}, valplan {ours}": 1,
            f"best {best}, valgebra-planning {theirs}": 1,
        }
    )
    # An undecided cell may hold no value, and an answer in one is then no answer a tool gives.
    counts["undecided cells"] += facts.planner.abstraction.counts()["undecided"]
    if ours != best:
        deeper = next((d for d in DEEPER if _found(listing, spec, d) == best), None)
        counts["missed at the bound, found at no depth tried"] += deeper is None
        counts["missed at the bound, found deeper"] += deeper is not None
    return counts


#: What a row counts, in its order, beside the tasks read.
COUNTED = (
    *(
        f"best {best}{who}"
        for best in KINDS
        for who in (
            "",
            *(f", {planner} {kind}" for planner in planners.PLANNERS for kind in KINDS),
        )
    ),
    "undecided cells",
    "missed at the bound, found deeper",
    "missed at the bound, found at no depth tried",
)


def study(jobs: int = 1) -> dict[str, Any]:
    """Return the study: a row of counts for each set of tasks."""
    rows = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for tasks, todo in typings.jobs_of().items():
            total = sum(pool.map(_one, todo, chunksize=1 + len(todo) // 200), Counter[str]())
            rows.append({"set": tasks, "tasks": len(todo), **{k: total[k] for k in COUNTED}})
    return {"format": FORMAT, "deeper": list(DEEPER), "rows": rows}


def main(argv: list[str]) -> int:
    """Run the study, then print, write or check it."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--json", type=Path)
    out.add_argument("--check", type=Path)
    parser.add_argument(
        "--jobs", type=int, default=os.process_cpu_count() or 1, help="worker processes"
    )
    args = parser.parse_args(argv)
    result = study(args.jobs)
    text = json.dumps(result, indent=2)
    print(text)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    if args.check:
        if json.loads(args.check.read_text(encoding="utf-8")) != result:
            print(f"\nthe counts differ from {args.check}")
            return 1
        print(f"\nno difference against {args.check}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
