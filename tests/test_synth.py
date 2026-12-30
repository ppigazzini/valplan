import random

import pytest
from valgebra_jsonschema import Unsupported
from valgebra_jsonschema.sample import Sampler

from valplan.abstraction import SoundnessError
from valplan.bench import library
from valplan.contracts import task as read_task
from valplan.contracts import tools as read_tools
from valplan.program import Call, Return, Stop, Test, render, stops
from valplan.run import ContractError, run
from valplan.synth import Planner, gaps, witnesses
from valplan.verify import verify


def _plan(library, task, *, weak=False):
    planner = Planner(library, task, witnesses(library, task))
    return planner, planner.plan(max_depth=6, weak=weak)


class TestHelpdesk:
    def test_a_linear_task_gets_the_two_call_program(self, library, tasks):
        _, program = _plan(library, tasks["ticket"])
        assert render(program) == (
            "c1 = find_customer(email=email)\n"
            "c2 = open_ticket(customer_id=c1.customer_id, subject=subject)\n"
            "return c2.ticket_id"
        )

    def test_settling_an_invoice_branches_three_ways_and_is_strong(self, library, tasks):
        planner, program = _plan(library, tasks["settle-latest-invoice"], weak=True)
        assert not planner.weak
        assert stops(program) == 0
        text = render(program)
        assert "if c2.status in ('void',):\n    return c2.status" in text
        assert "if c2.status in refund_invoice.invoice_status:" in text
        assert text.endswith("return c3.credit_note_id")

    @pytest.mark.parametrize(
        ("name", "uncovered"), [("escalate", "c2.plan"), ("vat-for-customer", "c1.country")]
    )
    def test_a_task_no_program_covers_gets_a_weak_one_naming_the_gap(
        self, library, tasks, name, uncovered
    ):
        assert _plan(library, tasks[name])[1] is None
        planner, program = _plan(library, tasks[name], weak=True)
        assert planner.weak
        assert stops(program) == 1
        assert f"stop  # {uncovered} is not covered by this program" in render(program)

    @pytest.mark.parametrize(
        "name", ["ticket", "settle-latest-invoice", "escalate", "vat-for-customer"]
    )
    def test_the_independent_verifier_proves_every_link_of_every_program(
        self, library, tasks, name
    ):
        _, program = _plan(library, tasks[name], weak=True)
        checks = verify(library, tasks[name], program)
        assert all(c.holds or c.relation == "uncovered" for c in checks)
        assert sum(c.relation == "uncovered" for c in checks) == stops(program)


def _mock(raw_tools, seed):
    def impl_for(spec):
        sampler = Sampler(spec["outputSchema"], random.Random(f"{seed}:{spec['name']}"))

        def impl(_arguments):
            drawn = sampler.draw(spec["outputSchema"], tries=200)
            assert drawn, spec["name"]
            return drawn[0]

        return impl

    return {spec["name"]: impl_for(spec) for spec in raw_tools}


class TestExecution:
    @pytest.mark.parametrize("seed", range(25))
    def test_a_strong_program_never_breaks_a_contract_whatever_the_tools_return(
        self, library, tasks, raw_tools, seed
    ):
        task = tasks["settle-latest-invoice"]
        _, program = _plan(library, task)
        answer = run(library, task, program, {"email": "ada@example.org"}, _mock(raw_tools, seed))
        assert task.goal.is_valid(answer)

    def test_a_weak_program_stops_on_its_uncovered_case(self, library, tasks, raw_tools):
        task = tasks["escalate"]
        _, program = _plan(library, task, weak=True)
        impls = _mock(raw_tools, 0)
        impls["find_customer"] = lambda _a: {
            "customer_id": "cus_abcdefgh",
            "tier": "free",
            "country": "IT",
        }
        impls["get_subscription"] = lambda _a: {
            "subscription_id": "sub_abcdefgh",
            "plan": "free",
            "status": "active",
            "seats": 1,
        }
        with pytest.raises(ContractError, match=r"no contract covers c2\.plan"):
            run(library, task, program, {"email": "ada@example.org", "subject": "help"}, impls)

    def test_a_tool_that_breaks_its_own_contract_is_named_at_the_call(
        self, library, tasks, raw_tools
    ):
        task = tasks["ticket"]
        _, program = _plan(library, task)
        impls = _mock(raw_tools, 0)
        impls["find_customer"] = lambda _a: {"customer_id": "nope", "tier": "free", "country": "IT"}
        with pytest.raises(ContractError, match="find_customer returned"):
            run(library, task, program, {"email": "ada@example.org", "subject": "help"}, impls)


