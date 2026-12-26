"""Tool programs: calls, static type tests on values that branch, and a returned value.

A program is what the planner emits and what the verifier and the runner read. A call
binds each argument to a variable already held; its guaranteed result fields become
variables named ``<label>.<field>``, and ``<label>.$`` names the whole result. A test asks
whether a variable lies in a named set -- a tool argument's schema or the goal -- or is one of
the values it lists, or carries a key, and both branches continue with what the answer tells.
Every path ends in a return.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Call:
    """Call ``tool`` with each argument bound to a variable."""

    label: str
    tool: str
    args: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class Among:
    """The ``values`` listed, as a JSON Schema ``enum`` reads them, or with ``outside`` the rest."""

    values: tuple[Any, ...]
    outside: bool = False

    def __str__(self) -> str:
        """Return the test as a program writes it: ``in ('pro',)`` or ``not in (None,)``."""
        listed = "".join(f"{v!r}, " for v in self.values)
        listed = listed.removesuffix(" ") if len(self.values) == 1 else listed.removesuffix(", ")
        return f"{'not in' if self.outside else 'in'} ({listed})"


@dataclass(frozen=True, slots=True)
class Has:
    """The objects carrying ``key``."""

    key: str


#: What a test reads its variable against: ``"<tool>.<arg>"`` for an argument's schema or
#: ``"goal"``, the values a tool's schema lists, or a key its result may lack.
type Against = str | Among | Has


@dataclass(frozen=True, slots=True)
class Test:
    """Branch on whether ``var`` lies in the set ``against`` names.

    The runner reads a test against ``"goal"`` and the verifier refuses it: valgebra-planning's
    language tests no value against the goal.
    """

    #: Not a test case, whatever pytest's name-based collection assumes.
    __test__ = False

    var: str
    against: Against
    then: Program
    other: Program


@dataclass(frozen=True, slots=True)
class Return:
    """End the path with ``var`` as the answer."""

    var: str


@dataclass(frozen=True, slots=True)
class Stop:
    """End a path the contracts give no way through: a weak program's uncovered case.

    ``var`` is the variable whose narrowed type no tool and no goal accepts, which is what
    the path's tests have established about the value that reaches it.
    """

    var: str


type Step = Call | Test | Return | Stop
type Program = tuple[Step, ...]


def to_json(program: Program) -> list[dict[str, Any]]:
    """Serialize a program."""
    out: list[dict[str, Any]] = []
    for step in program:
        match step:
            case Call(label, tool, args):
                out.append({"call": tool, "as": label, "args": dict(args)})
            case Test(var, against, then, other):
                sides = {"then": to_json(then), "else": to_json(other)}
                out.append({"if": var, **_asked(against), **sides})
            case Return(var):
                out.append({"return": var})
            case Stop(var):
                out.append({"stop": var})
    return out


def _asked(against: Against) -> dict[str, Any]:
    match against:
        case Among(values, outside):
            return {"not in" if outside else "in": list(values)}
        case Has(key):
            return {"has": key}
    return {"in": against}


class ShapeError(ValueError):
    """A program whose structure no path can be read from: a step after a branch or an end."""


#: How deep tests may nest in a program read or checked here. The planner nests them no
#: deeper than its search depth; every reader of a program walks it recursively, and one
#: nested past this is refused rather than walked past Python's recursion limit.
MAX_NESTING = 128


def check_shape(program: Program, depth: int = 0) -> None:
    """Raise unless every block ends in exactly one test, return or stop, and nothing follows.

    A step after a test would never run, and a block that ends in a call never answers; a
    reader that skipped either would report a program correct that does not mean what it
    says. Every name a step holds must be a string, so a reader can look it up.
    """
    if depth > MAX_NESTING:
        msg = f"tests nest past {MAX_NESTING} levels"
        raise ShapeError(msg)
    for i, step in enumerate(program):
        last = i == len(program) - 1
        _check_names(step, i)
        match step:
            case Test(_, _, then, other):
                if not last:
                    msg = f"step {i + 1} follows a test"
                    raise ShapeError(msg)
                check_shape(then, depth + 1)
                check_shape(other, depth + 1)
            case Return() | Stop():
                if not last:
                    msg = f"step {i + 1} follows an end"
                    raise ShapeError(msg)
            case Call():
                if last:
                    msg = "the block ends in a call, not in a return, a stop or a test"
                    raise ShapeError(msg)
    if not program:
        msg = "an empty block"
        raise ShapeError(msg)


def _check_names(step: object, i: int) -> None:
    match step:
        case Call(label, tool, args):
            names = [label, tool, *(n for pair in args for n in pair)]
            pairs = all(isinstance(pair, tuple) and len(pair) == 2 for pair in args)  # noqa: PLR2004
            ok = pairs and all(isinstance(n, str) for n in names)
        case Test(var, against, then, other):
            ok = isinstance(var, str) and _names_a_set(against)
            ok = ok and isinstance(then, tuple) and isinstance(other, tuple)
        case Return(var) | Stop(var):
            ok = isinstance(var, str)
        case _:
            ok = False
    if not ok:
        msg = f"step {i + 1} is no call, test, return or stop of names: {step!r}"
        raise ShapeError(msg)


def _names_a_set(against: object) -> bool:
    match against:
        case Among(values, outside):
            return isinstance(values, tuple) and bool(values) and isinstance(outside, bool)
        case Has(key):
            return isinstance(key, str)
    return isinstance(against, str)


def from_json(steps: list[dict[str, Any]]) -> Program:
    """Read a program serialized by `to_json`, or written by hand or by a model.

    The structure is checked (`check_shape`); the types are the verifier's to check. A step
    that is not one of the JSON shapes, or holds anything but a string where a name belongs,
    raises `ShapeError`.
    """
    program = _read(steps)
    check_shape(program)
    return program


#: The keys each step shape carries, by the key that names the shape. A test carries one more, of
#: `_ASKED`: what it reads its variable against.
_KEYS = {
    "call": {"call", "as", "args"},
    "if": {"if", "then", "else"},
    "return": {"return"},
    "stop": {"stop"},
}
_ASKED = ("in", "not in", "has")


def _asks(step: dict[str, Any]) -> Against | None:
    """Return what a test's step reads its variable against, or None where it names no one set."""
    asked = [key for key in _ASKED if key in step]
    if len(asked) != 1:
        return None
    (key,) = asked
    against = step[key]
    if isinstance(against, list):
        return Among(tuple(against), outside=key == "not in") if key != "has" and against else None
    if not isinstance(against, str) or key == "not in":
        return None
    return Has(against) if key == "has" else against


