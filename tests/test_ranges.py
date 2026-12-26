import math
import random
from fractions import Fraction

import pytest
from valgebra_jsonschema import Interval, compile_schema, interval, length

from valplan.abstraction import Abstraction, SoundnessError
from valplan.ranges import (
    PERIOD_LIMIT,
    PeriodTooLongError,
    fractions_empty,
    integer_member,
    member,
    special_member,
)


def integers_empty(pos, neg):
    return integer_member(pos, neg) is None


def _i(lo, hi, *, integer=True, lo_open=False, hi_open=False, step=None):
    return Interval(
        integer,
        None if lo is None else Fraction(lo),
        lo_open,
        None if hi is None else Fraction(hi),
        hi_open,
        step,
    )


def _holds(n, r):
    lo_ok = r.low is None or n > r.low or (n == r.low and not r.low_open)
    hi_ok = r.high is None or n < r.high or (n == r.high and not r.high_open)
    whole = Fraction(n).denominator == 1
    kind_ok = whole or (not r.integer and r.step is None)
    return lo_ok and hi_ok and kind_ok and (r.step is None or not whole or n % r.step == 0)


def _random_range(rng, *, integer=True):
    lo = rng.choice([None, *range(-30, 31)])
    hi = rng.choice([None, *range(-30, 31)])
    step = rng.choice([None, None, 1, 2, 3, 4, 5, 6])
    return _i(
        lo,
        hi,
        integer=integer,
        lo_open=rng.random() < 0.3,
        hi_open=rng.random() < 0.3,
        step=step,
    )


class TestIntegers:
    def test_a_range_minus_a_covering_range_is_empty(self):
        assert integers_empty([_i(1, 30)], [_i(1, 500000)])

    def test_a_gap_between_holes_is_found(self):
        assert not integers_empty([_i(1, 10)], [_i(1, 4), _i(6, 10)])
        assert integers_empty([_i(1, 10)], [_i(1, 5), _i(6, 10)])

    def test_open_bounds_exclude_their_integer(self):
        assert integers_empty([_i(1, 2, lo_open=True, hi_open=True)], [])
        assert not integers_empty([_i(1, 3, lo_open=True, hi_open=True)], [])

    def test_unbounded_sides_are_infinite(self):
        assert not integers_empty([_i(None, None)], [_i(None, 0)])
        assert integers_empty([_i(None, None)], [_i(None, 0), _i(1, None)])


class TestLattices:
    def test_a_step_keeps_only_its_multiples(self):
        assert integer_member([_i(5, 30, step=5)], [_i(1, 9)]) == 10
        assert integers_empty([_i(5, 30, step=5)], [_i(1, 9), _i(11, 30)]) is False
        assert integers_empty([_i(5, 30, step=5)], [_i(1, 30)])

    def test_steps_meet_in_their_least_common_multiple(self):
        assert integer_member([_i(1, None, step=4), _i(None, None, step=6)], []) == 12
        assert integers_empty([_i(1, 11, step=4), _i(None, None, step=6)], [])

    def test_a_stepped_hole_removes_only_its_multiples(self):
        assert integer_member([_i(10, 10)], [_i(None, None, step=3)]) == 10
        assert integers_empty([_i(9, 9)], [_i(None, None, step=3)])
        assert integers_empty([_i(None, None, step=6)], [_i(None, None, step=3)])

    def test_unbounded_lattices_are_decided_by_one_period(self):
        assert integer_member([_i(None, -1, step=7)], [_i(None, None, step=2)]) == -7
        assert integers_empty([_i(None, None, step=2)], [_i(None, None, step=1)])

    def test_a_period_longer_than_the_limit_is_refused(self):
        steps = [101, 103, 107]
        with pytest.raises(PeriodTooLongError):
            integer_member([_i(None, None)], [_i(None, None, step=s) for s in steps])
        assert PERIOD_LIMIT < 101 * 103 * 107

    def test_every_answer_agrees_with_enumeration(self):
        # Bounds lie in [-30, 30] and steps divide 60, so membership outside the window
        # repeats with period 60: a member exists iff one exists within [-90, 90].
        rng = random.Random(0)
        for _ in range(3000):
            pos = [_random_range(rng) for _ in range(rng.randrange(1, 4))]
            neg = [_random_range(rng) for _ in range(rng.randrange(4))]
            window = range(-90, 91)
            exists = any(
                all(_holds(n, r) for r in pos) and not any(_holds(n, r) for r in neg)
                for n in window
            )
            found = integer_member(pos, neg)
            assert (found is not None) == exists, (pos, neg)
            if found is not None:
                assert all(_holds(found, r) for r in pos)
                assert not any(_holds(found, r) for r in neg)


