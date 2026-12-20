"""Predicate abstraction: the finite Boolean algebra a library's contracts generate.

Every slot schema of every tool, every task input and the goal is a predicate on JSON
values. The minterms of those predicates -- each predicate taken positively or
negatively -- partition the JSON universe into finitely many *cells*, and every predicate
is exactly a union of cells. Inclusion between the cells of two predicates implies
inclusion between the predicates, and narrowing a value by a static type test is set
difference (Graf and Saidi 1997, over a Boolean algebra of semantic types rather than of
program states). The converse holds whenever no undecided cell lies in one predicate and
outside the other.

Building it is where the decision procedure works. A cell valgebra proves empty is
dropped. A cell a concrete JSON value falls in is *inhabited*, with the value kept as its
witness, and so is a cell valgebra proves holds a value, with no witness to show. Every
other cell is *undecided*: kept, because valgebra could prove neither, and counted, because
an undecided cell is either a spurious one the planner must still cover or a precision gap
in the procedure. Keeping it is what makes every plan sound; it can only make the planner
miss a plan, never accept a wrong one.
"""

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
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
    json_key,
)

from valplan._valgebra import Validator, complement, intersection, nothing
from valplan.ranges import (
    PeriodTooLongError,
    fractions_empty,
    integers_empty,
    member,
    special_member,
)

type Status = Literal["inhabited", "undecided"]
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
#: second Python value, so a rule that misses it fails the self-check.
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


#: How many branch choices one emptiness question may distribute into before the cell is
#: asked about whole alone: each union in a cell multiplies them.
MAX_BRANCHES = 32


class SoundnessError(AssertionError):
    """A concrete value fell in a cell the decision procedure called empty."""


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
    #: Whether ``validator`` is the cell's set, and not its kind standing in where valgebra
    #: builds no set that large.
    exact: bool = field(compare=False, repr=False, default=True)


def _meet_empty(*sets: Validator[Any]) -> bool:
    """Return whether valgebra proves a meet empty.

    valgebra builds no set past 128 recursive definitions -- a cell outside 129 recursive
    schemas meets 129, and a pair of schemas of 65 meets 130 -- and a question not asked
    proves nothing.
    """
    try:
        return intersection(*sets).is_empty()
    except ValueError:
        return False