def _read(steps: object, depth: int = 0) -> Program:
    if depth > MAX_NESTING:
        msg = f"tests nest past {MAX_NESTING} levels"
        raise ShapeError(msg)
    if not isinstance(steps, list):
        msg = f"a block is a list of steps, got {json.dumps(steps)}"
        raise ShapeError(msg)
    out: list[Step] = []
    for step in steps:
        shape = next((k for k in _KEYS if isinstance(step, dict) and k in step), None)
        against = _asks(step) if shape == "if" else None
        held = set(step) - set(_ASKED) if against is not None else set(step)
        if shape is None or held != _KEYS[shape] or (shape == "if" and against is None):
            msg = f"unknown step {json.dumps(step)}"
            raise ShapeError(msg)
        if shape == "call":
            if not isinstance(step["args"], dict):
                msg = f"the arguments of {json.dumps(step)} are no object"
                raise ShapeError(msg)
            out.append(Call(step["as"], step["call"], tuple(step["args"].items())))
        elif against is not None:
            then, other = _read(step["then"], depth + 1), _read(step["else"], depth + 1)
            out.append(Test(step["if"], against, then, other))
        elif shape == "return":
            out.append(Return(step["return"]))
        else:
            out.append(Stop(step["stop"]))
    return tuple(out)


def render(program: Program, indent: int = 0) -> str:
    """Render a program as indented pseudocode."""
    return "\n".join(_lines(program, indent))


def _lines(program: Program, indent: int) -> Iterator[str]:
    pad = "    " * indent
    for step in program:
        match step:
            case Call(label, tool, args):
                bound = ", ".join(f"{a}={v}" for a, v in args)
                yield f"{pad}{label} = {tool}({bound})"
            case Test(var, against, then, other):
                yield f"{pad}if {_condition(var, against)}:"
                yield from _lines(then, indent + 1)
                yield f"{pad}else:"
                yield from _lines(other, indent + 1)
            case Return(var):
                yield f"{pad}return {var}"
            case Stop(var):
                yield f"{pad}stop  # {var} is not covered by this program"


def _condition(var: str, against: Against) -> str:
    match against:
        case Among():
            return f"{var} {against}"
        case Has(key):
            return f"{key!r} in {var}"
    return f"{var} in {against}"