def test_programs_are_made_of_known_steps(library, tasks):
    _, program = _plan(library, tasks["settle-latest-invoice"])
    assert isinstance(program[0], Call)
    assert isinstance(program[-1], Test)
    assert not any(isinstance(s, Stop) for s in program)
    assert isinstance(program[-1].other[-1], Test)
    assert isinstance(program[-1].other[-1].other[-1], Return)


class TestSyntheticLibraries:
    @pytest.mark.parametrize("n", [8, 16, 32])
    @pytest.mark.parametrize("seed", [0, 1, 2])
    def test_every_program_found_is_proven_in_full_by_the_verifier(self, n, seed):
        lib_json, spec = library(n, seed)
        lib, task = read_tools(lib_json), read_task(spec)
        program = Planner(lib, task, witnesses(lib, task)).plan(max_depth=6)
        assert program is not None
        checks = verify(lib, task, program)
        assert all(c.holds for c in checks), [c for c in checks if not c.holds]


def test_a_gap_lists_every_uncovered_value_when_the_cells_are_enumerated(library, tasks):
    planner, program = _plan(library, tasks["escalate"], weak=True)
    (gap,) = gaps(planner, program)
    assert gap.var == "c2.plan"
    assert gap.complete
    assert sorted(gap.values) == ["free", "pro"]


def test_a_stop_is_extended_by_a_deeper_continuation_on_the_same_variable():
    def tool(name, args, out):
        return {
            "name": name,
            "inputSchema": {"type": "object", "properties": args, "required": list(args)},
            "outputSchema": {"type": "object", "properties": out, "required": list(out)},
        }

    goal = {"type": "string", "pattern": "^G[0-9]{3}$"}
    k = [{"type": "string", "pattern": f"^K{i}$"} for i in range(4)]
    lib = read_tools(
        {
            "tools": [
                tool("fa", {"x": {"enum": ["a"]}}, {"g": goal}),
                tool("fb", {"x": {"enum": ["b"]}, "k": k[3]}, {"g": goal}),
                tool("k1", {"x": {"enum": ["b"]}}, {"k": k[1]}),
                tool("k2", {"k": k[1]}, {"k": k[2]}),
                tool("k3", {"k": k[2]}, {"k": k[3]}),
            ]
        }
    )
    task = read_task(
        {
            "name": "t",
            "inputs": {
                "type": "object",
                "properties": {"x": {"enum": ["a", "b", "c"]}},
                "required": ["x"],
            },
            "goal": goal,
        }
    )
    planner = Planner(lib, task, witnesses(lib, task))
    program = planner.plan(max_depth=7, weak=True)
    assert program is not None
    assert stops(program) == 1
    assert "c4 = fb(x=x, k=c3.k)" in render(program)
    (gap,) = gaps(planner, program)
    assert gap.values == ("c",)


class TestNumericPrograms:
    @pytest.mark.parametrize(("n", "seed"), [(8, 0), (8, 1), (16, 1), (32, 2)])
    def test_a_branch_the_interval_rule_proves_never_breaks_a_contract_at_run_time(self, n, seed):
        lib_json, spec = library(n, seed, "numbers")
        lib, task = read_tools(lib_json), read_task(spec)
        program = Planner(lib, task, witnesses(lib, task)).plan(max_depth=6)
        assert program is not None
        id_pattern = spec["inputs"]["properties"]["id"]["pattern"]
        start = {"id": id_pattern[1:-1].replace("[a-z0-9]{6}", "abc123"), "k": 15000}
        for trial in range(20):
            answer = run(lib, task, program, start, _mock(lib_json["tools"], f"{n}:{seed}:{trial}"))
            assert task.goal.is_valid(answer)


