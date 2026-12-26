"""What a program can reach: the tools worth cutting cells for, and the steps left to a return.

Both answers are read before the search and only ever leave out what no program holds, so
neither can cost one.

`relevant` drops a tool no program calls to any end: one with a required argument that meets
no value the agent may hold, or whose results meet neither the goal nor an argument of a tool
that matters. That is the reachability pruning of component-based synthesis (Feng, Martins,
Wang, Dillig and Reps 2017), with valgebra deciding each overlap: a pair it does not prove
disjoint is kept.

`Steps` counts the fewest calls and tests from the values held to one a program may return, in
a relaxation where a step takes nothing away and every step possible is taken at once. No
program takes fewer, so the count is an admissible bound (Bonet and Geffner 2001), and a state
whose count exceeds the depth left is not searched.
"""

import math
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Any

from valplan._valgebra import Validator, intersection
from valplan.abstraction import Cells
from valplan.contracts import Slot, Task, Tool

#: How many pairs of sets keep whether they may share a value.
_PAIRS = 1 << 17

#: The steps to a return where no program reaches one.
NEVER = math.inf


@lru_cache(maxsize=_PAIRS)
def meets(one: Validator[Any], other: Validator[Any]) -> bool:
    """Return whether two sets may share a value: whether valgebra leaves them unproven disjoint."""
    try:
        return not intersection(one, other).is_empty()
    except ValueError:
        # valgebra builds no set past 128 recursive definitions, and proves nothing of one.
        return True


def required(tool: Tool) -> tuple[Slot, ...]:
    """Return the arguments a program binds: a call leaves an optional one to its tool."""
    return tuple(s for s in tool.args if s.required)


def relevant(tools: Sequence[Tool], task: Task) -> tuple[Tool, ...]:
    """Return the tools of ``tools`` a program for ``task`` may call to some end, in their order.

    The callable ones are found forward from the task's inputs, among those the goal is
    reached through, and those the goal is reached through again among the callable ones: a tool
    fed only by one that cannot be called feeds nothing.
    """
    callable_ = _callable(_feeding(tools, task), task)
    return _feeding(callable_, task)


def _feeding(tools: Sequence[Tool], task: Task) -> tuple[Tool, ...]:
    """Return the tools with a field meeting the goal, or an argument of a tool that has one."""
    found: set[str] = set()
    asked: set[Validator[Any]] = set()
    wanted = {task.goal}
    while wanted:
        fresh = [
            t
            for t in tools
            if t.name not in found and any(meets(r.schema, w) for r in t.outcomes for w in wanted)
        ]
        found |= {t.name for t in fresh}
        asked |= wanted
        wanted = {s.schema for t in fresh for s in required(t)} - asked
    return tuple(t for t in tools if t.name in found)


def _callable(tools: Sequence[Tool], task: Task) -> tuple[Tool, ...]:
    """Return the tools whose every required argument meets an input or a callable tool's result."""
    unmet = {t.name: {s.schema for s in required(t)} for t in tools}
    found: set[str] = set()
    asked: set[Validator[Any]] = set()
    held = {s.schema for s in task.inputs}
    while True:
        for name, wanted in unmet.items():
            unmet[name] = {w for w in wanted if not any(meets(h, w) for h in held)}
        fresh = [t for t in tools if t.name not in found and not unmet[t.name]]
        if not fresh:
            return tuple(t for t in tools if t.name in found)
        found |= {t.name for t in fresh}
        asked |= held
        held = {r.schema for t in fresh for r in t.outcomes} - asked


#: What a path holds, one bit for each set a program may need a value in: the sets some value
#: lies inside, and those a test may yet put one inside.
type Held = tuple[int, int]

#: A value's cells, and whether a program may return it once it lies inside the goal.
type Value = tuple[Cells, bool]

#: The bit of the goal. Each argument's set has one of the bits after it.
_GOAL = 1


class Steps:
    """The fewest calls and tests to a return, from the values a state holds."""

    def __init__(
        self,
        goal: Cells,
        tools: Iterable[tuple[Sequence[Cells], Sequence[Value], Sequence[Value]]],
    ) -> None:
        """Read each tool: the cells it takes, the values it returns, and those a test may show."""
        tools = list(tools)
        self._goal = goal
        needs = dict.fromkeys(cells for wanted, *_ in tools for cells in wanted)
        self._bits = {cells: _GOAL << at for at, cells in enumerate(needs, start=1)}
        self._values: dict[Value, Held] = {}
        self._least: dict[Held, float] = {}
        #: Each tool's arguments and results as bits, each pair once.
        self._moves = list(
            dict.fromkeys(
                (sum({self._bits[cells] for cells in wanted}), self._held(given, may))
                for wanted, given, may in tools
            )
        )

    def least(self, values: Iterable[Value], may: Iterable[Value] = ()) -> float:
        """Return the fewest steps from ``values`` to a return, or `NEVER`.

        ``may`` are those a test of a result held may yet show, one step away or more.
        """
        held = self._held(values, may)
        if held not in self._least:
            at, steps = held, 0
            while not at[0] & _GOAL:
                after = self._stepped(at)
                if after == at:
                    steps = NEVER
                    break
                at, steps = after, steps + 1
            self._least[held] = steps
        return self._least[held]

    def _held(self, values: Iterable[Value], may: Iterable[Value] = ()) -> Held:
        inside = near = 0
        for value in values:
            now, later = self._read(value)
            inside, near = inside | now, near | later
        for value in may:
            now, later = self._read(value)
            near |= now | later
        return inside, near

    def _read(self, value: Value) -> Held:
        if value not in self._values:
            self._values[value] = self._value(*value)
        return self._values[value]

    def _value(self, cells: Cells, told: bool) -> Held:  # noqa: FBT001
        """Return the bits of the sets a value lies inside, and of those it only meets."""
        sets = [*self._bits.items(), *([(self._goal, _GOAL)] if told else [])]
        inside = sum(bit for taken, bit in sets if cells <= taken)
        return inside, sum(bit for taken, bit in sets if cells & taken) & ~inside

    def _stepped(self, held: Held) -> Held:
        """Return what a path may hold one step on: every test made, and every call enabled."""
        inside, near = held
        now, later = inside | near, near
        for needs, (given, met) in self._moves:
            if not needs & ~inside:
                now, later = now | given, later | met
        return now, later
