"""Run a tool program on a concrete input, checking every contract at every step.

The runner takes the tools as Python callables from an arguments object to a result
object. It checks each argument object against the tool's input schema and each result
against its whole output schema before using it, so a tool that breaks its own contract
is named at the call, not three steps later where its value is used. The error names each
place, the keyword broken there and the type, format, bound, ``const`` or ``enum`` it asks
for, ``customer_id: type string``, as valgebra-planning's contract writes a refusal. A
pattern, and a value longer than 80 characters, is left to the schema.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from valgebra_jsonschema import compile_schema

from valplan.contracts import Slot, Task, Tool
from valplan.program import Against, Among, Call, Has, Program, Return, Stop, Test
from valplan.synth import slot_named

type Impl = Callable[[dict[str, Any]], Any]


class ContractError(RuntimeError):
    """A value broke the contract at the step it was checked."""


def run(
    tools: Sequence[Tool],
    task: Task,
    program: Program,
    inputs: Mapping[str, Any],
    impls: Mapping[str, Impl],
) -> Any:
    """Execute ``program`` and return its answer."""
    by_name = {t.name: t for t in tools}
    env = dict(inputs)
    for slot in task.inputs:
        if slot.name not in env:
            msg = f"input {slot.name} is missing"
            raise ContractError(msg)
        if not slot.schema.is_valid(env[slot.name]):
            msg = f"input {slot.name}={env[slot.name]!r} is outside its schema"
            raise ContractError(msg)
    steps = list(program)
    while steps:
        step = steps.pop(0)
        match step:
            case Call(label, name, args):
                given = {a: _held(env, v) for a, v in args}
                fields = _call(by_name[name], given, impls[name])
                env |= {f"{label}.{n}": value for n, value in fields.items()}
            case Test(var, against, then, other):
                steps = list(then if _holds(_held(env, var), against, tools, task) else other)
            case Stop(var):
                msg = f"no contract covers {var}={_held(env, var)!r}: the program stops here"
                raise ContractError(msg)
            case Return(var):
                answer = _held(env, var)
                if not task.goal.is_valid(answer):
                    msg = f"answer {answer!r} is outside the goal"
                    raise ContractError(msg)
                return answer
    msg = "the program ended without a return"
    raise ContractError(msg)


def _held(env: Mapping[str, Any], var: str) -> Any:
    """Return the value of ``var``, a field its result lacks refused by name."""
    if var not in env:
        msg = f"{var} is read, and the result lacks it"
        raise ContractError(msg)
    return env[var]


def _holds(value: object, against: Against, tools: Sequence[Tool], task: Task) -> bool:
    """Return whether ``value`` lies in the set a test names."""
    match against:
        case Among(values, outside):
            return compile_schema({"enum": list(values)}).is_valid(value) is not outside
        case Has(key):
            return isinstance(value, dict) and key in value
        case "goal":
            return task.goal.is_valid(value)
    return slot_named(tools, against).schema.is_valid(value)


def _call(tool: Tool, arguments: dict[str, Any], impl: Impl) -> dict[str, Any]:
    """Call ``impl`` and return the values of its result, each checked against the contract.

    The whole result is ``$``. A field the result may lack is among them where it carries it.
    """
    if not tool.input.is_valid(arguments):
        where = _broken(tool, arguments, result=False)
        msg = f"{tool.name} called with {arguments!r}, outside its input schema{where}"
        raise ContractError(msg)
    result = impl(arguments)
    if not tool.output.is_valid(result):
        where = _broken(tool, result, result=True)
        msg = f"{tool.name} returned {result!r}, outside its output schema{where}"
        raise ContractError(msg)
    fields: dict[str, Any] = {"$": result}
    for r in tool.results:
        found = _at(result, r)
        if not found:
            msg = f"{tool.name} returned {result!r}, lacking its field {r.name}"
            raise ContractError(msg)
        if not r.schema.is_valid(found[0]):
            msg = f"{tool.name} returned {result!r}, breaking its field {r.name}"
            raise ContractError(msg)
        fields[r.name] = found[0]
    shown = ((s.name, _at(result, s)) for o in tool.openings for s in o.fields)
    return fields | {name: found[0] for name, found in shown if found}


def _at(value: Any, slot: Slot) -> tuple[Any, ...]:
    """Return the value of a result at ``slot``'s path, or nothing where it carries none."""
    for key in (slot.name,) if slot.path is None else slot.path:
        if not isinstance(value, dict) or key not in value:
            return ()
        value = value[key]
    return (value,)


def _broken(tool: Tool, value: object, *, result: bool) -> str:
    """Return where ``value`` breaks the tool's contract, or nothing for a tool read from none."""
    return "" if tool.contract is None else f": {tool.contract.refused(value, result=result)}"