def test_a_nullable_range_gets_a_strong_program_that_runs_on_both_halves():
    out = {"type": "object", "properties": {"r": {"const": "r"}}, "required": ["r"]}

    def takes(name, arg):
        properties = {"x": arg}
        return {
            "name": name,
            "inputSchema": {"type": "object", "properties": properties, "required": ["x"]},
            "outputSchema": out,
        }

    window = {"type": "number", "exclusiveMinimum": 5000, "exclusiveMaximum": 5001}
    v = {"anyOf": [{"type": "null"}, window]}
    lib = read_tools(
        {
            "tools": [
                {
                    "name": "get",
                    "inputSchema": {"type": "object"},
                    "outputSchema": {"type": "object", "properties": {"v": v}, "required": ["v"]},
                },
                takes("take_null", {"type": "null"}),
                takes("take_pos", {"type": "number", "minimum": 0}),
                takes("take_int", {"type": "integer"}),
            ]
        }
    )
    task = read_task(
        {"name": "t", "inputs": {"type": "object", "properties": {}}, "goal": {"const": "r"}}
    )
    planner = Planner(lib, task, witnesses(lib, task))
    program = planner.plan()
    assert program is not None
    assert not planner.weak

    def returns(result):
        return lambda _arguments: result

    for value in (None, 5000.5):
        impls = {name: returns({"r": "r"}) for name in ("take_null", "take_pos", "take_int")}
        impls["get"] = returns({"v": value})
        assert run(lib, task, program, {}, impls) == "r"


def test_a_pattern_listing_the_words_of_an_enum_needs_no_test_before_it():
    # A string `enum` and an anchored `pattern` of its words are one set, so the result lies in
    # the argument whole.
    key = {"type": "integer"}
    ident = {"type": "string", "pattern": "^t_[0-9]+$"}

    def record(**properties):
        return {"type": "object", "properties": properties, "required": list(properties)}

    listed = {"type": "string", "pattern": "^(pro|free)$"}
    lib = read_tools(
        {
            "tools": [
                {"name": "look", "inputSchema": record(q=key), "outputSchema": record(tier=listed)},
                {
                    "name": "open",
                    "inputSchema": record(tier={"enum": ["free", "pro"]}),
                    "outputSchema": record(id=ident),
                },
            ]
        }
    )
    task = read_task({"name": "t", "inputs": record(q=key), "goal": ident})
    planner, program = _plan(lib, task, weak=True)
    assert not planner.weak
    assert render(program) == "c1 = look(q=q)\nc2 = open(tier=c1.tier)\nreturn c2.id"
    assert all(c.holds for c in verify(lib, task, program))


def test_a_required_key_outside_properties_is_an_argument_of_any_value():
    out = {"type": "object", "properties": {"r": {"const": "r"}}, "required": ["r"]}
    needs_token = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "required": ["a", "token"],
    }
    lib = read_tools({"tools": [{"name": "f", "inputSchema": needs_token, "outputSchema": out}]})
    inputs = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    task = read_task({"name": "t", "inputs": inputs, "goal": {"const": "r"}})
    # The input schema requires `token` and constrains it no further, so any value fills it.
    assert lib[0].plain
    assert [s.name for s in lib[0].args] == ["a", "token"]
    program = Planner(lib, task, witnesses(lib, task)).plan()
    assert program is not None
    assert not [c for c in verify(lib, task, program) if not c.holds]


def test_the_recheck_refuses_a_binding_outside_its_argument(library, tasks):
    # The search binds only what the cells prove; pruning and sinking do not, so the
    # program is checked again, and a binding outside its argument is a soundness failure.
    planner = Planner(library, tasks["ticket"], witnesses(library, tasks["ticket"]))
    program = (Call("c1", "find_customer", (("email", "subject"),)), Return("c1.customer_id"))
    with pytest.raises(SoundnessError, match=r"find_customer\.email bound to subject outside it"):
        planner._recheck(program, planner.start)


