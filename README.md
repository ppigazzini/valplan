# valplan

Plans for tool-using agents in which every call is proven well-typed. MCP tool contracts
(JSON Schema) are compiled into sets that [valgebra](https://github.com/ppigazzini/valgebra)
decides inclusion and emptiness over; the Boolean algebra those sets generate is cut into
finitely many cells; and a planner searches the cells for a program of tool calls and
static type tests on values that reaches the goal whatever values inside their output
schemas the tools return.

Every link of a program is an inclusion between two sets. The planner takes one only on a
proof; the verifier checks each link of a program again, by valgebra alone, and reports it
proven, refuted or undecided. A program proposed elsewhere -- by hand or by a language
model -- is checked link by link the same way. A task no program covers gets a weak program
whose stops name the values left uncovered.

## What it does

| step | how | where |
|---|---|---|
| Compile | JSON Schema draft 2020-12, and drafts 07, 06 and 04 through an upgrade, to valgebra sets over the JSON values `json.loads` returns, keyword by keyword; every valgebra name and recipe in one boundary module | [`valgebra_jsonschema`](https://github.com/ppigazzini/valgebra-jsonschema), `valplan/_valgebra.py` |
| Abstract | the cells of the Boolean algebra of every argument, result, input and goal schema; empty cells proven empty by valgebra, by enumeration of listed values or by interval arithmetic, inhabited cells proven by a member value or by valgebra | `valplan/abstraction.py`, `valplan/ranges.py` |
| Plan | the tools the goal can be reached through, then strong planning over the cells: calls whose every argument is a proven subtype, and tests that branch on a value's type, on the values a tool lists and on the keys its result may lack; a weak program with named gaps where no strong one exists | `valplan/reach.py`, `valplan/synth.py` |
| Verify | every inclusion a program depends on, asked of valgebra alone by valgebra-planning's verifier, without the cells or the search; a refuted link comes with a value outside it where one of the examples given is one | `valplan/verify.py` |
| Run | the program on concrete values, each argument and result checked against its contract | `valplan/run.py` |

## Results

```bash
uv run python tools/case.py examples/helpdesk --check docs/studies/helpdesk.json
uv run python tools/bench.py --check docs/studies/bench.json
uv run python tools/census.py --check docs/studies/census.json
uv run python tools/planners.py --check docs/studies/planners.json
uv run python tools/random_libraries.py --check docs/studies/random.json
uv run python tools/reference.py --check docs/studies/reference.json
uv run python tools/typings.py --check docs/studies/typings.json
uv run python tools/rules.py --check docs/studies/rules.json
```

- **The compiler** is [`valgebra-jsonschema`](https://github.com/ppigazzini/valgebra-jsonschema),
  which publishes its counts against the official test suite, real-world schemas and a suite of
  labeled inclusions.
- **Helpdesk case study** (10 MCP tools, 4 tasks): 20 to 37 cells per task, none of them
  undecided. Two tasks get strong programs, one branching three ways on an invoice's
  status; the verifier proves every check of both (4 of 4, 10 of 10). The other two get
  weak programs that test before they call and whose stop names what is uncovered:
  `c2.plan in {'pro', 'free'}` for escalation, example countries for VAT.
- **Synthetic libraries of 8 to 256 tools**, two families of 3 seeds each, a planted chain ending in
  a branch: a program is found in all 36, and none has an undecided cell. With string identifiers
  and an enum status the verifier proves every check; at 256 tools, up to 87 predicates make up to
  89 cells. With integer quotas and measures the program branches on a measure range, up to 571
  predicates make up to 941 cells, and the verifier proves every check; 80 runs against tools
  returning random values inside their output schemas break no contract.
- **The seven MCP reference servers** (70 tools, their listings stored): read through
  [`valgebra-planning`](https://github.com/ppigazzini/valgebra-planning)'s contract reader, 34
  carry an `outputSchema`; cut as its planner cuts them, they give 94 cells, none undecided.
- **Two planners on one verifier**: on 35 tasks, helpdesk, the parcels' four with no rule and
  each planner's own synthetic family, valplan finds the kind of program valgebra-planning finds,
  strong on 31 and weak on 4, with no more stops or cells and fewer states expanded on each, and
  every link of every program found is proven.
- **2100 random libraries**: valplan finds as strong a program as valgebra-planning on each and a
  stronger one on 52. On simulated tools its programs reach the goal in 110879 runs to
  103807 of 178200, more often on 189 libraries and less often on 13.
- **An exact reference**: the answer set solver clingo decides which of those tasks have a program
  of any length. valplan finds every strong one, 31 of 31 and 359 of 359, and 532 of the random
  libraries' 583 weak ones, where valgebra-planning finds 480; a deeper search finds the other 51.
- **What the types decide**: the same search over the types a schema has in TypeScript or Python
  finds 1662 programs on the random libraries, and 1278 of them are unsound; over the sets it finds
  891, all sound.

## Running

```bash
uv sync
uv run python tools/case.py examples/helpdesk      # plan, verify and print every task
uv run pytest
uv run ruff check && uv run ruff format --check && uv run ty check
uv run python tools/check_markdown.py
```

See [`docs/`](docs/README.md) for the method, the compiler's semantics, the results and
their limits.

## Citing

[doi:10.5281/zenodo.23686600](https://doi.org/10.5281/zenodo.23686600) cites every
version; version 0.0.1 is
[doi:10.5281/zenodo.23686601](https://doi.org/10.5281/zenodo.23686601).
[`CITATION.cff`](CITATION.cff) holds the record, and [`CHANGELOG.md`](CHANGELOG.md) what each
version changed.

## License

Apache-2.0. See [`LICENSE`](LICENSE).