class TestFractions:
    def test_a_unit_range_holds_non_integers(self):
        assert not fractions_empty([_i(0, 1, integer=False)], [])

    def test_an_integer_range_holds_none(self):
        assert fractions_empty([_i(0, 1)], [])

    def test_a_point_is_a_fraction_only_if_it_is_not_an_integer(self):
        assert fractions_empty([_i(2, 2, integer=False)], [])
        assert not fractions_empty([_i("2.5", "2.5", integer=False)], [])

    def test_holes_can_cover_a_range(self):
        whole = _i(0, 10, integer=False)
        assert fractions_empty([whole], [_i(0, 5, integer=False), _i(5, 10, integer=False)])
        open_halves = [
            _i(0, 5, integer=False, hi_open=True),
            _i(5, 10, integer=False, lo_open=True),
        ]
        assert fractions_empty([whole], open_halves)

    def test_every_answer_agrees_with_enumeration(self):
        # With integer bounds a set of non-integers is a union of open unit intervals, so it
        # is non-empty iff it holds a half-integer. Integer and stepped ranges hold none.
        rng = random.Random(1)
        for _ in range(3000):
            pos = [
                _random_range(rng, integer=rng.random() < 0.2) for _ in range(rng.randrange(1, 4))
            ]
            neg = [_random_range(rng, integer=rng.random() < 0.4) for _ in range(rng.randrange(4))]
            halves = [Fraction(2 * k + 1, 2) for k in range(-40, 40)]
            exists = any(
                all(_holds(x, r) for r in pos) and not any(_holds(x, r) for r in neg)
                for x in halves
            )
            assert fractions_empty(pos, neg) is not exists, (pos, neg)
            found = member(pos, neg, integer=False)
            assert (found is not None) == exists, (pos, neg)

    def test_a_stepped_range_holds_no_fraction_and_excludes_none(self):
        assert fractions_empty([_i(0, 10, integer=False, step=2)], [])
        assert not fractions_empty([_i(0, 1, integer=False)], [_i(None, None, step=1)])
        assert member([_i(0, 1, integer=False)], [_i(None, None, step=1)], integer=False) == 0.5


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ({"type": "integer", "minimum": 1, "maximum": 30}, _i(1, 30)),
        ({"type": "number", "exclusiveMinimum": 0}, _i(0, None, integer=False, lo_open=True)),
        ({"type": "integer", "minimum": 1, "exclusiveMinimum": 1}, _i(1, None, lo_open=True)),
        ({"type": "integer", "multipleOf": 2}, _i(None, None, step=2)),
        ({"type": "number", "minimum": 0, "multipleOf": 5.0}, _i(0, None, integer=False, step=5)),
        ({"type": "number", "multipleOf": 0.5}, None),
        ({"type": ["integer", "null"], "minimum": 1}, None),
        ({"type": "string"}, None),
    ],
)
def test_interval_reads_a_range_schema_and_nothing_else(schema, expected):
    assert interval(schema) == expected


def test_nested_ranges_give_one_cell_per_interval_and_none_undecided():
    schemas = [
        {"type": "integer", "minimum": 1, "maximum": 500000},
        {"type": "integer", "minimum": 1, "maximum": 30},
        {"type": "integer", "minimum": 31, "maximum": 1000000},
    ]
    preds = [compile_schema(s) for s in schemas]
    ranges = {p: r for p, s in zip(preds, schemas, strict=True) if (r := interval(s)) is not None}
    a = Abstraction(preds, ranges=ranges)
    integer_cells = [c for c in a.cells if c.kind == "integer"]
    assert len(integer_cells) == 4
    assert all(c.status == "inhabited" for c in a.cells)