class TestRunnerContracts:
    @staticmethod
    def _library():
        out = {
            "type": "object",
            "properties": {"id": {"type": "string"}, "tier": {"enum": ["pro", "free"]}},
            "required": ["id"],
            "additionalProperties": False,
            "dependentRequired": {"tier": ["id"]},
            "allOf": [{"properties": {"id": {"maxLength": 6}}}],
        }
        inputs = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}
        lib = read_tools({"tools": [{"name": "get", "inputSchema": inputs, "outputSchema": out}]})
        task = read_task({"name": "t", "inputs": inputs, "goal": {"type": "string"}})
        program = (Call("c1", "get", (("q", "q"),)), Return("c1.id"))
        return lib, task, program

    @pytest.mark.parametrize(
        ("result", "broken"),
        [
            ({"id": "cus_ab", "extra": 1}, "*: additionalProperties"),
            ({"id": "cus_abc"}, "id: maxLength 6"),
            ({"id": 5, "tier": "gold"}, 'id: type string; tier: enum ["pro", "free"]'),
            ({"tier": "pro"}, "id: required"),
        ],
    )
    def test_a_result_outside_its_output_schema_is_named_at_the_call_and_the_keyword(
        self, result, broken
    ):
        lib, task, program = self._library()
        with pytest.raises(ContractError) as raised:
            run(lib, task, program, {"q": "x"}, {"get": lambda _a: result})
        assert str(raised.value) == f"get returned {result!r}, outside its output schema: {broken}"

    def test_a_missing_input_is_named(self):
        lib, task, program = self._library()
        with pytest.raises(ContractError, match="input q is missing"):
            run(lib, task, program, {}, {"get": lambda _a: {"id": "a"}})

    def test_an_input_outside_its_schema_is_named(self):
        lib, task, program = self._library()
        with pytest.raises(ContractError, match="input q=5 is outside its schema"):
            run(lib, task, program, {"q": 5}, {"get": lambda _a: {"id": "a"}})

    def test_an_argument_record_outside_the_input_schema_is_named_before_the_call(self):
        lib, task, _ = self._library()
        program = (Call("c1", "get", (("q", "w"),)), Return("c1.id"))
        called = []
        with pytest.raises(ContractError, match=r"outside its input schema: q: type string$"):
            run(lib, task, program, {"q": "x", "w": 5}, {"get": called.append})
        assert not called

    def test_an_answer_outside_the_goal_is_named(self):
        lib, _, program = self._library()
        inputs = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}
        task = read_task({"name": "t", "inputs": inputs, "goal": {"const": "other"}})
        with pytest.raises(ContractError, match="answer 'a' is outside the goal"):
            run(lib, task, program, {"q": "x"}, {"get": lambda _a: {"id": "a"}})

    def test_a_program_that_ends_without_a_return_is_named(self):
        lib, task, _ = self._library()
        with pytest.raises(ContractError, match="ended without a return"):
            run(
                lib,
                task,
                (Call("c1", "get", (("q", "q"),)),),
                {"q": "x"},
                {"get": lambda _a: {"id": "a"}},
            )


