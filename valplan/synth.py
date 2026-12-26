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

Two more tests read what a tool itself reported, each an observation splitting what is known of
its result (Bertoli, Cimatti, Roveri and Traverso 2006). One asks whether a field is among the
values its schema lists that lie in the goal, and returns it where it is. The other asks whether
a result carries a key it may lack, or is none of the values listed beside an object, and holds
the fields that shows (`valplan.contracts.Opening`).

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
from collections.abc import Hashable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any

from valgebra_jsonschema import (
    Compiler,
    Unsupported,
    branches,
    compile_schema,
    finite,
    interval,
    length,
)
from valgebra_jsonschema.sample import Sampler

from valplan._planning import relates
from valplan._valgebra import Validator, complement, intersection
from valplan.abstraction import Abstraction, Cells, SoundnessError
from valplan.contracts import Slot, Task, Tool, distinct
from valplan.program import (
    Against,
    Among,
    Call,
    Has,
    Program,
    Return,
    Step,
    Stop,
    Test,
    drop_unused,
    prune,
    sink,
    stops,
    uses,
)
from valplan.reach import Steps, Value, meets, relevant, required


@dataclass(frozen=True, slots=True)
class Mode:
    """What a search accepts and tries."""

    #: Whether a test may stop on its *else* branch.
    weak: bool = False
    #: Whether a test for an argument may stand before any call that takes the value, and not only
    #: the call of the argument's tool.
    wide: bool = False
    #: Whether a test that may stop may read a free text for an argument.
    loose: bool = False


#: The searches, each made where those before it find no program. A strong one comes first, and the
#: wide one past the weak: it tries every test in every state. The loose one comes last: a subject
#: line that reads "enterprise" happens to look like the argument it is tested for.
STRONG, WEAK = Mode(), Mode(weak=True)
WIDE, LOOSE = Mode(weak=True, wide=True), Mode(weak=True, wide=True, loose=True)


@dataclass(frozen=True, slots=True)
class Var:
    """A variable the agent holds: its name, its cells, and its exact set."""

    name: str
    cells: Cells
    schema: Validator[Any] = field(compare=False, repr=False)
    #: Whether a program may return it once it lies inside the goal. A test for an argument
    #: puts a free text spelled as an answer inside the goal, and no tool reported it as one.
    told: bool = True
    #: The test of the values its schema lists that holds where it lies in the goal, if one does.
    tell: Among | None = field(compare=False, default=None)
    #: Whether its schema admits texts of any spelling, bounding their length at most.
    text: bool = field(compare=False, default=False)


@dataclass(frozen=True, slots=True)
class Result:
    """A call's result, and the tests a path made of it: the places of those passed and failed.

    The tests are its tool's openings. One the result is known to pass, as a key the absence of
    another shows, counts as passed.
    """

    label: str
    tool: str
    passed: frozenset[int] = frozenset()
    failed: frozenset[int] = frozenset()

    @property
    def known(self) -> tuple[str, frozenset[int], frozenset[int]]:
        """Return what a search reads of it, which two calls of one tool share."""
        return self.tool, self.passed, self.failed


@dataclass(frozen=True, slots=True)
class State:
    """What a path holds: its variables, the calls it made and the tests of their results."""

    held: tuple[Var, ...]
    made: int = 0
    results: tuple[Result, ...] = ()
    #: Each call made, by its tool and arguments: made again it is asked what it answered.
    calls: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = ()
    #: Whether the last step was a call. A test of what an earlier call returned then stands
    #: before that call in a program as short, so only the last call's result is tested.
    called: bool = False

    def find(self, name: str) -> Var | None:
        """Return the variable called ``name``, if the path holds it."""
        return next((v for v in self.held if v.name == name), None)

    def tests(self, name: str) -> bool:
        """Return whether a test of ``name`` may follow: after a call, one of what it returned."""
        return not self.called or name.startswith(f"c{self.made}.")

    def past(self, *held: Var) -> State:
        """Return the state past a test that leaves each of ``held``: one held narrowed, or new."""
        new = {v.name: v for v in held}
        kept = tuple(new.pop(v.name, v) for v in self.held)
        return replace(self, held=(*kept, *new.values()), called=False)


#: How many bindings of one call to try before giving up on it: argument choices
#: multiply, and every one costs an inclusion check on the whole input schema.
MAX_BINDINGS = 16


