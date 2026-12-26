"""Synthesize tool programs that are well-typed on every path, by search over cells.

The state is the set of variables the agent holds, each typed by the cells it may lie in.
A call is enabled when each required argument can be bound to a variable whose cells all
lie inside the argument's schema, and the assembled argument object is proven inside the
tool's whole input schema. A call adds its guaranteed result fields as new variables.

Where a variable only overlaps an argument's schema, the program tests it, a static type test:
the *then* branch continues with the variable narrowed to the overlap, the *else* branch
with the rest, and the program is accepted only if both branches reach the goal. That is
strong planning under the nondeterminism of tool outputs (Cimatti, Pistore, Roveri and
Traverso 2003), with the outcomes partitioned by the abstraction rather than enumerated. A
call several of whose arguments are only overlapped is guarded by a test of each in turn.

The tools no program calls to any end are left out before the cells are cut, and so is every
slot no value of which can be passed on or returned (`valplan.reach.relevant`, `played`). The
search deepens iteratively on the number of calls and tests along a path (Korf 1985), from the
fewest any program takes, so the first program found is a shallowest one, and a state is
searched only where an admissible bound leaves it the steps to a return
(`valplan.reach.Steps`).

Where no strong program exists, a *weak* one is the diagnosis: the same search, letting
the *else* branch of a test stop when its *then* branch succeeds. Each stop names the
variable and, through the tests above it, the exact set of values no contract covers.
"""

import itertools
import math
import random
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from valgebra_jsonschema import Compiler, Unsupported, branches, finite, interval, length
from valgebra_jsonschema.sample import Sampler

from valplan._valgebra import Validator, complement, intersection
from valplan.abstraction import Abstraction, Cells, SoundnessError
from valplan.contracts import Slot, Task, Tool, distinct
from valplan.program import (
    Call,
    Program,
    Return,
    Step,
    Stop,
    Test,
    drop_unused,
    prune,
    sink,
    stops,
)
from valplan.reach import Steps, Value, meets, relevant, required


@dataclass(frozen=True, slots=True)
class Var:
    """A variable the agent holds: its name, its cells, and its exact set."""

    name: str
    cells: Cells
    schema: Validator[Any] = field(compare=False, repr=False)
    #: Whether a program may return it once it lies inside the goal. A test for an argument
    #: puts a free text spelled as an answer inside the goal, and no tool reported it as one.
    told: bool = True


#: How many bindings of one call to try before giving up on it: argument choices
#: multiply, and every one costs an inclusion check on the whole input schema.
MAX_BINDINGS = 16


def played(tools: Sequence[Tool], task: Task) -> tuple[tuple[Slot, ...], dict[str, Tool]]:
    """Return the task's inputs and the tools, each with only the slots a program may read.

    A program binds the required arguments, and passes on or returns only a value that meets
    one of them or the goal. A predicate for any other slot splits cells and decides nothing.
    """
    wanted = {s.schema for t in tools for s in required(t)} | {task.goal}

    def read(slots: Iterable[Slot]) -> tuple[Slot, ...]:
        return tuple(s for s in slots if any(meets(s.schema, w) for w in wanted))

    return read(task.inputs), {
        t.name: replace(t, args=required(t), results=read(t.results)) for t in tools
    }


def cut(tools: Sequence[Tool], task: Task, witnesses: Iterable[Any] = ()) -> Abstraction:
    """Return the cells of the slots of ``tools`` and ``task`` a program may read, and the goal's.

    Every tool given is cut, one no program for the task calls included.
    """
    inputs, kept = played(tools, task)
    return _abstraction(
        [*inputs, *(s for t in kept.values() for s in t.args + t.results)], task, witnesses
    )


def _abstraction(named: Sequence[Slot], task: Task, witnesses: Iterable[Any]) -> Abstraction:
    """Return the cells of the sets of ``named`` and of the goal, by what their schemas list."""
    sources = [(s.schema, s.source, s.root) for s in named]
    sources.append((task.goal, task.goal_source, None))
    listed = {v: found for v, s, root in sources if (found := finite(s, root)) is not None}
    unions: dict[Validator[Any], list[Validator[Any]]] = {}
    # A branch's bounds let the interval rule read the union a range at a time.
    bounded = [(v, s) for v, s, _ in sources]
    for schema, source, root in sources:
        if (parts := branches(source)) is not None:
            compiler = Compiler(source if root is None else root)
            unions[schema] = [compiler.compile(b) for b in parts]
            bounded += zip(unions[schema], parts, strict=True)
    ranges = {v: r for v, s in bounded if (r := interval(s)) is not None}
    lengths = {v: n for v, s in bounded if (n := length(s)) is not None}
    return Abstraction([v for v, _, _ in sources], witnesses, listed, ranges, unions, lengths)