class TestNames:
    def test_a_tool_name_with_dots_plans(self):
        out = {"type": "object", "properties": {"r": {"const": "r"}}, "required": ["r"]}

        def takes(name, arg):
            properties = {"x": arg}
            return {
                "name": name,
                "inputSchema": {"type": "object", "properties": properties, "required": ["x"]},
                "outputSchema": out,
            }

        lib = read_tools(
            {
                "tools": [
                    takes("billing.small", {"type": "integer", "maximum": 9}),
                    takes("billing.large", {"type": "integer", "minimum": 10}),
                ]
            }
        )
        inputs = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
        task = read_task({"name": "t", "inputs": inputs, "goal": {"const": "r"}})
        planner = Planner(lib, task, witnesses(lib, task))
        program = planner.plan()
        assert program is not None
        assert not planner.weak
        assert not [c for c in verify(lib, task, program) if c.relation == "not_subset"]

    def test_two_tools_of_one_name_are_refused(self):
        def named(arg):
            schema = {"type": "object", "properties": {"x": arg}, "required": ["x"]}
            return {"name": "f", "inputSchema": schema}

        with pytest.raises(Unsupported, match="two tools are named 'f'"):
            read_tools({"tools": [named({"type": "string"}), named({"type": "integer"})]})
        # A library joined from two servers' listings can hold the name twice too.
        joined = [
            *read_tools({"tools": [named({"type": "string"})]}),
            *read_tools({"tools": [named({"type": "integer"})]}),
        ]
        task = read_task({"name": "t", "inputs": {"type": "object"}, "goal": True})
        with pytest.raises(Unsupported, match="two tools are named 'f'"):
            Planner(joined, task)

    def test_two_arguments_spelled_alike_are_refused(self):
        def takes(name, arg):
            schema = {"type": "object", "properties": {arg: {"type": "string"}}}
            return {"name": name, "inputSchema": schema}

        with pytest.raises(Unsupported, match=r"'a\.b\.c' names an argument of 'a' and of 'a\.b'"):
            read_tools({"tools": [takes("a", "b.c"), takes("a.b", "c")]})

    def test_an_input_named_like_a_result_is_refused(self):
        inputs = {
            "type": "object",
            "properties": {"c1.id": {"type": "string"}},
            "required": ["c1.id"],
        }
        with pytest.raises(ValueError, match=r"no program spells its input 'c1\.id'"):
            read_task({"name": "t", "inputs": inputs, "goal": True})


class TestKeywordRecords:
    def test_a_tool_records_the_opaque_and_ignored_keywords_of_both_schemas(self):
        (t,) = read_tools(
            {
                "tools": [
                    {
                        "name": "t",
                        "inputSchema": {"type": "object", "properties": {"x": {"x-label": 1}}},
                        "outputSchema": {
                            "type": "object",
                            "properties": {"r": {"type": "array", "uniqueItems": True}},
                            "x-note": 1,
                        },
                    }
                ]
            }
        )
        assert t.opaque == {"uniqueItems"}
        assert t.ignored == {"x-label", "x-note"}

    def test_a_tool_records_a_bound_its_draft_ignores_beside_a_reference(self):
        # Draft-07 reads nothing beside a `$ref` (draft-07 core, section 8.3), so the speed is any
        # number and its `maximum` is recorded as a keyword that caps nothing.
        speed = {"$ref": "#/definitions/speed", "maximum": 0.5}
        schema = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": {"speed": speed},
            "required": ["speed"],
            "definitions": {"speed": {"type": "number"}},
        }
        (t,) = read_tools({"tools": [{"name": "walk", "inputSchema": schema}]})
        assert t.ignored == {"maximum"}
        assert t.arg("speed").schema.is_valid(9)

    def test_a_tool_records_a_keyword_that_asserts_nothing_without_another(self):
        # Draft 2020-12 reads a `then` beside no `if` as no assertion (Core, section 10.2.2.2).
        schema = {
            "type": "object",
            "properties": {"n": {"type": "integer", "then": {"maximum": 5}}},
        }
        (t,) = read_tools({"tools": [{"name": "walk", "inputSchema": schema}]})
        assert t.ignored == {"then"}
        assert t.arg("n").schema.is_valid(9)

    def test_a_resource_inside_a_schema_is_read_in_the_draft_it_declares(self):
        # A draft-07 resource reads nothing beside its `$ref`, so its `maximum` caps nothing.
        speed = {
            "$id": "https://example.org/speed",
            "$schema": "http://json-schema.org/draft-07/schema#",
            "allOf": [{"$ref": "#/definitions/any", "maximum": 0.5}],
            "definitions": {"any": {"type": "number"}},
        }
        schema = {"type": "object", "properties": {"speed": speed}, "required": ["speed"]}
        (t,) = read_tools({"tools": [{"name": "walk", "inputSchema": schema}]})
        assert t.ignored == {"maximum"}
        assert t.arg("speed").schema.is_valid(9)

    @pytest.mark.parametrize("applicator", ["anyOf", "oneOf", "allOf"])
    def test_a_tool_records_an_ignored_bound_inside_a_branch(self, applicator):
        speed = {applicator: [{"$ref": "#/definitions/speed", "maximum": 0.5}]}
        schema = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": {"speed": speed},
            "definitions": {"speed": {"type": "number"}},
        }
        (t,) = read_tools({"tools": [{"name": "walk", "inputSchema": schema}]})
        assert t.ignored == {"maximum"}