def test_a_stepped_range_leaves_no_cell_undecided():
    schemas = [
        {"type": "integer", "minimum": 1},
        {"type": "number", "minimum": 0, "maximum": 30},
        {"type": "integer", "minimum": 1, "maximum": 500000},
        {"type": "integer", "minimum": 5, "maximum": 30, "multipleOf": 5},
    ]
    preds = [compile_schema(s) for s in schemas]
    ranges = {p: r for p, s in zip(preds, schemas, strict=True) if (r := interval(s)) is not None}
    a = Abstraction(preds, ranges=ranges)
    assert a.counts()["undecided"] == 0


def test_ranges_prove_a_cell_empty_where_another_predicate_bears_on_it():
    # No pair settles the cell: the meet of two ranges, 1 to 30, lies inside the third, and
    # neither range alone does. The fractional step comes first, so it bears on every split
    # after it, and valgebra decides nothing through an opaque predicate; the ranges alone
    # prove the cell empty.
    schemas = [
        {"type": "number", "multipleOf": 0.25},
        {"type": "integer", "minimum": 1},
        {"type": "number", "minimum": 0, "maximum": 30},
        {"type": "integer", "minimum": 1, "maximum": 500000},
    ]
    preds = [compile_schema(s) for s in schemas]
    ranges = {p: r for p, s in zip(preds, schemas, strict=True) if (r := interval(s)) is not None}
    a = Abstraction(preds, ranges=ranges)
    inside_both_outside_third = [
        c for c in a.cells if c.kind == "integer" and {1, 2} <= c.inside and 3 not in c.inside
    ]
    assert inside_both_outside_third == []


class TestBounds:
    def test_a_float_bound_is_the_double_json_loads_returns(self):
        assert interval({"type": "integer", "minimum": 1e23}) == _i(int(1e23), None)
        tenth = _i(None, Fraction(0.1), integer=False)
        assert interval({"type": "number", "maximum": 0.1}) == tenth

    def test_a_non_finite_bound_is_not_a_range(self):
        assert interval({"type": "number", "maximum": float("inf")}) is None

    def test_the_integers_between_a_double_and_its_decimal_are_a_cell(self):
        # 1e23 parses to 99999999999999991611392, so a minimum of 1e23 admits the 8388608
        # integers below 10**23 that a minimum of 10**23 refuses.
        schemas = [{"type": "integer", "minimum": 1e23}, {"type": "integer", "minimum": 10**23}]
        preds = [compile_schema(s) for s in schemas]
        profiles = [interval(s) for s in schemas]
        ranges = {p: r for p, r in zip(preds, profiles, strict=True) if r is not None}
        a = Abstraction(preds, ranges=ranges)
        between = [c for c in a.cells if c.kind == "integer" and c.inside == frozenset({0})]
        assert len(between) == 1
        assert between[0].status == "inhabited"
        (member,) = between[0].witness
        assert preds[0].is_valid(member)
        assert not preds[1].is_valid(member)


def test_a_union_of_ranges_is_decided_a_range_at_a_time():
    window = {"type": "number", "exclusiveMinimum": 5000, "exclusiveMaximum": 5001}
    nonneg = {"type": "number", "minimum": 0}
    preds = [compile_schema({"anyOf": [{"type": "null"}, window]}), compile_schema(nonneg)]
    parts = [compile_schema({"type": "null"}), compile_schema(window)]
    w, n = interval(window), interval(nonneg)
    assert w is not None
    assert n is not None
    a = Abstraction(preds, ranges={preds[1]: n, parts[1]: w}, unions={preds[0]: parts})
    numeric = [
        (c.kind, c.inside, c.status)
        for c in a.cells
        if c.kind in {"integer", "fraction"} and 0 in c.inside
    ]
    assert numeric == [("fraction", frozenset({0, 1}), "inhabited")]


