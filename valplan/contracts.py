"""Tool contracts: an MCP tool's arguments and results as typed slots over valgebra sets.

An MCP server lists each tool with an ``inputSchema`` (the arguments object) and, since
the 2025-06-18 revision of the protocol, an optional ``outputSchema`` (the structured
result), which the 2026-07-28 revision lets be any schema and the result any JSON value.
An agent does not pass one tool's result to the next whole; it fills each argument from a
value it already holds. So a contract is read as named slots: one per argument, one per
guaranteed result field -- nested fields too, named by their path, ``customer.id`` -- and
one, ``$``, for a result that is no object.

The slots are the ones valgebra-planning's contract reader gives, and a task's inputs the ones
its task reader holds (`valplan/_planning.py`), so the planner here and valgebra-planning's
verifier read one contract and one task alike.

A result field is guaranteed only when the output schema requires it, and every object
on its path too. One a result may lack is held only past the test that shows it, an `Opening`:
a test of its key, or, below a value that may be no object, of the values listed beside the
object.

The per-slot schema is the property's own subschema. A constraint the whole object
carries (``allOf``, ``if``/``then``, ``dependentRequired``) is not lost: the verifier
checks the assembled argument object against the whole compiled input schema as well.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from valgebra_jsonschema import (
    JSON,
    REFUSED,
    SUPPORTED,
    Compiler,
    Unsupported,
    ignored_keywords,
    older,
    upgrade,
)

from valplan import _planning as planning
from valplan._valgebra import Validator
from valplan.program import Among, Has


@dataclass(frozen=True, slots=True)
class Slot:
    """A named, typed value: a tool argument, a result field, or a task input."""

    name: str
    schema: Validator[Any]
    source: object = field(compare=False, repr=False)
    required: bool = True
    #: The document ``source`` sits in, against which its ``$ref`` resolve.
    root: object = field(compare=False, repr=False, default=None)
    #: For a result, the keys from the tool's result to this slot's value; ``()`` is the
    #: whole result, and None the one key ``name``.
    path: tuple[str, ...] | None = field(compare=False, repr=False, default=None)
    #: The slot as valgebra-planning's contract reader reads it.
    read: planning.Slot | None = field(compare=False, repr=False, default=None)

    @property
    def listed(self) -> tuple[Any, ...]:
        """Return the values the schema lists, alone or beside a set, that a program can write.

        JSON writes no number past the float range, which `json.loads` reads as an infinity.
        """
        found = () if self.read is None else self.read.alternatives()[0]
        return tuple(v for v in found if not _infinite(v))


def _infinite(value: object) -> bool:
    try:
        json.dumps(value, allow_nan=False)
    except ValueError:
        return True
    return False


@dataclass(frozen=True, slots=True)
class Opening:
    """A test of a value in a tool's result, and the fields the side it holds on shows.

    A key test shows the key's field, and each field below it every value of it carries. A test
    that a value is none of those listed beside an object shows the value an object, and each
    field every such object carries.
    """

    #: The value tested, by its name among the results: ``$`` is the whole result.
    record: str
    against: Has | Among
    fields: tuple[Slot, ...]
    #: The places among the tool's openings of the tests that show the value tested, if any.
    after: tuple[int, ...]
    read: planning.Opening = field(compare=False, repr=False)

    @property
    def test(self) -> tuple[tuple[str, ...], tuple[Any, ...]]:
        """Return the test as valgebra-planning's contract is asked of one."""
        return self.read.path, self.read.members