class TestDegenerateContracts:
    @staticmethod
    def _tool(name, args, out):
        return {
            "name": name,
            "inputSchema": {"type": "object", "properties": args, "required": list(args)},
            "outputSchema": {"type": "object", "properties": out, "required": list(out)},
        }

    @pytest.mark.parametrize(
        "empty",
        [
            {"type": "string", "minLength": 5, "maxLength": 2},
            {"type": "integer", "minimum": 5, "maximum": 3},
            {"type": "integer", "exclusiveMinimum": 1, "exclusiveMaximum": 2},
            {"type": "integer", "multipleOf": 6, "minimum": 1, "maximum": 5},
        ],
    )
    def test_a_result_that_admits_no_value_is_refused(self, empty):
        with pytest.raises(Unsupported, match="admits no value"):
            read_tools({"tools": [self._tool("broken", {"x": {"type": "string"}}, {"g": empty})]})

    @pytest.mark.parametrize(
        "empty",
        [
            {"type": "integer", "multipleOf": 10**18, "minimum": 1, "maximum": 10**18 - 1},
            {"type": "integer", "multipleOf": 10**18, "minimum": -(10**18) + 1, "maximum": -1},
            {"type": "number", "multipleOf": 10**18, "minimum": 1, "maximum": 10**18 - 1},
        ],
    )
    def test_a_result_only_the_cells_prove_empty_is_refused(self, empty):
        # valgebra leaves a step of 10**18 open, so the contract reads. Interval arithmetic
        # decides it, and a program returning the result would be accepted for any goal.
        lib = read_tools({"tools": [self._tool("broken", {"x": {"type": "string"}}, {"g": empty})]})
        inputs = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
        task = read_task({"name": "t", "inputs": inputs, "goal": {"const": "never"}})
        with pytest.raises(Unsupported, match="result 'g' admits no value"):
            Planner(lib, task, witnesses(lib, task))

    def test_an_input_only_the_cells_prove_empty_is_refused(self):
        empty = {"type": "integer", "multipleOf": 10**18, "minimum": 1, "maximum": 10**18 - 1}
        inputs = {"type": "object", "properties": {"n": empty}, "required": ["n"]}
        task = read_task({"name": "t", "inputs": inputs, "goal": {"const": "never"}})
        with pytest.raises(Unsupported, match="input 'n' admits no value"):
            Planner([], task)

    def test_a_test_whose_branch_only_returns_the_tested_value_is_not_made(self):
        g = {"type": "string", "pattern": "^G[0-9]{3}$"}
        y = {"type": "string", "pattern": "^Y$"}
        lib = read_tools({"tools": [self._tool("use", {"g": g}, {"y": y})]})
        inputs = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
        task = read_task({"name": "t", "inputs": inputs, "goal": g})
        assert Planner(lib, task, witnesses(lib, task)).plan(weak=True) is None


def test_a_then_branch_makes_the_call_only_it_needs_within_the_depth():
    # Each branch's guarded tool needs a second argument only a no-argument call makes.
    # Made before the test, that call would lengthen the other path to 7 steps.
    def tool(name, args, out):
        return {
            "name": name,
            "inputSchema": {"type": "object", "properties": args, "required": list(args)},
            "outputSchema": {"type": "object", "properties": out, "required": list(out)},
        }

    def pat(prefix):
        return {"type": "string", "pattern": f"^{prefix}_[a-z]{{3}}$"}

    goal = {"type": "string", "pattern": "^G[0-9]{3}$"}
    specs = [tool("mkP", {}, {"p": pat("P")}), tool("mkQ", {}, {"q": pat("Q")})]
    for side, other, x in (("A", "p", "a"), ("B", "q", "b")):
        specs.append(
            tool(f"{side}1", {"x": {"const": x}, other: pat(other.upper())}, {"k": pat(f"{side}1")})
        )
        specs.append(tool(f"{side}2", {"k": pat(f"{side}1")}, {"k": pat(f"{side}2")}))
        specs.append(tool(f"{side}3", {"k": pat(f"{side}2")}, {"k": pat(f"{side}3")}))
        specs.append(tool(f"{side}4", {"k": pat(f"{side}3")}, {"g": goal}))
    lib = read_tools({"tools": specs})
    inputs = {"type": "object", "properties": {"x": {"enum": ["a", "b"]}}, "required": ["x"]}
    task = read_task({"name": "depth", "inputs": inputs, "goal": goal})
    planner = Planner(lib, task, witnesses(lib, task))
    program = planner.plan(max_depth=6)
    assert program is not None
    assert not planner.weak
    assert isinstance(program[0], Test)