def calls(program: Program) -> int:
    """Return the number of calls on the longest path."""
    longest = 0
    count = 0
    for step in program:
        match step:
            case Call():
                count += 1
            case Test(_, _, then, other):
                return max(longest, count + max(calls(then), calls(other)))
            case Return() | Stop():
                pass
    return max(longest, count)


def stops(program: Program) -> int:
    """Return the number of uncovered paths."""
    total = 0
    for step in program:
        match step:
            case Test(_, _, then, other):
                total += stops(then) + stops(other)
            case Stop():
                total += 1
            case Call() | Return():
                pass
    return total


def uses(program: Program) -> set[str]:
    """Return every variable a step of ``program`` reads, on any path."""
    out: set[str] = set()
    for step in program:
        match step:
            case Call(_, _, args):
                out.update(v for _, v in args)
            case Test(var, _, then, other):
                out.add(var)
                out |= uses(then) | uses(other)
            case Return(var) | Stop(var):
                out.add(var)
    return out


def prune(program: Program) -> Program:
    """Drop every call no later step on its path reads a result of, then renumber once.

    The search makes a call when it fits the depth it has left, and a branch with depth to
    spare can carry one nothing uses. Removing it changes no type a later step sees.

    The renumbering runs once, over the whole program. Renumbering each branch on its own
    would restart at ``c1`` inside a branch whose path already holds a ``c1``, and a read
    of the outer variable would then name the inner one.

    Removal runs to a fixpoint: a call only a removed call read is unused in turn. Each
    round removes a call or ends, so it ends.
    """
    return relabel(drop_unused(program))


def drop_unused(program: Program) -> Program:
    """Return ``program`` without the calls no later step on their path reads, labels kept."""
    while (pruned := _prune(program)) != program:
        program = pruned
    return program


def _prune(program: Program) -> Program:
    out: list[Step] = []
    for i, step in enumerate(program):
        match step:
            case Call(label, _, _):
                later = uses(program[i + 1 :])
                if any(v.startswith(f"{label}.") for v in later):
                    out.append(step)
            case Test(var, against, then, other):
                out.append(Test(var, against, _prune(then), _prune(other)))
            case _:
                out.append(step)
    return tuple(out)


def relabel(program: Program, start: int = 0, names: dict[str, str] | None = None) -> Program:
    """Renumber the calls of each path ``c1``, ``c2``, ... in order, rewriting every read."""
    names = dict(names or {})

    def ref(var: str) -> str:
        label, dot, rest = var.partition(".")
        return f"{names[label]}.{rest}" if dot and label in names else var

    out: list[Step] = []
    n = start
    for step in program:
        match step:
            case Call(label, tool, args):
                n += 1
                bound = tuple((a, ref(v)) for a, v in args)
                names[label] = f"c{n}"
                out.append(Call(f"c{n}", tool, bound))
            case Test(var, against, then, other):
                out.append(
                    Test(ref(var), against, relabel(then, n, names), relabel(other, n, names))
                )
            case Return(var):
                out.append(Return(ref(var)))
            case Stop(var):
                out.append(Stop(ref(var)))
    return tuple(out)


def sink(program: Program) -> Program:
    """Move each call into the one branch of a later test that reads its results.

    A tool call can act on the world, so a path should not make a call it does not need: a
    weak program that opens a ticket and then stops has done half a job. A call whose
    results only one branch of the block's test reads moves to the start of that branch;
    a call both branches read, or the test itself reads, stays. Calls are tried from the
    last to the first, so a call that a moved call reads can follow it into the branch.
    """
    return relabel(_sink(program))


def _sink(program: Program) -> Program:
    if not program or not isinstance(program[-1], Test):
        return program
    test = program[-1]
    then, other = _sink(test.then), _sink(test.other)
    kept = list(program[:-1])
    for i in range(len(kept) - 1, -1, -1):
        step = kept[i]
        if not isinstance(step, Call):
            continue
        mine = f"{step.label}."
        later = uses(tuple(kept[i + 1 :]))
        if test.var.startswith(mine) or any(v.startswith(mine) for v in later):
            continue
        in_then = any(v.startswith(mine) for v in uses(then))
        in_other = any(v.startswith(mine) for v in uses(other))
        if in_then == in_other:
            continue
        del kept[i]
        if in_then:
            then = (step, *then)
        else:
            other = (step, *other)
    return (*kept, Test(test.var, test.against, then, other))