class Planner:
    """Plan for one task over one tool library."""

    def __init__(self, tools: Sequence[Tool], task: Task, witnesses: Iterable[Any] = ()) -> None:
        distinct(tools)
        self.task = task
        kept = sorted(relevant(tools, task), key=lambda t: t.name)
        inputs, self._played = played(kept, task)
        self.tools = list(self._played.values())
        slots = [*inputs, *(s for t in self.tools for s in t.args + t.results)]
        self.abstraction = _abstraction(slots, task, witnesses)
        self._inhabited(tools)
        self.goal = self.abstraction.cells_of(task.goal)
        self._start = tuple(self._var(s, given=True) for s in inputs)
        #: The variables a call of each tool adds, each named by its field alone.
        self._given = {t.name: tuple(self._var(r) for r in t.results) for t in self.tools}
        self._steps = Steps(
            self.goal,
            [
                ([self._cells(s) for s in t.args], [_value(v) for v in self._given[t.name]])
                for t in self.tools
            ],
        )
        self._whole: dict[tuple[str, tuple[Validator[Any], ...]], bool] = {}
        #: The depth each state failed at, `math.inf` where no bound cut a path below it.
        self._failed: dict[tuple[frozenset[Value], bool], float] = {}
        #: How many times the depth bound cut a path.
        self._cuts = 0
        #: The states searched: those whose calls and tests were tried.
        self.expanded = 0
        self.weak = False

    def _inhabited(self, tools: Sequence[Tool]) -> None:
        """Refuse a task input or a tool result whose cells are all proven empty.

        A strong preimage takes an action only where its execution is non-empty (Cimatti,
        Pistore, Roveri and Traverso 2003): a variable no value can take lies inside every
        argument and the goal over the cells, so a program through it is accepted
        vacuously. `valplan.contracts` refuses what valgebra proves empty; the cells also
        hold what enumeration and interval arithmetic prove, such as an integer range between
        two multiples of its step. A slot no program reads is cut alone, since a tool that
        returns no value in one field returns none in the others.
        """
        named = [(f"input {s.name!r}", s) for s in self.task.inputs]
        named += [(f"tool {t.name!r}: result {r.name!r}", r) for t in tools for r in t.results]
        proven: dict[Validator[Any], bool] = {}
        for where, slot in named:
            if slot.schema not in proven:
                proven[slot.schema] = self._holds_a_value(slot)
            if not proven[slot.schema]:
                msg = f"{where} admits no value: every cell of it is proven empty"
                raise Unsupported(msg)

    def _holds_a_value(self, slot: Slot) -> bool:
        """Return whether some cell of ``slot`` is not proven empty."""
        if slot.schema in self.abstraction:
            return bool(self.abstraction.cells_of(slot.schema))
        # A range alone may be empty and left open by valgebra: every other slot was refused
        # where it is read.
        found = interval(slot.source)
        if found is None:
            return True
        alone = Abstraction([slot.schema], ranges={slot.schema: found})
        return bool(alone.cells_of(slot.schema))

    def _cells(self, slot: Slot) -> Cells:
        return self.abstraction.cells_of(slot.schema)

    def _var(self, slot: Slot, *, given: bool = False) -> Var:
        """Return the variable holding a value of ``slot``, one the task gives where ``given``."""
        cells = self._cells(slot)
        told = cells <= self.goal or (not given and self._tells(slot))
        return Var(slot.name, cells, slot.schema, told)

    def _tells(self, slot: Slot) -> bool:
        """Return whether a result's own schema lists the values that tell the goal's from others.

        A status whose values are listed reports an outcome, and so does an identifier the goal
        holds beside a `null` or a listed word. A free text does not: one that lies in the goal
        after a test is spelled as an answer, and its tool reported none.
        """
        parts = branches(slot.source) or [slot.source]
        compiler = Compiler(slot.source if slot.root is None else slot.root)
        free = [compiler.compile(b) for b in parts if finite(b, slot.root) is None]
        return all(v.is_subtype_of(self.task.goal) for v in free) or not any(
            meets(v, self.task.goal) for v in free
        )

    def results(self, label: str, tool: str) -> tuple[Var, ...]:
        """Return the variables a call of ``tool`` labeled ``label`` adds."""
        return tuple(Var(f"{label}.{v.name}", v.cells, v.schema, v.told) for v in self._given[tool])

    def initial(self) -> tuple[Var, ...]:
        """Return the task inputs a program may read, as variables."""
        return self._start

    def plan(self, max_depth: int = 6, *, weak: bool = False) -> Program | None:
        """Return a shallowest program reaching the goal on every path, or None.

        With ``weak``, fall back to a shallowest program that reaches it on some path and
        stops on the others; `weak` then records that the fallback was taken.
        """
        for allow in (False, True) if weak else (False,):
            found = self._deepen(self._start, 0, max_depth, 0, weak=allow)
            if found is not None:
                if allow:
                    found = self._extend(found, self._start, max_depth, 0, 0)
                program = sink(prune(found))
                self.weak = stops(program) > 0
                self._recheck(program, {v.name: v.cells for v in self._start})
                return program
        return None

    def _deepen(
        self, held: tuple[Var, ...], first: int, last: int, made: int, *, weak: bool
    ) -> Program | None:
        """Search ``held`` at each depth from ``first`` to ``last``, and return the first program.

        The depths below the fewest steps to a return hold no program, and past a depth whose
        bound cut no path a deeper search is the same search.
        """
        least = self._steps.least(map(_value, held))
        if least > last:
            return None
        for depth in range(max(first, int(least)), last + 1):
            before = self._cuts
            found = self._solve(held, depth, made, weak=weak)
            if found is not None:
                return found
            if self._cuts == before:
                return None
        return None

    def _extend(
        self, program: Program, held: tuple[Var, ...], budget: int, used: int, made: int
    ) -> Program:
        """Replace each stop of a weak program by a continuation, where one fits the budget.

        The shallowest weak program stops wherever its own depth ran out, and a deeper
        continuation may cover what reaches that stop. Each stop gets its own search, from
        the variables held there, within the depth the path has left.
        """
        out: list[Step] = []
        for step in program:
            match step:
                case Call(label, name, _):
                    held = held + self.results(label, name)
                    used += 1
                    made = max(made, int(label[1:]))
                    out.append(step)
                case Test(var, against, then, other):
                    slot = slot_named(self.tools, against)
                    yes, no = self._sides(next(h for h in held if h.name == var), slot)
                    then = self._extend(then, _replaced(held, yes), budget, used + 1, made)
                    other = self._extend(other, _replaced(held, no), budget, used + 1, made)
                    out.append(Test(var, against, then, other))
                    return tuple(out)
                case Stop(var):
                    rest = self._continuation(held, var, budget - used, made)
                    return (*out, *(rest or (step,)))
                case Return():
                    out.append(step)
                    return tuple(out)
        return tuple(out)

    def _continuation(
        self, held: tuple[Var, ...], var: str, budget: int, made: int
    ) -> Program | None:
        """Return a shallowest continuation from a stop, strong if one fits, else narrowing.

        A weak continuation is accepted only if its first test is on the stopped variable:
        one that tests something else covers values of the stopped case only where an
        unrelated input happens to look like an argument -- a subject line that reads
        "enterprise" -- and is no progress.
        """
        rest = self._deepen(held, 1, budget, made, weak=False)
        if rest is not None:
            return rest
        for depth in range(1, budget + 1):
            rest = self._solve(held, depth, made, weak=True)
            first = next((s for s in rest or () if isinstance(s, Test)), None)
            if first is not None and first.var == var:
                return rest
        return None

    def _recheck(self, program: Program, held: Mapping[str, Cells]) -> None:
        """Raise unless every binding and return of ``program`` holds over the cells.

        The search builds programs that hold by construction; the post-processing that
        prunes and renumbers them does not, so the program returned is checked again here.
        """
        held = dict(held)
        for step in program:
            match step:
                case Call(label, name, args):
                    tool = self._played[name]
                    for arg, var in args:
                        if var not in held or not held[var] <= self._cells(tool.arg(arg)):
                            msg = f"{name}.{arg} bound to {var} outside it"
                            raise SoundnessError(msg)
                    held |= {v.name: v.cells for v in self.results(label, name)}
                case Test(var, against, then, other):
                    inside = self._cells(slot_named(self.tools, against))
                    self._recheck(then, held | {var: held[var] & inside})
                    self._recheck(other, held | {var: held[var] - inside})
                    return
                case Return(var):
                    if not held[var] <= self.goal:
                        msg = f"return of {var} outside the goal"
                        raise SoundnessError(msg)
                case Stop():
                    return

    def _fits(self, held: Iterable[Var], depth: int) -> bool:
        """Return whether a program from ``held`` may return within ``depth``, noting a cut."""
        least = self._steps.least(map(_value, held))
        if least <= depth:
            return True
        self._cuts += least < math.inf
        return False

    def _solve(self, held: tuple[Var, ...], depth: int, made: int, *, weak: bool) -> Program | None:
        """Return a program from ``held`` in at most ``depth`` calls and tests, or None.

        A state that fails is remembered with the depth it failed at, and answers every state
        of the same cells at that depth or less; one no bound cut a path of answers at any.
        """
        for v in held:
            if v.told and v.cells <= self.goal:
                return (Return(v.name),)
        if not self._fits(held, depth):
            return None
        key = (frozenset(map(_value, held)), weak)
        failed = self._failed.get(key, -1)
        if failed >= depth:
            self._cuts += failed < math.inf
            return None
        self.expanded += 1
        before = self._cuts
        for tool, binding in self._calls(held, depth):
            found = self._call(tool, binding, held, depth, made, weak=weak)
            if found is not None:
                return found
        for v, slot, tool in self._tests(held):
            found = self._guard(tool, {}, (v, slot), held, depth, made, weak=weak)
            if found is not None:
                return found
        self._failed[key] = depth if self._cuts > before else math.inf
        return None

    def _calls(
        self, held: tuple[Var, ...], depth: int
    ) -> Iterator[tuple[Tool, tuple[tuple[str, Var], ...]]]:
        """Yield each tool ``held`` can call, with a binding, the fewest steps to a return first.

        A result's type does not depend on the binding, so the first one valid stands for all.
        Ties keep the tools' order, their names'.
        """
        near = []
        for tool in self.tools:
            after = held + self.results("", tool.name)
            if self._fits(after, depth - 1):
                near.append((self._steps.least(map(_value, after)), tool))
        for _, tool in sorted(near, key=lambda pair: pair[0]):
            for binding in self._bindings(tool, held):
                yield tool, binding
                break

    def _guard(
        self,
        tool: Tool,
        bound: Mapping[str, str],
        on: tuple[Var, Slot],
        held: tuple[Var, ...],
        depth: int,
        made: int,
        *,
        weak: bool,
    ) -> Program | None:
        """Return a test of a variable for an argument, its *then* branch calling ``tool`` with it.

        ``bound`` names the variable of each argument a test above this one put inside it. A test
        is a guarded call: its *then* branch must need the call it guards. One that only returns
        what the test narrowed is a goal test, and would return any input that happens to look
        like an answer as one.
        """
        v, slot = on
        yes, no = self._sides(v, slot)
        then, other = _replaced(held, yes), _replaced(held, no)
        if not self._fits(then, depth - 1) or not (weak or self._fits(other, depth - 1)):
            return None
        taken = {**bound, slot.name: v.name}
        made_in = self._guarded(tool, taken, then, depth - 1, made, weak=weak)
        if made_in is None or not _guards(drop_unused(made_in), tool.name, slot.name, v.name):
            return None
        rest = self._solve(other, depth - 1, made, weak=weak)
        if rest is None and weak:
            rest = (Stop(v.name),)
        if rest is None:
            return None
        return (Test(v.name, f"{tool.name}.{slot.name}", made_in, rest),)

    def _guarded(
        self,
        tool: Tool,
        bound: Mapping[str, str],
        held: tuple[Var, ...],
        depth: int,
        made: int,
        *,
        weak: bool,
    ) -> Program | None:
        """Return a branch that calls ``tool`` with each argument of ``bound`` as the tests left it.

        The tool's other arguments need not be held at the test. One a variable only overlaps is
        tested in turn, inside the branch, whose *else* goes on for itself. One no variable meets
        is made there: the branch first calls, one at a time and within its depth, tools whose
        results fit an argument still missing. A call only this branch needs is then not made on
        the other path, and a program within the depth bound is not pushed past it.
        """
        for binding in self._bindings(tool, held, bound):
            return self._call(tool, binding, held, depth, made, weak=weak)
        missing = [
            s
            for s in tool.args
            if s.name not in bound and not any(v.cells <= self._cells(s) for v in held)
        ]
        if not missing or depth <= 1:
            self._cuts += bool(missing)
            return None
        for slot in missing:
            for v in self._overlapping(held, slot):
                found = self._guard(tool, bound, (v, slot), held, depth, made, weak=weak)
                if found is not None:
                    return found
        wanted = [self._cells(s) for s in missing]
        for producer in self.tools:
            label = f"c{made + 1}"
            fresh = self.results(label, producer.name)
            if not any(f.cells <= m for f in fresh for m in wanted):
                continue
            for binding in self._bindings(producer, held):
                rest = self._guarded(tool, bound, held + fresh, depth - 1, made + 1, weak=weak)
                if rest is not None:
                    return (_called(label, producer, binding), *rest)
                break
        return None

    def _call(
        self,
        tool: Tool,
        binding: tuple[tuple[str, Var], ...],
        held: tuple[Var, ...],
        depth: int,
        made: int,
        *,
        weak: bool,
    ) -> Program | None:
        """Make the call, then solve from the state its results extend.

        A call whose every result type is already held adds nothing a later step could
        use, so it is not made.
        """
        if depth <= 0:
            self._cuts += 1
            return None
        label = f"c{made + 1}"
        fresh = self.results(label, tool.name)
        known = set(map(_value, held))
        if all(_value(f) in known for f in fresh):
            return None
        rest = self._solve(held + fresh, depth - 1, made + 1, weak=weak)
        if rest is None:
            return None
        return (_called(label, tool, binding), *rest)

    def _bindings(
        self, tool: Tool, held: tuple[Var, ...], bound: Mapping[str, str] | None = None
    ) -> Iterable[tuple[tuple[str, Var], ...]]:
        """Yield bindings of the required arguments whose whole object is proven valid.

        ``bound`` pins an argument to the variable a test put inside it.
        """
        bound = bound or {}
        options = []
        for slot in tool.args:
            inside = self._cells(slot)
            pinned = bound.get(slot.name)
            fits = [v for v in held if v.cells <= inside and pinned in (None, v.name)]
            if not fits:
                return
            options.append(fits)
        for choice in itertools.islice(itertools.product(*options), MAX_BINDINGS):
            binding = tuple(zip((s.name for s in tool.args), choice, strict=True))
            if self._whole_input(tool, binding):
                yield binding

    def _whole_input(self, tool: Tool, binding: tuple[tuple[str, Var], ...]) -> bool:
        """Return whether the argument record is proven inside the whole input schema.

        For a plain input schema it is, by the per-argument checks already made: each bound
        variable's cells lie in its slot's, and `_bindings` binds every required argument.
        Otherwise valgebra decides.
        """
        if tool.plain:
            return True
        key = (tool.name, tuple(v.schema for _, v in binding))
        if key not in self._whole:
            record = Validator({a: v.schema for a, v in binding})
            self._whole[key] = record.is_subtype_of(tool.input)
        return self._whole[key]

    def _tests(self, held: tuple[Var, ...]) -> Iterator[tuple[Var, Slot, Tool]]:
        """Yield guarded calls worth branching on: a held variable an argument only overlaps.

        A test asks whether a tool can take the value, and its *then* branch calls that tool
        with it. A test whose only use were to return the narrowed value would let any input
        that happens to look like an answer be returned as one.
        """
        for tool in self.tools:
            for slot in tool.args:
                for v in self._overlapping(held, slot):
                    yield v, slot, tool

    def _overlapping(self, held: tuple[Var, ...], slot: Slot) -> Iterator[Var]:
        """Yield the variables ``slot`` takes some values of and not all, newest first.

        A value a tool produced is then preferred to a task input of the same type.
        """
        inside = self._cells(slot)
        for v in reversed(held):
            if v.cells & inside and not v.cells <= inside:
                yield v

    def _sides(self, v: Var, slot: Slot) -> tuple[Var, Var]:
        """Return ``v`` as a test for ``slot`` leaves it: inside the argument, and outside it."""
        inside = self._cells(slot)
        return (
            replace(v, cells=v.cells & inside, schema=intersection(v.schema, slot.schema)),
            replace(
                v, cells=v.cells - inside, schema=intersection(v.schema, complement(slot.schema))
            ),
        )


