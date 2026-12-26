"""Verify a tool program with valgebra-planning's verifier: valgebra alone, without the cells.

The verifier is valgebra-planning's (`valplan/_planning.py`): it carries each reference's exact
set, asks valgebra for every inclusion, and reports valgebra's own three-valued answer. It reads
neither the cells nor the search here, so it checks the planning; it shares the contract reader
and valgebra with the planner, and checks neither of those. A program the planner emits must
verify; a program from anywhere else, written by hand or proposed by a language model, is
checked the same way.

A program here is written in valgebra-planning's language to be verified: a call is a call
whose result is named by its label, a test a branch on a tool's argument, on listed values or on
a key, a return and a stop the same. Where a step reads a field a result may lack, that every
value reaching it carries the field is a link of its own. A test against the goal has no form
there, so a program holding one is refused by a check saying so; the planner emits none. A
program naming a tool, an argument or a variable it does not have is refused by a check naming
it, never by an exception. A refuted link comes with a value of the variable outside the argument
when one of the example values given is one.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from valplan import _planning as planning
from valplan.contracts import Task, Tool
from valplan.program import (
    Among,
    Call,
    Has,
    Program,
    Return,
    ShapeError,
    Stop,
    Test,
    check_shape,
)

#: valgebra-planning's verdict on a link, as valgebra's relation names it here.
RELATION = {"proven": "subset", "refuted": "not_subset", "undecided": "undecided"}


@dataclass(frozen=True, slots=True)
class Check:
    """One inclusion the program depends on, and valgebra's answer to it."""

    path: str
    claim: str
    relation: str
    #: A value inside the left side and outside the right, for a refuted inclusion.
    example: Any = field(default=None, compare=False)

    @property
    def holds(self) -> bool:
        """Return whether valgebra proved the inclusion."""
        return self.relation == "subset"


def verify(
    tools: Sequence[Tool], task: Task, program: Program, examples: Iterable[Any] = ()
) -> list[Check]:
    """Return every check along every path of ``program``.

    ``examples`` are candidate values, such as `valplan.synth.witnesses` draws; the verifier
    tries them first, in search of a value refuting a link.
    """
    try:
        check_shape(program)
    except ShapeError as exc:
        return [Check("", f"well-formed program: {exc}", "not_subset")]
    by_name = {t.name: t for t in tools}
    refused = _refused(program, by_name, {s.name for s in task.inputs}, "")
    if refused is not None:
        return [refused]
    contracts = {t.name: t.contract for t in tools if t.contract is not None}
    drawn = tuple(examples)
    named = _Names(by_name, frozenset(s.name for s in task.inputs))
    found = planning.verify(
        named.block(program),
        contracts,
        task.read,
        examples=dict.fromkeys(named.refs(program), drawn),
    )
    checks = [
        Check(link.where, link.claim, RELATION[link.verdict], next(iter(link.counterexample), None))
        for link in found.links
    ]
    checks += [
        Check(gap.where, f"the path stops with {gap.ref} uncovered", "uncovered")
        for gap in found.gaps
    ]
    return checks


def block(tools: Sequence[Tool], task: Task, program: Program) -> planning.Block:
    """Return ``program`` in valgebra-planning's language, as `verify` judges it.

    Raise `ShapeError` for a program naming what it does not have, as `verify` refuses it.
    """
    check_shape(program)
    by_name = {t.name: t for t in tools}
    inputs = {s.name for s in task.inputs}
    refused = _refused(program, by_name, inputs, "")
    if refused is not None:
        raise ShapeError(refused.claim)
    return _Names(by_name, frozenset(inputs)).block(program)


def _refused(program: Program, tools: Mapping[str, Tool], bound: set[str], at: str) -> Check | None:
    """Return the check refusing the first name ``program`` uses and does not have, if any."""
    bound = set(bound)
    for i, step in enumerate(program):
        here = f"{at}{i}"
        claim = _problem(step, tools, bound)
        if claim is not None:
            return Check(here, claim, "not_subset")
        match step:
            case Call(label, name, _):
                bound |= {f"{label}.$", *(f"{label}.{s.name}" for s in tools[name].outcomes)}
            case Test(_, _, then, other):
                return _refused(then, tools, bound, f"{here}.then.") or _refused(
                    other, tools, bound, f"{here}.else."
                )
            case _:
                return None
    return None


