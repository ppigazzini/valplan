# Results

Every number below is printed by a committed command and recorded as counts in
[`studies/`](studies/); each tool's `--check` reruns it.

The compiler's counts are [valgebra-jsonschema's](https://github.com/ppigazzini/valgebra-jsonschema/blob/main/docs/results.md).

## The helpdesk library

```bash
uv run python tools/case.py examples/helpdesk --check docs/studies/helpdesk.json
```

10 MCP tools, 4 tasks, programs searched to depth 6.

| task | cells (inhabited / undecided) | program | calls | tests | stops | proven |
|---|---|---|---:|---:|---:|---|
| ticket | 37 (37 / 0) | strong | 2 | 0 | 0 | 4 of 4 |
| settle-latest-invoice | 23 (23 / 0) | strong | 3 | 2 | 0 | 10 of 10 |
| escalate | 37 (37 / 0) | weak | 4 | 2 | 1 | 12 of 13 |
| vat-for-customer | 20 (20 / 0) | weak | 2 | 1 | 1 | 3 of 4 |

- The predicates number 11 to 27 per task, so the minterms number up to 2^27; the cells
  number 20 to 37, every one proven inhabited by a member. Only the tools a program for the task
  can call to some end are cut, and only the values one can read.
- Both strong programs verify in full under valgebra-planning's verifier. Each weak program's
  one unproven check is its stop. `escalate` takes the customer's tier and, where no tier
  listed is escalated, the plan of the subscription, which lists the same words: it stops on
  `c2.plan in {'pro', 'free'}`, the complete list, since `plan` is an enum. `vat-for-customer`
  stops on countries outside the six `vat_rate` lists, shown by example, since a country is a
  pattern.
- The hand-written chain in `examples/helpdesk/naive-escalate.json`, which escalates every
  customer, is refuted at one binding, `c1.tier <= escalate.tier`, `not_subset` with the value
  `'free'`. `escalate`'s input constrains each argument alone, so its argument record holds
  once each argument does, and no link asks it apart.
- `tests/test_synth.py` runs the strong `settle-latest-invoice` program 25 times against
  mock tools that return random values valid for their output schemas: no contract is
  broken and every answer lies in the goal.

## Synthetic libraries

```bash
uv run python tools/bench.py --check docs/studies/bench.json
```

Libraries of 8 to 256 tools from `valplan/bench.py`, 3 seeds per size, two families. In
both a planted chain ends in two finishing tools that split a value, so every strong
program tests it; the other tools are distractors over random entities.

**Strings**: identifiers are disjoint patterns and the split value an enum status.

| tools | predicates | cells | undecided | found | proven | expanded (3 seeds) |
|---:|---:|---:|---:|---|---|---|
| 8 | 10 to 13 | 15 to 17 | 0 | 3 of 3 | every check | 8, 8, 9 |
| 16 | 15 | 17 to 18 | 0 | 3 of 3 | every check | 8, 8, 9 |
| 32 | 13 to 19 | 17 to 21 | 0 | 3 of 3 | every check | 9, 10, 12 |
| 64 | 28 to 31 | 30 to 33 | 0 | 3 of 3 | every check | 6, 10, 11 |
| 128 | 46 to 52 | 48 to 54 | 0 | 3 of 3 | every check | 9, 10, 10 |
| 256 | 79 to 87 | 81 to 89 | 0 | 3 of 3 | every check | 9, 10, 11 |

**Numbers**: every tool also takes a quota (an integer range in 10000 to 20000) and
returns a measure (a range in 0 to 1000); the finishing tools split the measure at 500, and
every distractor's measure straddles 500.

| tools | predicates | cells | undecided | found | proven | expanded (3 seeds) |
|---:|---:|---:|---:|---|---|---|
| 8 | 16 to 20 | 24 to 32 | 0 | 3 of 3 | every check | 8, 9, 11 |
| 16 | 35 to 38 | 62 to 65 | 0 | 3 of 3 | every check | 4, 4, 6 |
| 32 | 67 to 74 | 122 to 131 | 0 | 3 of 3 | every check | 5, 8, 12 |
| 64 | 136 to 144 | 239 to 260 | 0 | 3 of 3 | every check | 4, 7, 15 |
| 128 | 271 to 290 | 474 to 507 | 0 | 3 of 3 | every check | 8, 15, 21 |
| 256 | 566 to 571 | 918 to 941 | 0 | 3 of 3 | every check | 15, 17, 18 |

- Cells grow with the predicates, not with the minterms: the identifiers' patterns are
  pairwise disjoint and decided once per pair, and the numeric cells are decided by
  interval arithmetic.
- A state is expanded where its calls and tests are tried: the search expands 4 to 21 at every
  size, since a state from which more steps are needed than the depth leaves is not expanded.
- Every check of a numeric program is proven, its *else* branch's too: the measure narrowed
  to `[0, 1000]` minus `[0, 499]`, bound to an argument of `[500, 1000]`, is a complement of an
  integer range whose float spelling is admitted, which valgebra decides. `tests/test_synth.py`
  runs four of these programs 20 times each against tools returning random values inside their
  output schemas: no contract is broken.
- Some programs have fewer than 4 calls: a distractor happens to shorten the chain.
- Building the abstraction dominates the run time, which `tools/bench.py` prints beside
  the counts and does not record: under 1 s for 256 string tools and 6 to 14 s for 256 numeric
  tools, one library at a time (`--jobs 1`), where no search takes more than 0.1 s. A candidate
  value settles most splits and refutes most relations between the 571 predicates before valgebra
  is asked. The libraries run in parallel, one per core by default.

## Real servers

```bash
uv run --no-sync python tools/census.py --check docs/studies/census.json
```

The seven official MCP reference servers, each pinned to one release (`SERVERS` in
`tools/census.py`), list 70 tools, stored as listed under `examples/census/` beside the license
they carry. valgebra-planning's contract reader reads every one through valgebra-jsonschema,
and 34 carry an `outputSchema`, which is 13 distinct schemas, 17 of filesystem's 18 being one
text wrapper. Of the 135 arguments, 72 carry a bare type and nothing more. Cut into cells
together, as valgebra-planning's planner cuts them (its `predicates` and `abstract`), the 43
predicates give 94 cells, none undecided: each cell no member is found in is proven inhabited by
valgebra, which refutes its inclusion in the empty set. The cut asks valgebra 691 relations.

Array cells are 63 of the 94, and one result makes 28 of them: the list of changed files that
git's `git_diff_summary` returns splits 28 of the 35 array cells the other tools give, each
holding lists of changed files and lists of something else. Without that tool the other 69 give
41 predicates and 65 cells.

The count reads the stored listings, with no network, so it is in the gate. A pinned server is
not a pinned listing: its dependencies resolve when it starts and its SDK writes the schemas, so
`tools/census.py --refresh --check docs/studies/census.json` reads the servers again, names each
listing that is not the stored one, and fails where a count moved. A moved count, or a new
release of a server, is a new study.

## Two planners

```bash
uv run --no-sync python tools/planners.py --check docs/studies/planners.json
```

valplan's planner and valgebra-planning's run on the same tasks, both to depth 6 and the first
16 bindings of a call, over contracts valgebra-planning's reader reads, and valgebra-planning's
verifier judges every program either finds. Every link of every program found is proven.

| tasks | valplan | valgebra-planning | cells, valplan | cells, valgebra-planning | states expanded, valplan | states expanded, valgebra-planning |
|---|---|---|---|---|---|---|
| helpdesk, 4 | 2 strong, 2 weak | 2 strong, 2 weak | 20 to 37 | 20 to 38 | 2 to 199 | 3 to 692 |
| parcels, the 4 with no rule | 2 strong, 2 weak | 2 strong, 2 weak | 11 to 18 | 11 to 18 | 2 to 26 | 3 to 30 |
| valplan's strings, 8 to 128 tools, 9 | 9 strong | 9 strong | 15 to 54 | 15 to 54 | 8 to 12 | 16 to 26 |
| valplan's numbers, 8 to 128 tools, 9 | 9 strong | 9 strong | 24 to 507 | 24 to 507 | 5 to 21 | 9 to 46 |
| valgebra-planning's chain, 8 to 128 tools, 9 | 9 strong | 9 strong | 12 | 12 | 4 | 10 |

- **valplan's program is no weaker on any of the 35 tasks**: strong on the same 31, weak on the
  same 4, and with no more stops on each. On `escalate` it stops once where valgebra-planning
  stops three times. `tests/test_reach.py` holds each row of the study to it.
- **It expands fewer states on every task and cuts no more cells**: fewer cells on two of the
  helpdesk's tasks and as many on the other 33. Both planners drop first every tool the goal
  cannot be reached through, so the cut of the chain family stays at 12 cells at every size.
- **Each family was written by one planner's author**, so a comparison holds on these sets
  alone. A failure to find a strong program is the search's under the bounds and certifies
  nothing; a found program is proven link by link.

Over the census's 70 tools, for a task taking a string to a string, each planner's own cut:
valgebra-planning's 43 predicates give 94 cells, none undecided, as the census reads them;
valplan's 27 give 78 cells, none undecided. valplan cuts no argument a call may leave out and no
result that meets neither the goal nor an argument, so the two cut different predicates and the
counts are each cut's, not a measure of one rule.

## Random libraries

```bash
uv run --no-sync python tools/random_libraries.py --check docs/studies/random.json
```

700 random libraries of 3 to 8 tools in each of three families, both planners at depth 5. The
seeds start at 1000000 and valplan's choices among programs are tried on lower ones, so no choice
is fitted to a library counted here. In
`required` a tool's result carries every field, in `optional` it may lack some, and in `related`
it may also hold a record or `null`, or relate two keys by an `anyOf` or a `oneOf`. *Stronger* and
*weaker* count the libraries whose program is of a better or a worse kind than
valgebra-planning's, strong before weak before none. Each program found then runs 200 times on
simulated tools, which answer a call with a value drawn from the output schema, the same for both
programs, and the last columns count the runs that reach the goal.

| family | libraries | no program | same kind | stronger | weaker | reaches the goal more often | as often | less often | runs reaching it, valplan | runs reaching it, valgebra-planning | runs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| required | 700 | 400 | 281 | 19 | 0 | 62 | 233 | 5 | 39601 | 36996 | 60000 |
| optional | 700 | 405 | 278 | 17 | 0 | 66 | 223 | 6 | 34652 | 32215 | 59000 |
| related | 700 | 404 | 280 | 16 | 0 | 61 | 233 | 2 | 36626 | 34596 | 59200 |

- **No library gets a weaker program from valplan**, and 52 of the 891 either planner finds a
  program for get a stronger one, a weak program where valgebra-planning finds none. Every link of
  every program is proven, and no run breaks a contract.
- **valplan's programs reach the goal in more runs**, 110879 to 103807 of 178200. A weak program
  goes on past a stop wherever a test of a value a tool reported leads further, and of the weak
  programs as shallow valplan takes the one whose stops leave the fewest values uncovered.
- **On 13 libraries they reach it less often**, and on 189 more often. Two weak programs stop on
  different values, no schema says which of them a tool gives more often, and each planner ranks
  them by a rule of its own.
- **The answers are drawn, not observed**: a share of runs measures what the schemas admit, and says
  nothing of how often a real tool gives each value.

## An exact reference

```bash
uv run --no-sync python tools/reference.py --check docs/studies/reference.json
```

Both planners search to a depth, so what neither finds may still exist. The answer set solver clingo
(Gebser, Kaminski, Kaufmann and Schaub 2019) decides whether a task has a program of any length. A
call takes no value away, so a strong program exists exactly where no choice of one answer for each
tool keeps the goal out of reach, and the solver is asked for such a choice. The encoding,
`tools/reference.py`, reads valplan's cells of every tool of a library and none of its search.

| tasks | the best program there is | tasks | found by valplan | found by valgebra-planning |
|---|---|---:|---:|---:|
| the planners study, 35 | strong | 31 | 31 | 31 |
| the planners study, 35 | weak | 4 | 4 | 4 |
| the planners study, 35 | none | 0 | 0 | 0 |
| random libraries, 2100 | strong | 359 | 359 | 359 |
| random libraries, 2100 | weak | 583 | 532 | 480 |
| random libraries, 2100 | none | 1158 | 1158 | 1158 |

- **valplan finds every strong program there is**, 31 of 31 and 359 of 359, and calls no other
  program strong. So does valgebra-planning.
- **It finds 532 of the 583 random libraries' weak programs, and valgebra-planning 480.** Each of
  the 51 it misses at depth 5 it finds at a depth of 13 or less, so the depth bound is the one thing
  it misses a program for.
- **The reference shares the cells**, so it measures the search and not the abstraction: a cell cut
  wrong would mislead both. The study counts the undecided cells of these tasks, and there is none.

## What the types decide

```bash
uv run --no-sync python tools/typings.py --check docs/studies/typings.json
```

One search, valplan's, over four typings of the same tools. *Names* chain tools as a registry of
named types does: a value fits an argument of the same schema alone. *Language types* are what a
schema leaves in TypeScript or in a Python signature: its kind, its literals, its unions and its
records, with no pattern, bound or length. Under those the shortest program from a text to a text
returns the text, so a row apart has a program make a call first. *Sets* are the schemas themselves.
Every program is then judged on the contracts as they are: it is *sound* where valgebra-planning's
verifier proves each link, and each runs 200 times on simulated tools that refuse an argument
outside their contract.

| tasks | types | programs | sound | strong and sound, of those called strong | links not proven | runs reaching the goal | runs breaking a contract | runs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| the planners study, 35 | names | 10 | 10 | 10 of 10 | 0 of 48 | 2000 | 0 | 7000 |
| the planners study, 35 | language types | 35 | 0 | 0 of 35 | 36 of 36 | 0 | 7000 | 7000 |
| the planners study, 35 | language types, a call made | 35 | 0 | 0 of 35 | 57 of 79 | 0 | 7000 | 7000 |
| the planners study, 35 | sets | 35 | 35 | 31 of 31 | 0 of 288 | 6440 | 0 | 7000 |
| random libraries, 2100 | names | 72 | 72 | 69 of 69 | 0 of 85 | 14145 | 0 | 420000 |
| random libraries, 2100 | language types | 1662 | 384 | 294 of 1296 | 1733 of 3401 | 79634 | 226475 | 420000 |
| random libraries, 2100 | language types, a call made | 1600 | 151 | 53 of 1075 | 2918 of 5115 | 24057 | 260279 | 420000 |
| random libraries, 2100 | sets | 891 | 891 | 359 of 359 | 0 of 2591 | 110879 | 0 | 420000 |

- **Over the sets every program is sound and no run breaks a contract.** Over language types 1278 of
  the 1662 programs found on the random libraries are unsound, 1002 of the 1296 called strong among
  them, and 226475 of the 420000 runs break a contract. On the planners study all 35 are unsound: an
  identifier of any kind is a string there.
- **Over names every program is sound and few are found**: 72 of the 942 random libraries that have
  a program, where the sets give 891. A value that lies in an argument under another schema is not
  passed, and none is tested.
- **The typings are transformations of the schemas**, not the libraries that use such types: no
  other package's planner or type checker runs here.

## Cell rules on one cut

```bash
uv run --no-sync python tools/rules.py --check docs/studies/rules.json
```

The predicates valgebra-planning's planner cuts for a task, sorted by their names, cut by
valgebra-planning's `abstract` and by valplan's abstraction bare, with each of its five rules
alone, and with all five. Every valplan cut gets one pool of members, drawn from each
predicate's schema by a stream seeded by its names. A cell reads `cells (undecided / without a
member)`: the cells a cut cannot prove empty, those it proves neither empty nor inhabited, and
those valgebra proves inhabited, refuting their inclusion in the empty set, where no member is
found.

| task | predicates | valgebra-planning | valplan bare | listed values | intervals | sizes | merged records | union branches | all five |
|---|---:|---|---|---|---|---|---|---|---|
| census | 43 | 94 (0 / 3) | 94 (0 / 52) | 94 (0 / 52) | 94 (0 / 52) | 94 (0 / 51) | 94 (0 / 3) | 94 (0 / 52) | 94 (0 / 2) |
| numbers, 32 tools | 74 | 130 (0 / 17) | 130 (0 / 12) | 130 (0 / 12) | 130 (0 / 0) | 130 (0 / 12) | 130 (0 / 12) | 130 (0 / 12) | 130 (0 / 0) |
| numbers, 64 tools | 147 | 260 (0 / 28) | 260 (0 / 29) | 260 (0 / 29) | 260 (0 / 0) | 260 (0 / 29) | 260 (0 / 29) | 260 (0 / 29) | 260 (0 / 0) |

- **valplan's cut with its rules leaves fewer cells with no member than valgebra-planning's on
  every task**, 2 to 3 on the census and none to 17 and 28 on the numbers. Both keep the same
  cells, none undecided.
- **The interval rule builds the members of the numeric cells**: bare, valplan's cuts of the
  numbers tasks hold 12 and 29 cells no member is found in, which valgebra proves inhabited, and
  with the rule each cell holds one it constructs. The rule also keeps the cut cheap:
  `tools/rules.py` prints 0.8 s for the 64-tool task with it and 4.2 s bare, one run each.
- **Merged records build those of the census**: 51 of the 52 cells bare finds no member in are
  array cells, and an array of one record merged of several lists' lies in 49 of them. The rule of
  sizes builds the string cell's, a text of 10001 characters, one past every bound.
- **Listed values and union branches decide nothing on these tasks**: each leaves the bare cut's
  counts as they are.

## Undecided cells

None, in any study: every cell is proven empty or proven inhabited, by a member or, where none is
found, by valgebra. In the helpdesk library and the synthetic ones every inhabited cell holds a
member. One cell shows what arithmetic adds: the helpdesk's integers inside `get_subscription.seats`
(at least 1) and `vat_rate.rate_percent` (0 to 30) and outside `latest_invoice.amount_cents` (1 to
500000), next to `apply_discount.percent` (5 to 30 in steps of 5). Interval arithmetic proves the
cell empty, since 1 to 30 lies inside 1 to 500000, and reads the step as a lattice
(`valplan/ranges.py`). valgebra decides such cells too, and the rule is what keeps them cheap and
gives each a member: in the rules study the 64-tool numbers task keeps the same 260 cells without
the rule, 29 of them with no member.

An undecided cell would be kept and covered, so it would cost completeness, never
soundness. `tests/test_ranges.py` holds the interval rule to enumeration on 3000 random
cells of ranges and steps.

## Not measured

- The published planners for strong cyclic and strong planning under nondeterminism, PRP, PR2,
  FOND-SAT and Paladinus. The exact reference says which programs they could find on these tasks,
  and not the states or the size of policy each would take.
- Programs proposed by a language model. The verifier reads them as JSON; a comparison
  needs a fixed model, prompt and task set, run and recorded.
