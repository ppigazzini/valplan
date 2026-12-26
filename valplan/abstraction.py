"""Predicate abstraction: the finite Boolean algebra a library's contracts generate.

Every slot schema of every tool, every task input and the goal is a predicate on JSON
values. The minterms of those predicates -- each predicate taken positively or
negatively -- partition the JSON universe into finitely many *cells*, and every predicate
is exactly a union of cells. Inclusion between the cells of two predicates implies
inclusion between the predicates, and narrowing a value by a static type test is set
difference (Graf and Saidi 1997, over a Boolean algebra of semantic types rather than of
program states). The converse holds whenever no undecided cell lies in one predicate and
outside the other.

Building it is where the decision procedure works. Candidate values are read first: a cell
one falls in is *inhabited*, with the value kept as its witness, and a value refutes each
relation it contradicts, so valgebra is asked only what no candidate answers. A cell valgebra
proves empty is dropped, and one it proves holds a value is inhabited with no witness to show.
Every other cell is *undecided*: kept, because valgebra could prove neither, and counted,
because an undecided cell is either a spurious one the planner must still cover or a precision
gap in the procedure. Keeping it is what makes every plan sound; it can only make the planner
miss a plan, never accept a wrong one.
"""

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

from valgebra_jsonschema import (
    ARRAY,
    BOOLEAN,
    INTEGER,
    JSON,
    NULL,
    NUMBER,
    OBJECT,
    STRING,
    Interval,
    Length,
    json_key,
)

from valplan._valgebra import Validator, complement, intersection, nothing
from valplan.ranges import (
    PeriodTooLongError,
    fractions_empty,
    integer_member,
    member,
    special_member,
)

type Status = Literal["inhabited", "undecided"]
type Emptiness = Literal["empty", "inhabited", "undecided"]
type Cells = frozenset[int]

#: The JSON universe as seven disjoint kinds. Cells start here, one per kind, and a
#: predicate splits only the cells of the kinds it meets: a string pattern leaves an
#: integer cell as it is, with no complement term added to it. Every cell's set then
#: carries only the predicates of its own kind, which is what keeps each emptiness
#: question as small as the contracts that bear on it.
KINDS: tuple[tuple[str, Validator[Any]], ...] = (
    ("null", NULL),
    ("boolean", BOOLEAN),
    ("integer", INTEGER),
    ("fraction", intersection(NUMBER, complement(INTEGER))),
    ("string", STRING),
    ("array", ARRAY),
    ("object", OBJECT),
)

#: Values tried in every abstraction besides the ones drawn from the schemas: the cells
#: outside every predicate, and at the edges of common bounds, are where no schema's own
#: draw lands. ``-0.0`` lies wherever ``0.0`` does under JSON Schema's equality and is a
#: second Python value.
GENERIC: tuple[Any, ...] = (
    None,
    True,
    False,
    0,
    -0.0,
    -1,
    1,
    7,
    10**9,
    -(10**9),
    0.5,
    -2.5,
    1e300,
    "",
    " ",
    "!",
    "a",
    "A1",
    "x" * 64,
    "x" * 300,
    "\n",
    "é",
    "9",
    [],
    [None],
    [1, 2],
    {},
    {"k": 1},
)


#: The kinds a schema bounds the size of: a string's characters, an array's items, an object's keys.
SIZED = frozenset({"string", "array", "object"})

#: The largest value built to show a cell bounded by sizes holds one; a longer is left to valgebra.
MAX_SIZE = 1 << 16

#: How many records of each predicate a merged candidate is built of.
MERGED = 4

#: Every size a value may have.
_COUNT = Interval(integer=True, low=Fraction(0))

#: How many branch choices one emptiness question may distribute into before the cell is
#: asked about whole alone: each union in a cell multiplies them.
MAX_BRANCHES = 32


class SoundnessError(AssertionError):
    """A step of the package's own reasoning that a value, or a second check, contradicts."""


@dataclass(frozen=True, slots=True)
class Cell:
    """One minterm: the predicates containing it, its set, and what is known of it.

    ``witness`` holds a member where one is known; an inhabited cell without one is one
    valgebra proves holds a value.
    """

    inside: frozenset[int]
    kind: str = ""
    validator: Validator[Any] = field(compare=False, repr=False, default=JSON)
    status: Status = "undecided"
    witness: tuple[Any, ...] = field(compare=False, default=())