_ID = {"type": "string", "pattern": "^cus_[a-z]{4}$"}
_NAME = {"type": "string", "pattern": "^N[a-z]+$"}
_QUERY = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}


class TestResultShapes:
    def _plan_and_run(self, specs, impls):
        lib = read_tools({"tools": specs})
        task = read_task({"name": "t", "inputs": _QUERY, "goal": _NAME})
        planner = Planner(lib, task, witnesses(lib, task))
        program = planner.plan()
        assert program is not None
        assert not planner.weak
        assert run(lib, task, program, {"q": "x"}, impls) == "Nada"
        return render(program)

    def _get(self):
        args = {"type": "object", "properties": {"id": _ID}, "required": ["id"]}
        out = {"type": "object", "properties": {"name": _NAME}, "required": ["name"]}
        return {"name": "get", "inputSchema": args, "outputSchema": out}

    def test_a_result_that_is_no_object_is_bound_whole(self):
        find = {"name": "find", "inputSchema": _QUERY, "outputSchema": _ID}
        shown = self._plan_and_run(
            [find, self._get()], {"find": lambda _a: "cus_abcd", "get": lambda _a: {"name": "Nada"}}
        )
        assert "get(id=c1.$)" in shown

    def test_a_nested_required_field_is_a_slot_of_its_own(self):
        customer = {"type": "object", "properties": {"id": _ID}, "required": ["id"]}
        out = {"type": "object", "properties": {"customer": customer}, "required": ["customer"]}
        find = {"name": "find", "inputSchema": _QUERY, "outputSchema": out}
        impls = {
            "find": lambda _a: {"customer": {"id": "cus_abcd"}},
            "get": lambda _a: {"name": "Nada"},
        }
        assert "get(id=c1.customer.id)" in self._plan_and_run([find, self._get()], impls)

    def test_a_contract_rooted_in_a_reference_is_read_through_it(self):
        args = {"type": "object", "$ref": "#/definitions/Args", "definitions": {"Args": _QUERY}}
        out = {
            "$ref": "#/definitions/Out",
            "definitions": {
                "Out": {"type": "object", "properties": {"name": _NAME}, "required": ["name"]}
            },
        }
        lib = read_tools({"tools": [{"name": "f", "inputSchema": args, "outputSchema": out}]})
        assert [s.name for s in lib[0].args] == ["q"]
        assert [r.name for r in lib[0].results] == ["name"]

    @pytest.mark.parametrize(
        "args",
        [
            {"$ref": "#/definitions/Args", "definitions": {"Args": _QUERY}},
            {**_QUERY, "type": ["object"]},
        ],
    )
    def test_arguments_whose_root_does_not_state_the_object_type_are_refused(self, args):
        # The MCP SDK client refuses such a listing, so no client's caller is shown the tool.
        with pytest.raises(Unsupported, match='does not state type: "object"'):
            read_tools({"tools": [{"name": "f", "inputSchema": args}]})

    def test_two_result_paths_read_alike_are_refused(self):
        inner = {"type": "object", "properties": {"id": _ID}, "required": ["id"]}
        props = {"customer": inner, "customer.id": _ID}
        out = {"type": "object", "properties": props, "required": ["customer", "customer.id"]}
        with pytest.raises(Unsupported, match="read alike"):
            read_tools({"tools": [{"name": "f", "inputSchema": _QUERY, "outputSchema": out}]})