def _value(v: Var) -> Value:
    """Return what the search reads of a variable: its cells, and whether it may be returned."""
    return v.cells, v.told


def _called(label: str, tool: Tool, binding: tuple[tuple[str, Var], ...]) -> Call:
    return Call(label, tool.name, tuple((a, v.name) for a, v in binding))


def _replaced(held: tuple[Var, ...], v: Var) -> tuple[Var, ...]:
    return tuple(v if h.name == v.name else h for h in held)


@dataclass(frozen=True, slots=True)
class Gap:
    """A stop of a weak program, and what is known of the values that reach it."""

    path: str
    var: str
    values: tuple[Any, ...]
    complete: bool
    undecided: int

    def describe(self, examples: int = 3) -> str:
        """Render the gap: every uncovered value when they are known, else a few examples."""
        values = self.values if self.complete else self.values[:examples]
        shown = ", ".join(repr(v) for v in values)
        if self.complete:
            return f"{self.var} in {{{shown}}}"
        extra = f" (+{self.undecided} undecided cells)" if self.undecided else ""
        return f"{self.var}, e.g. {shown}{extra}" if shown else f"{self.var}{extra}"


def gaps(planner: Planner, program: Program) -> list[Gap]:
    """Return every stop of ``program`` with the cells its variable is narrowed to there."""
    held = {v.name: v.cells for v in planner.initial()}
    out: list[Gap] = []
    _gaps(planner, program, held, "", out)
    return out