@dataclass(frozen=True, slots=True)
class Tool:
    """A tool's argument slots, guaranteed result slots, and its whole input schema."""

    name: str
    args: tuple[Slot, ...]
    results: tuple[Slot, ...]
    input: Validator[Any]
    description: str = ""
    opaque: frozenset[str] = frozenset()
    #: Each keyword the draft of the schema holding it ignores, as a misspelled bound, a draft-07
    #: `maximum` beside a `$ref` or a `then` beside no `if`: it bounds nothing. Read from the
    #: schemas as written, since an upgrade drops it.
    ignored: frozenset[str] = frozenset()
    #: The input schema constrains each property on its own and nothing across them, so
    #: an argument record is inside it exactly when each bound argument is inside its own
    #: slot and every required argument is bound.
    plain: bool = False
    #: The whole output schema, which the runner checks every result against; the
    #: universe when the tool declares none.
    output: Validator[Any] = field(default=JSON, compare=False, repr=False)
    #: The tool as valgebra-planning's contract reader reads it, which its verifier reads.
    contract: planning.Contract | None = field(default=None, compare=False, repr=False)
    #: The tests that show the fields a result may lack, each after those that show its value.
    openings: tuple[Opening, ...] = ()

    @property
    def outcomes(self) -> tuple[Slot, ...]:
        """Return every field a result may hold: those it guarantees, and those a test shows."""
        return (*self.results, *(s for o in self.openings for s in o.fields))

    def passes(self, passed: Sequence[Opening], failed: Sequence[Opening]) -> bool:
        """Return whether a result may pass each test of ``passed`` and fail each of ``failed``.

        A branch valgebra proves no result takes runs on none, and a program strong there is
        strong of nothing.
        """
        if self.contract is None:
            return True
        return self.contract.carries(tuple(o.test for o in passed), tuple(o.test for o in failed))

    def lacking(self, failed: Sequence[Opening]) -> tuple[int, ...]:
        """Return the places of the key tests a result lacking the keys of ``failed`` passes.

        A schema may relate two keys, as an ``anyOf`` requiring one or the other does, and then
        the absence of one shows the other. ``failed`` are key tests of one value.
        """
        record = failed[0].record
        others = {
            at: o.read.opened[0]
            for at, o in enumerate(self.openings)
            if o.record == record and isinstance(o.against, Has) and o not in failed
        }
        if self.contract is None or not others:
            return ()
        keys = [o.against.key for o in failed if isinstance(o.against, Has)]
        shown = self.contract.absence(failed[0].read.record, keys, list(others.values()))
        return tuple(at for at, head in others.items() if head in shown)

    def arg(self, name: str) -> Slot:
        """Return the argument slot called ``name``."""
        for slot in self.args:
            if slot.name == name:
                return slot
        msg = f"{self.name} has no argument {name!r}"
        raise KeyError(msg)


#: The keywords a schema asserts with or that refuse it, but those that only name a place or a
#: resource: beside one of them a root's ``$ref`` is not bare. A keyword the compiler does not
#: read is no assertion, nor is an annotation.
_ASSERTING = (SUPPORTED | REFUSED) - {"$ref", "$id", "$anchor", "$dynamicAnchor"}


def _object(schema: object, root: object) -> Mapping[str, Any] | None:
    """Return the object schema ``schema`` denotes, following bare references, or None.

    A root that is a bare ``$ref`` -- zod's named schemas are -- names its object schema,
    followed through any chain, beside keywords that assert nothing, each reference resolved
    under the base of the schema object holding it. A chain meeting a schema object twice names
    none. ``"type": ["object"]`` is ``"type": "object"``.
    """
    compiler = Compiler(root)
    followed: set[int] = set()
    while isinstance(schema, dict) and "$ref" in schema and not set(schema) & _ASSERTING:
        if id(schema) in followed:
            return None
        followed.add(id(schema))
        schema = compiler.resolve(schema["$ref"], within=schema)
    if isinstance(schema, dict) and schema.get("type") in ("object", ["object"]):
        return schema
    return None


def inhabited(found: tuple[Slot, ...], where: str) -> tuple[Slot, ...]:
    """Return ``found``, refusing a slot valgebra proves admits no value.

    Every claim about a result or an input that admits nothing holds vacuously: a program
    returning it is proven, and no run can reach the return.
    """
    for slot in found:
        if slot.schema.is_empty():
            msg = f"{where} {slot.name!r} admits no value: every claim about it holds vacuously"
            raise Unsupported(msg)
    return found


def _current(schema: Any) -> Any:
    """Return ``schema`` in draft 2020-12, as a `Compiler` reads it.

    Each resource inside it that declares an older draft is upgraded too: a compiler refuses a
    document holding one (JSON Schema 2020-12 Core, section 9.3.2). A document naming no older
    draft is returned itself.
    """
    return upgrade(schema, older(schema))


def tool(spec: Mapping[str, Any]) -> Tool:
    """Read one entry of an MCP ``tools/list`` result.

    A schema that declares an older draft, as schemas generated from TypeScript types often do,
    or holds a resource declaring one, is upgraded first.
    """
    name = spec["name"]
    written = [spec[key] for key in ("inputSchema", "outputSchema") if key in spec]
    try:
        # Compiled whole first, so a malformed keyword is refused by name before the slots
        # are read; the compilers also name the keywords read opaquely.
        accepted = _current(spec["inputSchema"])
        compiler = Compiler(accepted)
        compiler.compile(accepted)
        out = _current(spec["outputSchema"]) if "outputSchema" in spec else None
        reader = Compiler(out)
        if out is not None:
            reader.compile(out)
        contract = planning.read_contract(spec)
    except Unsupported as exc:
        msg = f"tool {name!r}: {exc}"
        raise Unsupported(msg) from exc
    args = tuple(
        Slot(s.path[0], s.values, s.schema, s.required, root=s.root) for s in contract.arguments
    )
    # An object result is read by its fields, and a whole result only where it is no object:
    # the record a whole object result is would be one more predicate to cut by, whose meets
    # with the fields' complements cost the search and name no value a field does not.
    whole = out is not None and _object(out, out) is None
    fields = tuple(_field(s) for s in contract.results if s.path or whole)
    names = [s.name for s in fields]
    if len(set(names)) != len(names):
        # A program names a field by its path, so two paths read alike name neither.
        msg = f"tool {name!r}: two result paths read alike among {names}"
        raise Unsupported(msg)
    return Tool(
        name,
        args,
        inhabited(fields, "result"),
        contract.accepts,
        spec.get("description", ""),
        frozenset(compiler.opaque | reader.opaque),
        frozenset(keyword for schema in written for keyword, _ in ignored_keywords(schema)),
        plain=contract.plain,
        output=JSON if contract.returns is None else contract.returns,
        contract=contract,
        openings=_openings(contract, set(names)),
    )