@dataclass(slots=True)
class _Part:
    """A cell while the predicates split it, each predicate read so far on one of its sides."""

    kind: str
    inside: set[int]
    outside: set[int]
    #: The candidates lying in the cell, by their place in the pool.
    held: set[int]
    #: Whether a candidate or valgebra proves the cell holds a value.
    proven: bool


def _emptiness(*sets: Validator[Any]) -> Emptiness:
    """Return what valgebra proves of a meet: that it is empty, that it holds a value, or neither.

    A ``not_subset`` answer to a set's inclusion in the empty set is a statement about a value,
    one the set holds. valgebra builds no set past 128 recursive definitions -- a cell outside
    129 recursive schemas meets 129, and a pair of schemas of 65 meets 130 -- and a question
    not asked proves nothing.
    """
    try:
        relation = intersection(*sets).relation_to(nothing)
    except ValueError:
        return "undecided"
    if relation == "subset":
        return "empty"
    return "inhabited" if relation == "not_subset" else "undecided"


def _built(
    kind: str, inside: Sequence[Interval], outside: Sequence[Interval]
) -> tuple[Any, ...] | None:
    """Return a value of ``kind`` in every range ``inside`` and in none ``outside``, by arithmetic.

    The empty tuple says there is none, and None that there is one no value was built for: a cell
    of reals holding no float, or a size past `MAX_SIZE`. The ranges of a sized kind bound its
    size, a number of characters, items or keys.
    """
    if kind == "fraction":
        special = special_member(inside, outside)
        if special is None and fractions_empty(inside, outside):
            return ()
        found = member(inside, outside, integer=False)
        found = special if found is None else found
        return None if found is None else (found,)
    if kind == "integer":
        whole = member(inside, outside, integer=True)
        return () if whole is None else (whole,)
    size = integer_member([_COUNT, *inside], outside)
    if size is None:
        return ()
    if size > MAX_SIZE:
        return None
    if kind == "string":
        return ("x" * size,)
    return ([None] * size,) if kind == "array" else (dict.fromkeys(map(str, range(size))),)


def _distinct(values: Iterable[Any]) -> list[Any]:
    """Return ``values`` with each JSON value once, at its first place.

    Slots of one schema draw the same values. A JSON value's type and `repr` name it exactly,
    ``-0.0`` and ``0.0`` apart.
    """
    first: dict[tuple[type, str], Any] = {}
    for v in values:
        first.setdefault((type(v), repr(v)), v)
    return list(first.values())