class TestSpecialNumbers:
    def test_nan_is_no_special_member_and_an_unbounded_range_holds_both_infinities(self):
        found = special_member([_i(None, None, integer=False)], [])
        assert found is not None
        assert math.isinf(found)
        assert (
            special_member([_i(None, None, integer=False)], [_i(None, None, integer=False)]) is None
        )

    def test_an_infinity_lies_past_the_open_side_alone(self):
        assert special_member([_i(0, None, integer=False)], []) == math.inf
        assert special_member([_i(None, 0, integer=False)], []) == -math.inf
        assert special_member([_i(0, 1, integer=False)], []) is None
        assert special_member([_i(None, None)], []) is None

    def test_no_number_lies_in_neither_half_line_so_that_cell_is_dropped(self):
        schemas = [{"type": "number", "minimum": 0}, {"type": "number", "maximum": 0}]
        preds = [compile_schema(s) for s in schemas]
        profiles = [interval(s) for s in schemas]
        ranges = {p: r for p, r in zip(preds, profiles, strict=True) if r is not None}
        a = Abstraction(preds, ranges=ranges)
        # Only NaN lies in neither, and NaN is a value of no schema, so no kind holds it.
        assert [c for c in a.cells if c.kind == "fraction" and not c.inside] == []


#: What each sized kind counts, its two bound keywords and a value of a given size.
SIZES = {
    "string": ("minLength", "maxLength", lambda n: "x" * n),
    "array": ("minItems", "maxItems", lambda n: [None] * n),
    "object": ("minProperties", "maxProperties", lambda n: {str(i): None for i in range(n)}),
}


def _sized(schemas, **rules):
    sets = [compile_schema(s) for s in schemas]
    lengths = {v: n for v, s in zip(sets, schemas, strict=True) if (n := length(s)) is not None}
    return sets, Abstraction(sets, lengths=lengths, **rules)


class TestSizes:
    def test_the_lengths_two_bounds_leave_none_of_hold_no_cell(self):
        # valgebra proves every string is empty, or one character long or more, and leaves the
        # same question open beside the listed words, which only enlarge the union.
        schemas = [
            {"type": "string", "minLength": 1},
            {"type": "string", "maxLength": 1000},
            {"enum": ["staged", "unstaged"]},
        ]
        sets, a = _sized(schemas)
        outside = [c for c in a.cells if c.kind == "string" and not c.inside & {0, 1}]
        assert outside == []
        assert a.counts()["undecided"] == 0
        assert all(a.cells_of(v) for v in sets)

    def test_a_cell_between_two_long_bounds_holds_a_text_built_for_it(self):
        _, a = _sized(
            [{"type": "string", "maxLength": 1000}, {"type": "string", "maxLength": 9000}]
        )
        (between,) = [c for c in a.cells if c.inside == {1}]
        assert [len(w) for w in between.witness] == [1001]

    def test_a_size_too_long_to_build_is_left_to_valgebra(self):
        _, a = _sized([{"type": "string", "minLength": 10**9}])
        (long,) = [c for c in a.cells if c.inside == {0}]
        assert long.status == "inhabited"
        assert long.witness == ()

    @pytest.mark.parametrize("kind", SIZES)
    def test_every_cell_agrees_with_enumeration(self, kind):
        # Bounds lie in [0, 6], so a value of each size to 8 falls in every cell there is.
        least, most, build = SIZES[kind]
        rng = random.Random(f"sizes:{kind}")
        for _ in range(60):
            schemas = []
            for _ in range(rng.randrange(1, 5)):
                bounds = {least: rng.randrange(7), most: rng.randrange(7)}
                kept = {k: v for k, v in bounds.items() if rng.random() < 0.6}
                schemas.append({"type": kind, **kept})
            sets, a = _sized(schemas)
            held = {frozenset(a.index(v) for v in sets if v.is_valid(build(n))) for n in range(9)}
            assert {c.inside for c in a.cells if c.kind == kind} == held

    def test_a_value_built_outside_its_cell_raises(self, monkeypatch):
        monkeypatch.setattr("valplan.abstraction.integer_member", lambda *_: 2)
        with pytest.raises(SoundnessError, match="'xx' was built for a cell it lies outside"):
            _sized([{"type": "string", "minLength": 70, "maxLength": 80}])