def _named(path: tuple[str, ...]) -> str:
    """Return the name of a result's value at ``path``."""
    return ".".join(path) or "$"


def _field(slot: planning.Slot) -> Slot:
    name = _named(slot.path)
    return Slot(name, slot.values, slot.schema, root=slot.root, path=slot.path, read=slot)


def _openings(contract: planning.Contract, names: set[str]) -> tuple[Opening, ...]:
    """Return the tests that show the fields ``contract``'s result may lack.

    valgebra-planning's reader gives them, each after those that show the value it tests. One
    whose field valgebra proves admits no value shows none, and one whose field reads as another
    of ``names`` would name two values alike: neither is kept, nor is a test past one of them.
    """
    kept: list[Opening] = []
    left: list[tuple[str, ...]] = []
    for one in contract.optional():
        path = one.path
        fields = tuple(map(_field, one.opened))
        known = names | {s.name for o in kept for s in o.fields}
        if (
            any(path[: len(gone)] == gone for gone in left)
            or any(s.schema.is_empty() for s in fields)
            or any(s.name in known for s in fields)
        ):
            left.append(path)
            continue
        after = tuple(at for at, o in enumerate(kept) if path[: len(o.read.path)] == o.read.path)
        against = Among(one.members, outside=True) if one.members else Has(path[-1])
        kept.append(Opening(_named(one.record.path), against, fields, after, one))
    return tuple(kept)


def tools(listing: Mapping[str, Any]) -> tuple[Tool, ...]:
    """Read an MCP ``tools/list`` result: ``{"tools": [...]}``."""
    library = tuple(tool(spec) for spec in listing["tools"])
    distinct(library)
    return library


def distinct(library: Sequence[Tool]) -> None:
    """Refuse a library a program could not name its tools and arguments in.

    A program calls a tool by name and tests against ``"<tool>.<arg>"``. MCP keeps a name
    unique within one server only, and a library joined from two can hold one twice; and
    a dot may sit in a tool name and in an argument name alike, so tool ``a`` with argument
    ``b.c`` and tool ``a.b`` with argument ``c`` spell one test two ways.
    """
    names = [t.name for t in library]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        msg = f"two tools are named {twice[0]!r}"
        raise Unsupported(msg)
    seen: dict[str, str] = {}
    for t in library:
        for slot in t.args:
            spelled = f"{t.name}.{slot.name}"
            if spelled in seen:
                msg = f"{spelled!r} names an argument of {seen[spelled]!r} and of {t.name!r}"
                raise Unsupported(msg)
            seen[spelled] = t.name


@dataclass(frozen=True, slots=True)
class Task:
    """What the agent holds at the start, and the set its answer must fall in."""

    name: str
    inputs: tuple[Slot, ...]
    goal: Validator[Any]
    #: The task as valgebra-planning's task reader reads it, which its verifier reads.
    read: planning.Task = field(compare=False, repr=False)
    goal_source: object = field(compare=False, repr=False, default=True)


def task(spec: Mapping[str, Any]) -> Task:
    """Read a task: ``{"name", "inputs": <object schema>, "goal": <schema>}``.

    The inputs schema's root states ``"type": "object"``, or is a bare ``$ref`` naming such a
    schema, and valgebra-planning's task reader (`valplan/_planning.py`) reads it whole, so the
    planner here and valgebra-planning's verifier read one task alike: an input is each name
    every record of the object holds, in the set valgebra-jsonschema's `Compiler.properties`
    reads at it where the root is more than plain properties, an ``allOf`` or a ``$ref``
    beside its type among them. A name no program spells, ``c1.id`` or ``class``, is a
    `ValueError`.
    """
    name = spec["name"]
    goal = _current(spec.get("goal", True))
    schema = _current(spec["inputs"])
    if _object(schema, schema) is None:
        msg = f"task {name!r}: its inputs are no object schema"
        raise Unsupported(msg)
    read = planning.read_task(name, schema, goal)
    inputs = tuple(
        Slot(var, whole.values, whole.schema, root=whole.root)
        for var, (whole, *_) in read.held.items()
    )
    return Task(name, inhabited(inputs, "input"), read.goal, read, goal_source=goal)