class Abstraction:
    """The cells of a set of predicates, with a witness wherever one was found."""

    def __init__(
        self,
        predicates: Sequence[Validator[Any]],
        witnesses: Iterable[Any] = (),
        finite: Mapping[Validator[Any], Sequence[Any]] | None = None,
        ranges: Mapping[Validator[Any], Interval] | None = None,
        unions: Mapping[Validator[Any], Sequence[Validator[Any]]] | None = None,
        lengths: Mapping[Validator[Any], Length] | None = None,
        *,
        merge: bool = True,
    ) -> None:
        self.predicates: list[Validator[Any]] = []
        self._ids: dict[Validator[Any], int] = {}
        for p in predicates:
            self.add(p)
        self._finite = {
            self._ids[p]: list(values) for p, values in (finite or {}).items() if p in self._ids
        }
        #: Every range and every size given, by its set: a union's branches have theirs too.
        self._ranges = dict(ranges or {})
        self._lengths = dict(lengths or {})
        self._forms: dict[tuple[int, str], list[Interval] | None] = {}
        #: Whether records of several predicates are merged into candidates, and those read so far.
        self._merge = merge
        self._drawn: dict[tuple[int, str], list[dict[str, Any]]] = {}
        self._branches = {
            self._ids[p]: list(parts)
            for p, parts in (unions or {}).items()
            if p in self._ids and len(parts) > 1
        }
        self._meets: dict[int, set[str]] = {}
        listed = [v for values in self._finite.values() for v in values]
        #: The candidate members: every listed value, the generic ones and the witnesses given,
        #: then each member the range arithmetic builds.
        self._pool = _distinct([*listed, *GENERIC, *witnesses])
        #: The candidates each kind and each predicate holds, by their place in the pool.
        self._of_kind = {name: self._held(kind) for name, kind in KINDS}
        self._holds = [self._held(p) for p in self.predicates]
        self.cells: list[Cell] = [self._cell(part) for part in self._split()]
        self._members = [
            frozenset(i for i, c in enumerate(self.cells) if p in c.inside)
            for p in range(len(self.predicates))
        ]

    def add(self, predicate: Validator[Any]) -> int:
        """Register ``predicate`` before the cells are built, and return its index.

        Predicates equal in valgebra's normal form share one index, so a schema repeated
        across tools splits the universe once.
        """
        if predicate not in self._ids:
            self._ids[predicate] = len(self.predicates)
            self.predicates.append(predicate)
        return self._ids[predicate]

    def _held(self, values: Validator[Any]) -> set[int]:
        """Return the places of the candidates ``values`` holds."""
        return set(itertools.compress(itertools.count(), map(values.is_valid, self._pool)))

    def _parts(self, i: int) -> list[Validator[Any]]:
        """Return the sets whose union predicate ``i`` is: its branches, or itself.

        A union is decided a branch at a time. The identities are exact -- a meet with a
        union is the union of the meets, a complement of one the meet of the complements --
        and valgebra builds a meet of branches where it builds no set for the meet of the
        whole unions: two unions of 70 recursive definitions each meet in 140, past the 128 it
        builds, and a pair of their branches meets in 2.
        """
        return self._branches.get(i, [self.predicates[i]])

    def _disjoint(self, i: int, j: int) -> bool:
        """Return whether predicates ``i`` and ``j`` are proven to share no value.

        A candidate in both refutes it, and valgebra is asked where there is none.
        """
        row = self._apart[i]
        if j not in row:
            row[j] = self._apart[j][i] = self._holds[i].isdisjoint(self._holds[j]) and all(
                _emptiness(a, b) == "empty" for a in self._parts(i) for b in self._parts(j)
            )
        return row[j]

    def _below(self, i: int, j: int) -> bool:
        """Return whether predicate ``i`` is proven to lie below predicate ``j``.

        A candidate in ``i`` alone refutes it. A pair already proven disjoint is not asked:
        ``i`` lies below ``j`` there only if ``i`` is empty, and a predicate a split reaches is
        not proven empty in the kind it splits. Not asking proves nothing, and the split asks
        about the cell instead.
        """
        row = self._under[i]
        if j not in row:
            if self._apart[i].get(j) or not self._holds[i] <= self._holds[j]:
                row[j] = False
            else:
                target = self.predicates[j]
                row[j] = all(a.is_subtype_of(target) for a in self._parts(i))
        return row[j]

    def _kept(self, pos: set[int], neg: set[int]) -> list[int]:
        """Return the predicates a cell lies outside that no positive member implies it does.

        A predicate disjoint from one the cell lies in is already excluded by it, so its
        complement adds a term to every later question and no information.
        """
        return [q for q in sorted(neg) if not any(self._disjoint(q, p) for p in pos)]

    def _terms(self, kind: Validator[Any], pos: set[int], neg: set[int]) -> list[Validator[Any]]:
        """Return the sets whose meet is the cell."""
        return [
            kind,
            *(self.predicates[p] for p in sorted(pos)),
            *(complement(self.predicates[q]) for q in self._kept(pos, neg)),
        ]

    def _half(
        self, part: _Part, inside: set[int], outside: set[int], held: set[int]
    ) -> list[_Part]:
        """Return the half of ``part`` on the sides given, or nothing where it is proven empty.

        A candidate in the half proves it inhabited. Where none lies, a half inside a predicate
        that lists its values is empty, since every listed value is a candidate; the range
        arithmetic decides a numeric half, and a member it builds joins the candidates; and
        valgebra is asked of every other. A half it cannot prove empty is kept.
        """
        emptiness: Emptiness = "inhabited" if held else "undecided"
        if not held:
            if inside & self._finite.keys():
                return []
            found = self._by_ranges(part.kind, inside, outside)
            if found == ():
                return []
            if found is None and self._merge:
                found = self._merged(part.kind, inside, outside)
            if found is None:
                emptiness = self._asked(dict(KINDS)[part.kind], inside, outside)
            else:
                held = {self._admit(found[0])}
                emptiness = "inhabited"
        if emptiness == "empty":
            return []
        return [_Part(part.kind, inside, outside, held, proven=emptiness == "inhabited")]

    def _merged(self, kind: str, pos: set[int], neg: set[int]) -> tuple[Any, ...] | None:
        """Return a member of an object or array cell merged of its predicates' records, or None.

        A record drawn from one schema carries that schema's keys and rarely another's, so no draw
        lies in the meet of two that require different keys, and a record of each merged into one
        may. An array is built of one such record. The predicates are merged in their order and in
        the reverse, since the last gives a key two of them hold. Membership alone judges each.
        """
        if kind not in {"array", "object"} or len(pos) < 2:  # noqa: PLR2004
            return None
        records = [found for p in sorted(pos) if (found := self._records(p, kind))]
        for at, order in itertools.product(range(MERGED), (records, records[::-1])):
            record = {k: v for found in order for k, v in found[at % len(found)].items()}
            value = record if kind == "object" else [record]
            if self._lies(value, kind, pos, neg):
                return (value,)
        return None

    def _records(self, p: int, kind: str) -> list[dict[str, Any]]:
        """Return the first records predicate ``p`` holds, or that open an array it holds."""
        if (p, kind) not in self._drawn:
            values = (self._pool[at] for at in sorted(self._holds[p]))
            found = values if kind == "object" else (v[0] for v in values if v and type(v) is list)
            records = (v for v in found if isinstance(v, dict) and v)
            self._drawn[p, kind] = list(itertools.islice(records, MERGED))
        return self._drawn[p, kind]

    def _admit(self, value: Any) -> int:
        """Add a member built for a cell to the candidates, and return its place."""
        place = len(self._pool)
        self._pool.append(value)
        for held, values in (
            *((self._of_kind[name], kind) for name, kind in KINDS),
            *zip(self._holds, self.predicates, strict=True),
        ):
            if values.is_valid(value):
                held.add(place)
        return place

    def _lies(self, value: Any, kind: str, pos: set[int], neg: set[int]) -> bool:
        """Return whether ``value`` is a member of the cell, by membership alone."""
        return (
            dict(KINDS)[kind].is_valid(value)
            and all(self.predicates[p].is_valid(value) for p in pos)
            and not any(self.predicates[q].is_valid(value) for q in neg)
        )

    def _asked(self, kind: Validator[Any], pos: set[int], neg: set[int]) -> Emptiness:
        """Return what valgebra proves of a cell, asked whole, then a branch at a time.

        Inside a union the cell is the union of its meets with each branch, so it is empty
        when every branch choice is, and holds a value when one does; outside a union it is
        outside every branch. The spellings are one set, and valgebra decides each where the
        other stays open: `_parts` names a meet only the branches build, and an array outside
        ``{"not": u} | u``, with ``u`` a ``uniqueItems`` valgebra reads as a predicate, is proven
        only whole, a union valgebra-jsonschema reads as every JSON value. A cell inside more
        unions than `MAX_BRANCHES` choices allow is asked whole alone.
        """
        whole = _emptiness(*self._terms(kind, pos, neg))
        if whole != "undecided" or not (pos | neg) & self._branches.keys():
            return whole
        outside = [complement(b) for q in self._kept(pos, neg) for b in self._parts(q)]
        inside = [self.predicates[p] for p in sorted(pos) if p not in self._branches]
        choices = [self._parts(p) for p in sorted(pos) if p in self._branches]
        if math.prod(len(c) for c in choices) > MAX_BRANCHES:
            return "undecided"
        answers = set()
        for choice in itertools.product(*choices):
            answers.add(_emptiness(kind, *inside, *choice, *outside))
            if "inhabited" in answers:
                return "inhabited"
        return "undecided" if "undecided" in answers else "empty"

    def _range(self, values: Validator[Any], name: str) -> Interval | None:
        """Return the numbers ``values`` holds, or the sizes of its values in a sized kind, or None.

        None says its schema bounds more than that, or nothing of the kind.
        """
        if name not in SIZED:
            return self._ranges.get(values)
        found = self._lengths.get(values)
        if found is None or found.kind != name:
            return None
        most = None if found.most is None else Fraction(found.most)
        return Interval(integer=True, low=Fraction(found.least), high=most)

    def _range_form(self, q: int, name: str) -> list[Interval] | None:
        """Return the ranges whose union predicate ``q`` is within kind ``name``, or None.

        A range is its own form. A union is the union of its branches that meet the kind,
        so it has one when each of those is a range: ``null`` or a bounded number is one
        range within the numbers. A branch that misses the kind is left out, not read as a
        range: an integer range holds no fraction, and as a hole it would remove some.
        """
        key = (q, name)
        if key not in self._forms:
            form: list[Interval] | None = None
            if (whole := self._range(self.predicates[q], name)) is not None:
                form = [whole]
            elif q in self._branches:
                kind = dict(KINDS)[name]
                form = []
                for b in self._branches[q]:
                    if intersection(kind, b).is_empty():
                        continue
                    r = self._range(b, name)
                    if r is None:
                        form = None
                        break
                    form.append(r)
            self._forms[key] = form
        return self._forms[key]

    def _by_ranges(self, name: str, pos: set[int], neg: set[int]) -> tuple[Any, ...] | None:
        """Return a member interval arithmetic builds of a cell, or none, or None.

        The empty tuple is a proof that the cell is empty, and None no decision. Leaving a
        predicate out of a cell's meet gives a superset of the cell, so the cell is empty
        wherever the meet of its range predicates alone is. A union of ranges inside it is
        decided a range at a time, and outside it each of its ranges is a hole. A member built
        of a non-empty superset is one of the cell where it lies in every other predicate's side
        too, and must be where every predicate bearing on the kind has a range form, the superset
        then being the cell: `SoundnessError` says the arithmetic read a range wrong. A stepped
        cell too long to walk, one inside more unions than `MAX_BRANCHES` choices allow, and one
        no value was built for (`_built`) are not decided. A string, array or object cell is read
        by the sizes its predicates leave, as a numeric one by the numbers.
        """
        if name not in SIZED | {"integer", "fraction"}:
            return None
        bearing = [q for q in pos | neg if name in self._meets.get(q, {name})]
        forms = {q: self._range_form(q, name) for q in bearing}
        exact = all(f is not None for f in forms.values())
        ins = [f for q in pos if (f := forms.get(q)) is not None]
        outs = [r for q in neg if (f := forms.get(q)) is not None for r in f]
        if math.prod(len(f) for f in ins) > MAX_BRANCHES:
            return None
        empty = True
        try:
            for choice in itertools.product(*ins):
                found = _built(name, choice, outs)
                if found == ():
                    continue
                empty = False
                if found is not None and self._lies(found[0], name, pos, neg):
                    return found
                if found is not None and exact:
                    msg = f"{found[0]!r} was built for a cell it lies outside: {sorted(pos)}"
                    raise SoundnessError(msg)
        except PeriodTooLongError:
            return None
        return () if empty else None

    def _split(self) -> list[_Part]:
        """Split the kinds by every predicate in turn.

        A candidate in each half of a split settles it: both hold a value. Otherwise relations
        proven between pairs of predicates do, each decided once: a cell inside a predicate
        disjoint from ``p`` is outside ``p``, a cell inside a predicate below ``p`` is inside it,
        and a cell outside a predicate above ``p`` is outside it. Only a half no candidate lies
        in and no pair settles is asked about whole. A pairwise proof is a proof about every
        cell it covers, so the shortcut is exact, and it keeps the questions valgebra is asked
        as small as the contracts.
        """
        # One row per predicate, so a pair is looked up without building a key; the
        # disjointness row is filled both ways, as the relation is symmetric.
        self._apart: list[dict[int, bool]] = [{} for _ in self.predicates]
        self._under: list[dict[int, bool]] = [{} for _ in self.predicates]
        parts = [
            _Part(name, set(), set(), set(held), proven=bool(held))
            for name, held in self._of_kind.items()
        ]
        for i, holds in enumerate(self._holds):
            meets = self._meets[i] = {
                name
                for name, kind in KINDS
                if not holds.isdisjoint(self._of_kind[name])
                or any(_emptiness(kind, b) != "empty" for b in self._parts(i))
            }
            out: list[_Part] = []
            for part in parts:
                within, without = part.held & holds, part.held - holds
                # A side is settled by adding the predicate to the part in place: the part's
                # set, its candidates and what is proven of it are what they were.
                if part.kind not in meets or (
                    not within and any(self._disjoint(i, j) for j in part.inside)
                ):
                    part.outside.add(i)
                    out.append(part)
                elif not without and any(self._below(j, i) for j in part.inside):
                    part.inside.add(i)
                    out.append(part)
                elif not within and any(self._below(i, j) for j in part.outside):
                    part.outside.add(i)
                    out.append(part)
                else:
                    out += self._half(part, part.inside | {i}, part.outside, within)
                    out += self._half(part, part.inside, part.outside | {i}, without)
            parts = out
        return parts

    def _cell(self, part: _Part) -> Cell:
        """Return a part as a cell, its kind for its set where valgebra builds none that large."""
        kind = dict(KINDS)[part.kind]
        try:
            values = intersection(*self._terms(kind, part.inside, part.outside))
        except ValueError:
            values = kind
        status: Status = "inhabited" if part.proven else "undecided"
        witness = (self._pool[min(part.held)],) if part.held else ()
        return Cell(frozenset(part.inside), part.kind, values, status, witness)

    def cell_of(self, value: Any) -> int | None:
        """Return the cell ``value`` lies in, or None for a value outside the JSON kinds."""
        kinds = [name for name, kind in KINDS if kind.is_valid(value)]
        if len(kinds) != 1:
            return None
        inside = frozenset(i for i, p in enumerate(self.predicates) if p.is_valid(value))
        for n, c in enumerate(self.cells):
            if c.kind == kinds[0] and c.inside == inside:
                return n
        return None

    def members(self, cells: Cells) -> tuple[list[Any], bool]:
        """Return known members of ``cells``, and whether they are all of them.

        A cell inside a predicate that lists its values holds exactly the listed values that
        fall in it, so the list is complete when every cell is such a cell. Otherwise the
        witnesses are examples, one per cell a member was found in.
        """
        complete = all(self.cells[c].inside & self._finite.keys() for c in cells)
        seen: list[Any] = []
        if complete:
            for values in self._finite.values():
                for v in values:
                    if self.cell_of(v) in cells and not any(_same(v, s) for s in seen):
                        seen.append(v)
            return seen, True
        seen += [w for c in sorted(cells) for w in self.cells[c].witness]
        return seen, False

    def size(self, cells: Cells) -> int:
        """Return how many values ``cells`` tell apart: each one listed, one for any other cell."""
        total = 0
        for cell in cells:
            values, listed = self.members(frozenset((cell,)))
            total += len(values) if listed else 1
        return total

    def index(self, predicate: Validator[Any]) -> int:
        """Return the index of a registered predicate."""
        return self._ids[predicate]

    def __contains__(self, predicate: Validator[Any]) -> bool:
        """Return whether the cells were cut by ``predicate``."""
        return predicate in self._ids

    def cells_of(self, predicate: Validator[Any]) -> Cells:
        """Return the cells whose union is ``predicate``."""
        return self._members[self._ids[predicate]]

    def counts(self) -> dict[str, int]:
        """Return how many predicates and cells there are, by status."""
        inhabited = sum(c.status == "inhabited" for c in self.cells)
        return {
            "predicates": len(self.predicates),
            "cells": len(self.cells),
            "inhabited": inhabited,
            "undecided": len(self.cells) - inhabited,
            "minterms": 2 ** len(self.predicates),
        }


def _same(a: object, b: object) -> bool:
    return type(a) is type(b) and json_key(a) == json_key(b)