class Abstraction:
    """The cells of a set of predicates, with a witness wherever one was found."""

    def __init__(
        self,
        predicates: Sequence[Validator[Any]],
        witnesses: Iterable[Any] = (),
        finite: Mapping[Validator[Any], Sequence[Any]] | None = None,
        ranges: Mapping[Validator[Any], Interval] | None = None,
        unions: Mapping[Validator[Any], Sequence[Validator[Any]]] | None = None,
    ) -> None:
        self.predicates: list[Validator[Any]] = []
        self._ids: dict[Validator[Any], int] = {}
        for p in predicates:
            self.add(p)
        self._finite = {
            self._ids[p]: list(values) for p, values in (finite or {}).items() if p in self._ids
        }
        self._ranges = {self._ids[p]: r for p, r in (ranges or {}).items() if p in self._ids}
        #: Every range given, by its set: a union's branches have theirs here too.
        self._profiles = dict(ranges or {})
        self._forms: dict[tuple[int, str], list[Interval] | None] = {}
        self._branches = {
            self._ids[p]: list(parts)
            for p, parts in (unions or {}).items()
            if p in self._ids and len(parts) > 1
        }
        self._meets: dict[int, set[str]] = {}
        #: Members the range arithmetic constructed while deciding cells non-empty.
        self._found: list[Any] = []
        self.cells: list[Cell] = self._split()
        listed = [v for values in self._finite.values() for v in values]
        self._classify([*listed, *GENERIC, *self._found, *witnesses])
        self._proven_inhabited()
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
        row = self._apart[i]
        if j not in row:
            row[j] = self._apart[j][i] = all(
                _meet_empty(a, b) for a in self._parts(i) for b in self._parts(j)
            )
        return row[j]

    def _below(self, i: int, j: int) -> bool:
        """Return whether predicate ``i`` is proven to lie below predicate ``j``.

        A pair already proven disjoint is not asked: ``i`` lies below ``j`` there only if
        ``i`` is empty, and a predicate a split reaches is not proven empty in the kind it
        splits. Not asking proves nothing, and the split asks about the cell instead.
        """
        row = self._under[i]
        if j not in row:
            if self._apart[i].get(j):
                row[j] = False
            else:
                target = self.predicates[j]
                row[j] = all(a.is_subtype_of(target) for a in self._parts(i))
        return row[j]

    def _kept(self, pos: frozenset[int], neg: frozenset[int]) -> list[int]:
        """Return the predicates a cell lies outside that no positive member implies it does.

        A predicate disjoint from one the cell lies in is already excluded by it, so its
        complement adds a term to every later question and no information.
        """
        return [q for q in sorted(neg) if not any(self._disjoint(q, p) for p in pos)]

    def _terms(
        self, kind: Validator[Any], pos: frozenset[int], neg: frozenset[int]
    ) -> list[Validator[Any]]:
        """Return the sets whose meet is the cell."""
        return [
            kind,
            *(self.predicates[p] for p in sorted(pos)),
            *(complement(self.predicates[q]) for q in self._kept(pos, neg)),
        ]

    def _empty(self, kind: Validator[Any], pos: frozenset[int], neg: frozenset[int]) -> bool:
        """Return whether the cell is proven empty.

        Inside a predicate that lists its values, the cell holds exactly the listed values
        that meet the rest of its predicates, so checking each value decides it both ways.
        Elsewhere valgebra decides, and a cell it cannot prove empty is kept.
        """
        for p in sorted(pos):
            if p in self._finite:
                return not any(
                    kind.is_valid(v)
                    and all(self.predicates[q].is_valid(v) for q in pos)
                    and not any(self.predicates[q].is_valid(v) for q in neg)
                    for v in self._finite[p]
                )
        name = next(n for n, k in KINDS if k is kind)
        if name in {"integer", "fraction"}:
            decided = self._by_ranges(name, pos, neg)
            if decided is not None:
                return decided
        return self._proven_empty(kind, pos, neg)

    def _proven_empty(self, kind: Validator[Any], pos: frozenset[int], neg: frozenset[int]) -> bool:
        """Return whether valgebra proves the cell empty, asked whole, then a branch at a time.

        Inside a union the cell is the union of its meets with each branch, so it is empty
        when every branch choice is; outside one it is outside every branch. The spellings
        are one set, and valgebra proves each where the other stays open: `_parts` names a
        meet only the branches build, and an array outside ``{"not": u} | u``, with ``u`` a
        ``uniqueItems`` valgebra reads as a predicate, is proven only whole, a union
        valgebra-jsonschema reads as every JSON value. A cell inside more unions than
        `MAX_BRANCHES` choices allow is asked whole alone.
        """
        if _meet_empty(*self._terms(kind, pos, neg)):
            return True
        if not (pos | neg) & self._branches.keys():
            return False
        outside = [complement(b) for q in self._kept(pos, neg) for b in self._parts(q)]
        inside = [self.predicates[p] for p in sorted(pos) if p not in self._branches]
        choices = [self._parts(p) for p in sorted(pos) if p in self._branches]
        if math.prod(len(c) for c in choices) > MAX_BRANCHES:
            return False
        return all(
            _meet_empty(kind, *inside, *choice, *outside) for choice in itertools.product(*choices)
        )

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
            if q in self._ranges:
                form = [self._ranges[q]]
            elif q in self._branches:
                kind = dict(KINDS)[name]
                form = []
                for b in self._branches[q]:
                    if intersection(kind, b).is_empty():
                        continue
                    r = self._profiles.get(b)
                    if r is None:
                        form = None
                        break
                    form.append(r)
            self._forms[key] = form
        return self._forms[key]

    def _by_ranges(self, name: str, pos: frozenset[int], neg: frozenset[int]) -> bool | None:
        """Return whether interval arithmetic proves a numeric cell empty, or None.

        Leaving a predicate out of a cell's meet gives a superset of the cell, so the cell
        is empty wherever the meet of its range predicates alone is. A union of ranges
        inside it is decided a range at a time, and outside it each of its ranges is a hole.
        Where every predicate bearing on the kind has a range form the superset is the cell:
        the answer is exact both ways, and a member is constructed for a non-empty cell.
        Otherwise a non-empty superset decides nothing (None), nor does a stepped cell too
        long to walk, nor one inside more unions than `MAX_BRANCHES` choices allow.
        """
        bearing = [q for q in pos | neg if name in self._meets.get(q, {name})]
        forms = {q: self._range_form(q, name) for q in bearing}
        exact = all(f is not None for f in forms.values())
        ins = [f for q in pos if (f := forms.get(q)) is not None]
        outs = [r for q in neg if (f := forms.get(q)) is not None for r in f]
        if math.prod(len(f) for f in ins) > MAX_BRANCHES:
            return None
        integer = name == "integer"
        try:
            for choice in itertools.product(*ins):
                inside = list(choice)
                if integer:
                    if integers_empty(inside, outs):
                        continue
                # The fraction kind holds the infinities besides the non-integer reals.
                elif fractions_empty(inside, outs) and special_member(inside, outs) is None:
                    continue
                if not exact:
                    return None
                found = member(inside, outs, integer=integer)
                if found is None and not integer:
                    found = special_member(inside, outs)
                if found is not None:
                    self._found.append(found)
                return False
        except PeriodTooLongError:
            return None
        return True

    def _split(self) -> list[Cell]:
        """Split the kinds by every predicate in turn.

        A split is first settled from relations proven between pairs of predicates, each
        decided once: a cell inside a predicate disjoint from ``p`` is outside ``p``, a cell
        inside a predicate below ``p`` is inside it, and a cell outside a predicate above
        ``p`` is outside it. Only a split no pair settles asks valgebra about the cell's
        whole set. A pairwise proof is a proof about every cell it covers, so the shortcut
        is exact, and it keeps the questions valgebra is asked as small as the contracts.
        """
        # One row per predicate, so a pair is looked up without building a key; the
        # disjointness row is filled both ways, as the relation is symmetric.
        self._apart: list[dict[int, bool]] = [{} for _ in self.predicates]
        self._under: list[dict[int, bool]] = [{} for _ in self.predicates]
        kinds = dict(KINDS)
        cells = [(frozenset[int](), frozenset[int](), name) for name in kinds]
        for i in range(len(self.predicates)):
            meets = {
                name
                for name, kind in kinds.items()
                if any(not intersection(kind, b).is_empty() for b in self._parts(i))
            }
            self._meets[i] = meets
            out: list[tuple[frozenset[int], frozenset[int], str]] = []
            for pos, neg, name in cells:
                if name not in meets or any(self._disjoint(i, j) for j in pos):
                    out.append((pos, neg | {i}, name))
                elif any(self._below(j, i) for j in pos):
                    out.append((pos | {i}, neg, name))
                elif any(self._below(i, j) for j in neg):
                    out.append((pos, neg | {i}, name))
                else:
                    if not self._empty(kinds[name], pos | {i}, neg):
                        out.append((pos | {i}, neg, name))
                    if not self._empty(kinds[name], pos, neg | {i}):
                        out.append((pos, neg | {i}, name))
            cells = out
        return [self._cell(kinds[name], name, pos, neg) for pos, neg, name in cells]

    def _cell(
        self, kind: Validator[Any], name: str, pos: frozenset[int], neg: frozenset[int]
    ) -> Cell:
        """Return a cell, with its kind for its set where valgebra builds no set that large."""
        try:
            return Cell(pos, name, intersection(*self._terms(kind, pos, neg)))
        except ValueError:
            return Cell(pos, name, kind, exact=False)

    def _classify(self, witnesses: Iterable[Any]) -> None:
        index = {(c.kind, c.inside): n for n, c in enumerate(self.cells)}
        # Slots of one schema draw the same values: a JSON value's type and `repr` name it
        # exactly (`-0.0` and `0.0` apart), so each is classified once, at its first draw.
        seen: set[tuple[type, str]] = set()
        for w in witnesses:
            if (key := (type(w), repr(w))) in seen:
                continue
            seen.add(key)
            kinds = [name for name, kind in KINDS if kind.is_valid(w)]
            if len(kinds) != 1:
                continue
            inside = frozenset(i for i, p in enumerate(self.predicates) if p.is_valid(w))
            n = index.get((kinds[0], inside))
            if n is None:
                msg = f"{w!r} lies in a minterm proven empty: {sorted(inside)}"
                raise SoundnessError(msg)
            if not self.cells[n].witness:
                self.cells[n] = replace(self.cells[n], status="inhabited", witness=(w,))

    def _proven_inhabited(self) -> None:
        """Mark inhabited each undecided cell valgebra proves holds a value.

        A ``not_subset`` answer to a cell's inclusion in the empty set is a statement about a
        value, one the cell holds, so it proves the cell inhabited as a member does, where no
        candidate lands: each is drawn from one schema, and a cell of arrays or records several
        schemas narrow holds few of them. A cell whose set is its kind alone is not asked,
        since a member of the kind shows nothing of the cell.
        """
        for n, cell in enumerate(self.cells):
            if (
                cell.status == "undecided"
                and cell.exact
                and cell.validator.relation_to(nothing) == "not_subset"
            ):
                self.cells[n] = replace(cell, status="inhabited")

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

    def index(self, predicate: Validator[Any]) -> int:
        """Return the index of a registered predicate."""
        return self._ids[predicate]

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