def played(tools: Sequence[Tool], task: Task) -> tuple[tuple[Slot, ...], dict[str, Tool]]:
    """Return the task's inputs and the tools, each with only the slots a program may read.

    A program binds the required arguments, and passes on or returns only a value that meets
    one of them or the goal. A predicate for any other slot splits cells and decides nothing.
    """
    wanted = {s.schema for t in tools for s in required(t)} | {task.goal}
    met: dict[Validator[Any], bool] = {}

    def read(slots: Iterable[Slot]) -> tuple[Slot, ...]:
        kept = []
        for s in slots:
            if s.schema not in met:
                met[s.schema] = any(meets(s.schema, w) for w in wanted)
            if met[s.schema]:
                kept.append(s)
        return tuple(kept)

    # An opening left with no field keeps its place: others name it, and its test may show one.
    return read(task.inputs), {
        t.name: replace(
            t,
            args=required(t),
            results=read(t.results),
            openings=tuple(replace(o, fields=read(o.fields)) for o in t.openings),
        )
        for t in tools
    }


def cut(tools: Sequence[Tool], task: Task, witnesses: Iterable[Any] = ()) -> Abstraction:
    """Return the cells of the slots of ``tools`` and ``task`` a program may read, and the goal's.

    Every tool given is cut, one no program for the task calls included.
    """
    inputs, kept = played(tools, task)
    return _abstraction(
        [*inputs, *(s for t in kept.values() for s in t.args + t.outcomes)], task, witnesses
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
        slots = [*inputs, *(s for t in self.tools for s in t.args + t.outcomes)]
        self.abstraction = _abstraction(slots, task, witnesses)
        self._inhabited(tools)
        self.goal = self.abstraction.cells_of(task.goal)
        self._objects = frozenset(
            at for at, cell in enumerate(self.abstraction.cells) if cell.kind == "object"
        )
        #: The state a program starts from: the task inputs it may read.
        self.start = State(tuple(self._var(s, given=True) for s in inputs))
        #: The variables a call of each tool adds, and those each test of its result shows, each
        #: named by its field alone.
        self._given = {t.name: tuple(map(self._var, t.results)) for t in self.tools}
        self._shown = {
            t.name: tuple(tuple(map(self._var, o.fields)) for o in t.openings) for t in self.tools
        }
        #: The tests of each tool's result worth making, in a strong search and in a weak one.
        self._made = {
            weak: {t.name: self._worth(t, weak=weak) for t in self.tools} for weak in (False, True)
        }
        self._steps = {weak: self._distances(weak=weak) for weak in (False, True)}
        self._whole: dict[tuple[str, tuple[Validator[Any], ...]], bool] = {}
        #: The depth each state failed at, `math.inf` where no bound cut a path below it.
        self._failed: dict[Hashable, float] = {}
        #: How many times the depth bound cut a path.
        self._cuts = 0
        #: The states searched: those whose calls and tests were tried.
        self.expanded = 0
        self.weak = False

    def _worth(self, tool: Tool, *, weak: bool) -> frozenset[int]:
        """Return the places of the tests of ``tool``'s result a program may gain from.

        A test is worth making where it, or one past it, shows a field a program reads. A strong
        program goes on from the side that fails as from the side that passes, so it gains only
        where that side holds something new: where the schema may relate the key to another, or
        where the value tested is narrowed to the values listed. A field no value of which the
        cells leave shows nothing, and every claim past its test would hold of none.
        """
        found: set[int] = set()
        for at, one in enumerate(tool.openings):
            shown = self._shown[tool.name][at]
            alive = all(v.cells for v in shown) and all(map(self._holds_a_value, one.fields))
            gains = weak or isinstance(one.against, Among) or relates(one.read.record)
            if shown and alive and gains:
                found |= {at, *one.after}
        return frozenset(found)

    def _distances(self, *, weak: bool) -> Steps:
        return Steps(
            self.goal,
            [
                (
                    [self._cells(s) for s in t.args],
                    list(map(_value, self._given[t.name])),
                    [_value(v) for at in self._made[weak][t.name] for v in self._shown[t.name][at]],
                )
                for t in self.tools
            ],
        )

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
        whole = cells <= self.goal
        tell = None if given or whole or not cells & self.goal else self._telling(slot)
        parts = branches(slot.source) or [slot.source]
        text = any((n := length(part)) is not None and n.kind == "string" for part in parts)
        return Var(slot.name, cells, slot.schema, whole or tell is not None, tell, text)

    def _telling(self, slot: Slot) -> Among | None:
        """Return the test of a result's own listed values that holds where it lies in the goal.

        A status whose values are listed reports an outcome, and so does an identifier the goal
        holds beside a `null` or a listed word: the test names the listed values the goal holds,
        or those it does not. A free text does not: one that lies in the goal after a test is
        spelled as an answer, and its tool reported none. valgebra proves the test says what
        lying in the goal does.
        """
        goal = self.task.goal
        listed = slot.listed
        inside = tuple(v for v in listed if goal.is_valid(v))
        if inside and intersection(slot.schema, goal).is_subtype_of(_enum(inside)):
            return Among(inside)
        outside = tuple(v for v in listed if not goal.is_valid(v))
        if outside and intersection(slot.schema, complement(goal)).is_subtype_of(_enum(outside)):
            return Among(outside, outside=True)
        return None

    def plan(self, max_depth: int = 6, *, weak: bool = False) -> Program | None:
        """Return a shallowest program reaching the goal on every path, or None.

        With ``weak``, fall back to a shallowest program that reaches it on some path and
        stops on the others; `weak` then records that the fallback was taken.
        """
        for mode in (STRONG, WEAK, WIDE, LOOSE) if weak else (STRONG,):
            found = self._deepen(self.start, 0, max_depth, mode=mode)
            if found is not None:
                if mode.weak:
                    found = self._extend(found, self.start, max_depth, mode)
                program = sink(prune(found))
                self.weak = stops(program) > 0
                self._recheck(program, self.start)
                return program
        return None

    def _deepen(self, state: State, first: int, last: int, *, mode: Mode) -> Program | None:
        """Search ``state`` at each depth from ``first`` to ``last``, and return the first program.

        The depths below the fewest steps to a return hold no program, and past a depth whose
        bound cut no path a deeper search is the same search.
        """
        least = self._least(state, mode=mode)
        if least > last:
            return None
        for depth in range(max(first, int(least)), last + 1):
            before = self._cuts
            found = self._solve(state, depth, mode=mode)
            if found is not None:
                return found
            if self._cuts == before:
                return None
        return None

    def past_call(self, state: State, step: Call) -> State:
        """Return ``state`` past ``step``: with the fields its result guarantees held."""
        fresh = _labeled(step.label, self._given[step.tool])
        return State(
            (*state.held, *fresh),
            int(step.label[1:]),
            (*state.results, Result(step.label, step.tool)),
            (*state.calls, (step.tool, step.args)),
            called=True,
        )

    def sides(self, state: State, var: str, against: Against) -> tuple[State, State]:
        """Return ``state`` past a test of ``var``, where it holds and where it does not."""
        if (found := self._opening(state, var, against)) is not None:
            return self._opened(state, *found)
        v = state.find(var)
        if v is None:
            msg = f"{var} is tested and not held"
            raise SoundnessError(msg)
        if isinstance(against, str):
            slot = slot_named(self.tools, against)
            return self._parted(state, v, self._cells(slot), slot.schema)
        if v.tell != against:
            msg = f"{var} is tested on what tells nothing of the goal"
            raise SoundnessError(msg)
        return self._parted(state, v, self.goal, self.task.goal)

    @staticmethod
    def _parted(state: State, v: Var, inside: Cells, values: Validator[Any]) -> tuple[State, State]:
        """Return ``state`` with ``v`` in ``values``, whose cells are ``inside``, and out of it."""
        yes = replace(v, cells=v.cells & inside, schema=intersection(v.schema, values))
        no = replace(v, cells=v.cells - inside, schema=intersection(v.schema, complement(values)))
        return state.past(yes), state.past(no)

    def _opening(self, state: State, var: str, against: Against) -> tuple[Result, int] | None:
        """Return the result a test of ``var`` against ``against`` reads and its place there."""
        for result in state.results:
            for at, one in enumerate(self._played[result.tool].openings):
                if var == f"{result.label}.{one.record}" and one.against == against:
                    return result, at
        return None

    def _opened(self, state: State, result: Result, at: int) -> tuple[State, State]:
        """Return ``state`` past the test at ``at`` of ``result``, passed and failed.

        Past it the fields it shows are held. Where a key is lacking, so are those its absence
        shows (`Tool.lacking`). A value tested on the values listed beside an object, where the
        path holds it, is narrowed to the objects and to the rest.
        """
        tool = self._played[result.tool]
        one = tool.openings[at]
        shown = set[int]()
        yes: list[Var] = []
        no: list[Var] = []
        if isinstance(one.against, Has):
            lacked = [tool.openings[i] for i in sorted({*result.failed, at})]
            shown = {*tool.lacking([o for o in lacked if o.record == one.record])}
            shown -= result.passed | result.failed
        elif (v := state.find(f"{result.label}.{one.record}")) is not None:
            # The test that tells the goal's values may be this one, and then says the same.
            objects = self._objects & self.goal if v.tell == one.against else self._objects
            listed = _enum(one.against.values)
            yes.append(
                replace(
                    v, cells=v.cells & objects, schema=intersection(v.schema, complement(listed))
                )
            )
            no.append(replace(v, cells=v.cells - objects, schema=intersection(v.schema, listed)))
        fields = self._shown[result.tool]
        yes += _labeled(result.label, fields[at])
        no += [v for i in sorted(shown) for v in _labeled(result.label, fields[i])]
        passed = replace(result, passed=result.passed | {at})
        failed = replace(result, passed=result.passed | shown, failed=result.failed | {at})
        return _known(state.past(*yes), passed), _known(state.past(*no), failed)

    def _extend(self, program: Program, state: State, budget: int, mode: Mode) -> Program:
        """Replace each stop of a weak program by a continuation, where one fits the budget.

        The shallowest weak program stops wherever its own depth ran out, and a deeper
        continuation may cover what reaches that stop. Each stop gets its own search, from
        the state held there, within the depth the path has left.
        """
        out: list[Step] = []
        for step in program:
            match step:
                case Call():
                    state = self.past_call(state, step)
                    budget -= 1
                    out.append(step)
                case Test(var, against, then, other):
                    yes, no = self.sides(state, var, against)
                    then = self._extend(then, yes, budget - 1, mode)
                    other = self._extend(other, no, budget - 1, mode)
                    return (*out, Test(var, against, then, other))
                case Stop():
                    rest = self._continuation(replace(state, called=False), budget, mode)
                    return (*out, *(rest or (step,)))
                case Return():
                    return (*out, step)
        return tuple(out)

    def _continuation(self, state: State, budget: int, mode: Mode) -> Program | None:
        """Return a shallowest continuation from a stop, strong if one fits, else in ``mode``.

        Before any call the agent holds its inputs alone, and there the wide search follows: it
        calls a tool past a test of one input and then tests another. The stops of a weak
        continuation are continued in turn: each took a step at least.
        """
        after = () if state.results else (WIDE,)
        for tried in dict.fromkeys((STRONG, mode, *after)):
            rest = self._deepen(state, 1, budget, mode=tried)
            if rest is not None:
                return self._extend(rest, state, budget, tried) if tried.weak else rest
        return None

    def _recheck(self, program: Program, state: State) -> None:
        """Raise unless every binding and return of ``program`` holds over the cells.

        The search builds programs that hold by construction; the post-processing that
        prunes and renumbers them does not, so the program returned is checked again here.
        """
        for step in program:
            match step:
                case Call(_, name, args):
                    tool = self._played[name]
                    for arg, var in args:
                        v = state.find(var)
                        if v is None or not v.cells <= self._cells(tool.arg(arg)):
                            msg = f"{name}.{arg} bound to {var} outside it"
                            raise SoundnessError(msg)
                    state = self.past_call(state, step)
                case Test(var, against, then, other):
                    yes, no = self.sides(state, var, against)
                    self._recheck(then, yes)
                    self._recheck(other, no)
                case Return(var):
                    v = state.find(var)
                    if v is None or not v.cells <= self.goal:
                        msg = f"return of {var} outside the goal"
                        raise SoundnessError(msg)
                case Stop():
                    pass

    def _least(self, state: State, *, mode: Mode) -> float:
        """Return the fewest steps to a return from ``state``."""
        may = [
            _value(v)
            for result in state.results
            for at in self._made[mode.weak][result.tool] - result.passed - result.failed
            if result.failed.isdisjoint(self._played[result.tool].openings[at].after)
            for v in self._shown[result.tool][at]
        ]
        return self._steps[mode.weak].least(map(_value, state.held), may)

    def _fits(self, state: State, depth: int, *, mode: Mode) -> bool:
        """Return whether a program from ``state`` may return within ``depth``, noting a cut."""
        least = self._least(state, mode=mode)
        if least <= depth:
            return True
        self._cuts += least < math.inf
        return False

    def _solve(self, state: State, depth: int, *, mode: Mode) -> Program | None:
        """Return a program from ``state`` in at most ``depth`` calls and tests, or None.

        A state that fails is remembered with the depth it failed at, and answers every state
        of the same cells at that depth or less; one no bound cut a path of answers at any.
        """
        for v in state.held:
            if v.told and v.cells <= self.goal:
                return (Return(v.name),)
        if not self._fits(state, depth, mode=mode):
            return None
        key = self._key(state, mode=mode)
        failed = self._failed.get(key, -1)
        if failed >= depth:
            self._cuts += failed < math.inf
            return None
        self.expanded += 1
        before = self._cuts
        programs = filter(None, self._moves(state, depth, mode=mode))
        found = self._covering(programs, state) if mode.weak else next(programs, None)
        if found is None:
            self._failed[key] = depth if self._cuts > before else math.inf
        return found

    def _covering(self, programs: Iterable[Program], state: State) -> Program | None:
        """Return the program the most of ``state``'s values reach a return of, the first of equals.

        Weak programs as shallow as each other stop on different values, and the first one found is
        the one whose tools are named first, not the one that stops on the fewest.
        """
        found, most = None, Fraction(-1)
        for program in programs:
            share = self._share(program, state)
            if share > most:
                found, most = program, share
            if most == 1:
                break
        return found

    def _share(self, program: Program, state: State) -> Fraction:
        """Return the part of the values tested that reach a return of ``program``.

        Each value listed counts alike, and a cell of others as one. A test of a key parts a result
        in two halves. No schema says how often a tool gives a value, so the share ranks programs
        and is published nowhere.
        """
        for step in program:
            match step:
                case Call():
                    state = self.past_call(state, step)
                case Test(var, against, then, other):
                    yes, no = self.sides(state, var, against)
                    held, rest = yes.find(var), no.find(var)
                    part = Fraction(1, 2)
                    if held is not None and rest is not None:
                        sizes = [self.abstraction.size(v.cells) for v in (held, rest)]
                        part = Fraction(sizes[0], sum(sizes))
                    return part * self._share(then, yes) + (1 - part) * self._share(other, no)
                case Return():
                    return Fraction(1)
                case Stop():
                    return Fraction(0)
        return Fraction(0)

    def _key(self, state: State, *, mode: Mode) -> Hashable:
        """Return what a search reads of ``state``."""
        made = self._made[mode.weak]
        left = [r for r in state.results if made[r.tool] - r.passed - r.failed]
        last = left[-1].known if state.called and left and left[-1] == state.results[-1] else None
        values = frozenset(map(_value, state.held))
        # A call whose every field is held is not made again, whatever its arguments.
        again = frozenset(c for c in state.calls if self._adds(state, c[0], mode=mode))
        return values, frozenset(r.known for r in left), again, last, state.called, mode

    def _adds(self, state: State, tool: str, *, mode: Mode) -> bool:
        """Return whether a call of ``tool`` gives ``state`` a value no variable of it holds.

        One of a field its result may lack is given only where no result of the tool is held
        whose tests are still to make.
        """
        held = set(map(_value, state.held))
        if not held.issuperset(map(_value, self._given[tool])):
            return True
        shown = {_value(v) for at in self._made[mode.weak][tool] for v in self._shown[tool][at]}
        return not shown <= held and all(r.failed for r in state.results if r.tool == tool)

    def _moves(self, state: State, depth: int, *, mode: Mode) -> Iterator[Program | None]:
        """Yield what each step from ``state`` finds: a program, or None."""
        for v in self._telltales(state):
            yield self._told(state, v, depth, mode=mode)
        for tool, binding in self._calls(state, depth, mode=mode):
            yield self._call(state, tool, binding, depth, mode=mode)
        for result, at in self._untested(state, mode=mode):
            yield self._showing(state, result, at, depth, mode=mode)
        for v, names in self._splits(state, mode=mode):
            for name in names[:1] if mode.wide else names:
                yield self._split(state, v, name, depth, mode=mode)

    def _telltales(self, state: State) -> Iterator[Var]:
        """Yield the variables a test of the values their schemas list may put in the goal."""
        for v in state.held:
            meets_goal = v.cells & self.goal and not v.cells <= self.goal
            if v.tell is not None and meets_goal and state.tests(v.name):
                yield v

    def _told(self, state: State, v: Var, depth: int, *, mode: Mode) -> Program | None:
        """Return a test of ``v`` on the values its schema lists, returning it where they tell."""
        _, no = self._parted(state, v, self.goal, self.task.goal)
        rest = self._solve(no, depth - 1, mode=mode) or ((Stop(v.name),) if mode.weak else None)
        if v.tell is None or rest is None:
            return None
        return (Test(v.name, v.tell, (Return(v.name),), rest),)

    def _untested(self, state: State, *, mode: Mode) -> Iterator[tuple[Result, int]]:
        """Yield each test of a result a path may make: one whose value the tests made show."""
        for result in state.results[-1:] if state.called else state.results:
            tool = self._played[result.tool]
            for at in sorted(self._made[mode.weak][result.tool] - result.passed - result.failed):
                if result.passed.issuperset(tool.openings[at].after):
                    passed = [tool.openings[i] for i in sorted({*result.passed, at})]
                    failed = [tool.openings[i] for i in sorted(result.failed)]
                    if tool.passes(passed, failed):
                        yield result, at

    def _showing(
        self, state: State, result: Result, at: int, depth: int, *, mode: Mode
    ) -> Program | None:
        """Return a test of ``result`` that shows a field the program past it reads, or None."""
        one = self._played[result.tool].openings[at]
        yes, no = self._opened(state, result, at)
        then = self._solve(yes, depth - 1, mode=mode)
        if then is None:
            return None
        # A program that reads nothing the test shows needs no test.
        shown = {v.name for i in self._past(result.tool, at) for v in self._shown[result.tool][i]}
        if uses(then).isdisjoint(f"{result.label}.{name}" for name in shown):
            return None
        var = f"{result.label}.{one.record}"
        rest = self._solve(no, depth - 1, mode=mode) or ((Stop(var),) if mode.weak else None)
        return None if rest is None else (Test(var, one.against, then, rest),)

    def _past(self, tool: str, at: int) -> list[int]:
        """Return the places of the test at ``at`` and of each past it."""
        openings = self._played[tool].openings
        return [i for i, one in enumerate(openings) if i == at or at in one.after]

    def _calls(
        self, state: State, depth: int, *, mode: Mode
    ) -> Iterator[tuple[Tool, tuple[tuple[str, Var], ...]]]:
        """Yield each tool ``state`` can call, with a binding, the fewest steps to a return first.

        A result's type does not depend on the binding, so the first one valid stands for all.
        Ties keep the tools' order, their names'.
        """
        near = []
        for tool in self.tools:
            if self._adds(state, tool.name, mode=mode):
                after = self.past_call(state, _next(state, tool))
                if self._fits(after, depth - 1, mode=mode):
                    near.append((self._least(after, mode=mode), tool))
        for _, tool in sorted(near, key=lambda pair: pair[0]):
            for binding in self._bindings(tool, state.held):
                if (tool.name, _next(state, tool, binding).args) not in state.calls:
                    yield tool, binding
                    break

    def _splits(self, state: State, *, mode: Mode) -> list[tuple[Var, list[str]]]:
        """Return each test of a variable for an argument that takes some of its values, not all.

        One test stands for the arguments that part a variable's cells alike, with the name of
        each. The newest variables come first: a value a tool produced is preferred to an input.
        """
        alike: dict[tuple[str, Cells], tuple[Var, list[str]]] = {}
        for tool in self.tools:
            for slot in tool.args:
                for v in self._overlapping(state, slot, mode=mode):
                    key = v.name, v.cells & self._cells(slot)
                    alike.setdefault(key, (v, []))[1].append(f"{tool.name}.{slot.name}")
        return list(alike.values())

    def _overlapping(self, state: State, slot: Slot, *, mode: Mode) -> Iterator[Var]:
        """Yield the variables ``slot`` takes some values of and not all, newest first.

        A weak program leaves a free text out: one that looks like the argument tells nothing,
        where a pattern, a range or a list says what the value is. A strong one goes on from both
        sides, and rests on nothing the text happens to say.
        """
        inside = self._cells(slot)
        for v in reversed(state.held):
            told = mode.loose or not mode.weak or not v.text
            if told and state.tests(v.name) and v.cells & inside and not v.cells <= inside:
                yield v

    def _split(
        self,
        state: State,
        v: Var,
        name: str,
        depth: int,
        *,
        mode: Mode,
        bound: tuple[tuple[str, str], ...] = (),
    ) -> Program | None:
        """Return a test of ``v`` for the argument ``name``, and a program on each side, or None.

        The *then* branch must call a tool with what the test narrowed. A test that only returned
        it would be a goal test, and would return any input that happens to look like an answer as
        one. The call is of the argument's own tool, or in a loose search of any. ``bound`` names
        the variable of each argument of the tool a test above this one put inside it.
        """
        tool, slot = next(
            (t, a) for t in self.tools for a in t.args if name == f"{t.name}.{a.name}"
        )
        then, other = self._parted(state, v, self._cells(slot), slot.schema)
        if not self._fits(then, depth - 1, mode=mode):
            return None
        if not mode.weak and not self._fits(other, depth - 1, mode=mode):
            return None
        if mode.wide:
            made = self._solve(then, depth - 1, mode=mode)
        else:
            made = self._guarded(then, tool, (*bound, (slot.name, v.name)), depth - 1, mode=mode)
        taken = [] if made is None else _taking(drop_unused(made), v.name)
        if made is None or not taken or not (mode.wide or name in taken):
            return None
        rest = self._solve(other, depth - 1, mode=mode) or ((Stop(v.name),) if mode.weak else None)
        return None if rest is None else (Test(v.name, name, made, rest),)

    def _guarded(
        self,
        state: State,
        tool: Tool,
        bound: tuple[tuple[str, str], ...],
        depth: int,
        *,
        mode: Mode,
    ) -> Program | None:
        """Return a branch that calls ``tool`` with each argument of ``bound`` as the tests left it.

        The tool's other arguments need not be held at the test. The branch first calls, one at a
        time and within its depth, tools whose results fit an argument still missing: a call only
        this branch needs is then not made on the other path, and a program within the depth bound
        is not pushed past it. One no such call gives, which a variable overlaps, is tested in
        turn, inside the branch, whose *else* goes on for itself.
        """
        for binding in self._bindings(tool, state.held, dict(bound)):
            return self._call(state, tool, binding, depth, mode=mode)
        filled = {arg for arg, _ in bound}
        missing = [
            s
            for s in tool.args
            if s.name not in filled and not any(v.cells <= self._cells(s) for v in state.held)
        ]
        if not missing or depth <= 1:
            self._cuts += bool(missing)
            return None
        wanted = [self._cells(s) for s in missing]
        for producer in self.tools:
            if not any(f.cells <= m for f in self._given[producer.name] for m in wanted):
                continue
            for binding in self._bindings(producer, state.held):
                step = _next(state, producer, binding)
                rest = self._guarded(self.past_call(state, step), tool, bound, depth - 1, mode=mode)
                if rest is not None:
                    return (step, *rest)
                break
        for slot in missing:
            for v in self._overlapping(replace(state, called=False), slot, mode=mode):
                name = f"{tool.name}.{slot.name}"
                found = self._split(state, v, name, depth, mode=mode, bound=bound)
                if found is not None:
                    return found
        return None

    def _call(
        self,
        state: State,
        tool: Tool,
        binding: tuple[tuple[str, Var], ...],
        depth: int,
        *,
        mode: Mode,
    ) -> Program | None:
        """Make the call, then solve from the state its result extends."""
        step = _next(state, tool, binding)
        rest = self._solve(self.past_call(state, step), depth - 1, mode=mode)
        return None if rest is None else (step, *rest)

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

    def gap(self, state: State, var: str, path: str) -> Gap:
        """Return what is known of the values reaching a stop on ``var`` at ``path``.

        A value a test for a key found lacking one is named by the keys it lacks. One only a test
        on listed values narrowed, which no argument and no goal reads, is one of those.
        """
        failed = [
            self._played[result.tool].openings[at]
            for result in state.results
            for at in sorted(result.failed)
            if var == f"{result.label}.{self._played[result.tool].openings[at].record}"
        ]
        lacks = tuple(one.against.key for one in failed if isinstance(one.against, Has))
        v = state.find(var)
        if v is None:
            values = next((o.against.values for o in failed if isinstance(o.against, Among)), ())
            return Gap(path, var, values, bool(values), 0, lacks)
        members, complete = self.abstraction.members(v.cells)
        undecided = sum(self.abstraction.cells[c].status == "undecided" for c in v.cells)
        return Gap(path, var, tuple(members), complete, undecided, lacks)


def _value(v: Var) -> Value:
    """Return what the search reads of a variable: its cells, and whether it may be returned."""
    return v.cells, v.told


def _enum(values: Sequence[Any]) -> Validator[Any]:
    """Return the set of ``values``, as an ``enum`` reads them."""
    return compile_schema({"enum": list(values)})


def _labeled(label: str, fields: Iterable[Var]) -> tuple[Var, ...]:
    """Return ``fields`` of a result as the variables of the call labeled ``label``."""
    return tuple(replace(v, name=f"{label}.{v.name}") for v in fields)


def _known(state: State, result: Result) -> State:
    """Return ``state`` with what is known of one of its results replaced by ``result``."""
    kept = tuple(result if r.label == result.label else r for r in state.results)
    return replace(state, results=kept)


def _next(state: State, tool: Tool, binding: tuple[tuple[str, Var], ...] = ()) -> Call:
    """Return the call of ``tool`` a path past ``state`` makes next."""
    return Call(f"c{state.made + 1}", tool.name, tuple((a, v.name) for a, v in binding))


@dataclass(frozen=True, slots=True)
class Gap:
    """A stop of a weak program, and what is known of the values that reach it."""

    path: str
    var: str
    values: tuple[Any, ...]
    complete: bool
    undecided: int
    #: The keys the tests on the way found the value to lack.
    lacks: tuple[str, ...] = ()

    def describe(self, examples: int = 3) -> str:
        """Render the gap: every uncovered value when they are known, else a few examples."""
        values = self.values if self.complete else self.values[:examples]
        shown = ", ".join(repr(v) for v in values)
        lacking = f" lacking {', '.join(map(repr, self.lacks))}" if self.lacks else ""
        if self.complete:
            return f"{self.var}{lacking} in {{{shown}}}"
        extra = f" (+{self.undecided} undecided cells)" if self.undecided else ""
        return f"{self.var}{lacking}" + (f", e.g. {shown}{extra}" if shown else extra)


def gaps(planner: Planner, program: Program) -> list[Gap]:
    """Return every stop of ``program`` with the cells its variable is narrowed to there."""
    return list(_gaps(planner, program, planner.start, ""))


def _gaps(planner: Planner, program: Program, state: State, path: str) -> Iterator[Gap]:
    for i, step in enumerate(program):
        match step:
            case Call():
                state = planner.past_call(state, step)
            case Test(var, against, then, other):
                yes, no = planner.sides(state, var, against)
                yield from _gaps(planner, then, yes, f"{path}{i}.then.")
                yield from _gaps(planner, other, no, f"{path}{i}.else.")
            case Stop(var):
                yield planner.gap(state, var, f"{path}{i}")
            case Return():
                pass


def witnesses(tools: Sequence[Tool], task: Task, seed: int = 0, tries: int = 40) -> list[Any]:
    """Draw candidate values for every slot of the library and the task.

    The values seed the abstraction: each one proves the cell it falls in inhabited. One
    stream per slot, seeded by the slot's name, so adding a tool leaves the draws for the
    others unchanged. A slot no program reads (`played`) is drawn from by none.
    """
    out: list[Any] = []
    inputs, kept = played(tools, task)
    named = [(f"{t.name}.{s.name}", s) for t in kept.values() for s in t.args + t.outcomes]
    named += [(f"task.{s.name}", s) for s in inputs]
    for name, slot in named:
        rng = random.Random(f"{seed}:{name}")
        out += Sampler(slot.root, rng).draw(slot.source, tries)
    return out


def _taking(program: Program, var: str) -> list[str]:
    """Return each argument a call of ``program`` binds to ``var``, as a test names it."""
    found = []
    for step in program:
        match step:
            case Call(_, tool, args):
                found += [f"{tool}.{arg}" for arg, held in args if held == var]
            case Test(_, _, then, other):
                found += _taking(then, var) + _taking(other, var)
            case Return() | Stop():
                pass
    return found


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