def _problem(step: object, tools: Mapping[str, Tool], bound: set[str]) -> str | None:
    """Return what ``step`` names and does not have: a tool, an argument, a bound variable."""
    claim = None
    match step:
        case Call(_, name, args):
            if name not in tools:
                claim = f"tool {name} exists"
            else:
                taken = {s.name for s in tools[name].args}
                claim = next(
                    (
                        f"{var} is bound before {name}"
                        if var not in bound
                        else f"{name} takes {arg}"
                        for arg, var in args
                        if var not in bound or arg not in taken
                    ),
                    None,
                )
        case Test(var, against, _, _):
            if var not in bound:
                claim = f"{var} is bound before its test"
            elif against == "goal":
                claim = "a test against the goal, which valgebra-planning's language lacks"
            elif isinstance(against, str) and _argument(against, tools) is None:
                claim = f"{against} names an argument of a tool"
        case Return(var) | Stop(var):
            if var not in bound:
                claim = f"{var} is bound before return"
    return claim


def _argument(against: str, tools: Mapping[str, Tool]) -> tuple[str, str] | None:
    """Return the tool and the argument ``tool.argument`` names, a tool's name holding dots."""
    for name, tool in tools.items():
        arg = against.removeprefix(f"{name}.")
        if arg != against and arg in {s.name for s in tool.args}:
            return name, arg
    return None


@dataclass(frozen=True, slots=True)
class _Names:
    """A program's names, as valgebra-planning's language writes them."""

    tools: Mapping[str, Tool]
    inputs: frozenset[str]

    #: The tool each label on the path calls.
    labels: Mapping[str, str] = field(default_factory=dict)

    def ref(self, var: str) -> planning.Ref:
        """Return a variable as a reference: ``c1.customer.id`` is ``c1`` at ``customer.id``.

        A result's field is read at its slot's path, since a key may hold a dot itself.
        """
        if var in self.inputs:
            return planning.Ref(var)
        label, _, name = var.partition(".")
        if name == "$":
            return planning.Ref(label)
        slot = next(s for s in self.tools[self.labels[label]].outcomes if s.name == name)
        return planning.Ref(label, (name,) if slot.path is None else slot.path)

    def called(self, step: Call) -> _Names:
        """Return the names past ``step``."""
        return replace(self, labels={**self.labels, step.label: step.tool})

    def block(self, program: Program) -> planning.Block:
        """Return ``program`` in valgebra-planning's language; `_refused` has passed it."""
        calls: list[planning.Call] = []
        named = self
        for step in program:
            match step:
                case Call(label, tool, args):
                    bindings = tuple((arg, named.ref(var)) for arg, var in args)
                    calls.append(planning.Call(tool, bindings, label))
                    named = named.called(step)
                case Test():
                    return planning.Block(tuple(calls), named.branch(step))
                case Return(var):
                    return planning.Block(tuple(calls), planning.Return(named.ref(var)))
                case Stop(var):
                    return planning.Block(tuple(calls), planning.Stop(named.ref(var)))
        msg = "a path ends in no return"
        raise ShapeError(msg)

    def branch(self, test: Test) -> planning.Branch:
        """Return ``test`` as a branch, whose sides are the inside of its set and the outside."""
        ref, then, other = self.ref(test.var), self.block(test.then), self.block(test.other)
        match test.against:
            case Among(values, outside=True):
                return planning.Branch(ref, "", "", other, then, values, negated=True)
            case Among(values):
                return planning.Branch(ref, "", "", then, other, values)
            case Has(key):
                return planning.Branch(ref, "", "", then, other, key=key)
            case named:
                return planning.Branch(
                    ref, *(_argument(named, self.tools) or ("", "")), then, other
                )

    def refs(self, program: Program) -> set[str]:
        """Return every variable ``program`` reads, as valgebra-planning writes it."""
        found: set[str] = set()
        named = self
        for step in program:
            match step:
                case Call(_, _, args):
                    found |= {str(named.ref(var)) for _, var in args}
                    named = named.called(step)
                case Test(var, _, then, other):
                    found |= {str(named.ref(var))} | named.refs(then) | named.refs(other)
                case Return(var) | Stop(var):
                    found.add(str(named.ref(var)))
        return found