def _gaps(
    planner: Planner,
    program: Program,
    held: dict[str, Cells],
    path: str,
    out: list[Gap],
) -> None:
    a = planner.abstraction
    held = dict(held)
    for i, step in enumerate(program):
        match step:
            case Call(label, name, _):
                held |= {v.name: v.cells for v in planner.results(label, name)}
            case Test(var, against, then, other):
                inside = a.cells_of(slot_named(planner.tools, against).schema)
                _gaps(
                    planner,
                    then,
                    held | {var: held[var] & inside},
                    f"{path}{i}.then.",
                    out,
                )
                _gaps(
                    planner,
                    other,
                    held | {var: held[var] - inside},
                    f"{path}{i}.else.",
                    out,
                )
                return
            case Stop(var):
                values, complete = a.members(held[var])
                undecided = sum(a.cells[c].status == "undecided" for c in held[var])
                out.append(Gap(f"{path}{i}", var, tuple(values), complete, undecided))
                return
            case Return():
                return


def witnesses(tools: Sequence[Tool], task: Task, seed: int = 0, tries: int = 40) -> list[Any]:
    """Draw candidate values for every slot of the library and the task.

    The values seed the abstraction: each one proves the cell it falls in inhabited. One
    stream per slot, seeded by the slot's name, so adding a tool leaves the draws for the
    others unchanged. A slot no program reads (`played`) is drawn from by none.
    """
    out: list[Any] = []
    inputs, kept = played(tools, task)
    named = [(f"{t.name}.{s.name}", s) for t in kept.values() for s in t.args + t.results]
    named += [(f"task.{s.name}", s) for s in inputs]
    for name, slot in named:
        rng = random.Random(f"{seed}:{name}")
        out += Sampler(slot.root, rng).draw(slot.source, tries)
    return out


def _guards(branch: Program, tool: str, arg: str, var: str) -> bool:
    """Return whether ``branch`` calls ``tool`` with ``arg`` bound to ``var`` before any test.

    A test for another argument of ``tool`` guards the same call, which its *then* branch makes.
    """
    for step in branch:
        if isinstance(step, Call) and step.tool == tool and (arg, var) in step.args:
            return True
        if isinstance(step, Test) and step.against.startswith(f"{tool}."):
            return _guards(step.then, tool, arg, var)
        if not isinstance(step, Call):
            return False
    return False


def slot_named(tools: Sequence[Tool], against: str) -> Slot:
    """Return the argument slot ``"<tool>.<arg>"`` names.

    MCP lets a tool name hold dots, so ``against`` is matched against each tool's whole
    name rather than split at its first dot; a name with two readings is refused.
    """
    found = [
        slot
        for t in tools
        if against.startswith(f"{t.name}.")
        for slot in t.args
        if slot.name == against[len(t.name) + 1 :]
    ]
    if len(found) != 1:
        msg = f"{against!r} names {'no' if not found else 'more than one'} tool argument"
        raise KeyError(msg)
    return found[0]
