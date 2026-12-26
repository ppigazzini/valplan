# Method

## Contracts as typed slots

An agent does not pass one tool's result to the next whole; it fills each argument from a
value it holds. A tool is read from its MCP JSON Schema alone, by valgebra-planning's contract
reader, whose slots and sets the planner and the verifier share. `valplan/contracts.py` reads
each tool as slots: one per argument, one per result field the output schema requires,
nested required fields included by their path to three levels, or one for a whole result
that is no object. A field a result may lack is a slot too, held only past the test that shows
it: that the result carries the key, or that a value which may be no object is none of the values
listed beside the object. Each slot's set is its property's subschema,
compiled by [`valgebra_jsonschema`](https://github.com/ppigazzini/valgebra-jsonschema); an
argument of an input schema whose root is more than plain properties, an `allOf` or a `$ref`
beside its type, takes the set valgebra-jsonschema's `Compiler.properties` reads at its name.
A constraint the whole input object carries is kept: a binding is accepted only if the
assembled argument record is proven inside the tool's whole input schema. A task's inputs are
read by valgebra-planning's task reader alike, each name every record of the inputs object
holds, and the verifier reads that reading.

## The abstraction

The tools a program for the task can call to some end are read off first (`valplan/reach.py`): a
tool counts where each argument it requires meets a value the agent may hold, and one of its
results meets the goal or an argument of a tool that counts. That is the reachability pruning of
component-based synthesis (Feng, Martins, Wang, Dillig and Reps 2017). Of those tools only the
slots a program may read are cut: the required arguments, and the results and inputs that meet one
of them or the goal. A pair of sets valgebra does not prove disjoint counts as meeting, so no
program is lost.

The schema of each of those slots, and the goal, is a predicate on JSON values. Their minterms —
each predicate taken positively or negatively — partition the JSON values into cells, and
each predicate is exactly a union of cells (`valplan/abstraction.py`). Inclusion between
the cells of two predicates implies inclusion between the predicates; the converse fails
only through an undecided cell inside one and outside the other. Narrowing a value by a
static type test is set difference. This is predicate abstraction (Graf and Saidi 1997) over a
Boolean algebra of semantic types (Frisch, Castagna and Benzaken 2008).

Building the cells is where the decision procedure works, and seven rules keep it exact
and small:

- **Kinds first.** The JSON values split into seven disjoint kinds — null, boolean,
  integer, fraction, string, array, object — and a predicate splits only the cells of the
  kinds it meets. A string pattern leaves an integer cell untouched, with no complement
  term added to it.
- **Candidates come first.** A candidate value in each half of a split settles it, one in two
  predicates refutes that they are disjoint, and one in the first alone that it lies below the
  second, so valgebra is asked only what no candidate answers, and no proof drops a cell a
  candidate lies in.
- **Pairwise proofs settle most other splits.** A cell inside a predicate disjoint from the new
  one is outside it; a cell inside a predicate below it is inside it; a cell outside a
  predicate above it is outside it. Each pair is decided once. A complement implied by a
  positive member is left out of the cell's set. Only a half no candidate lies in and no pair
  settles is asked about whole.
- **Listed values decide finite cells.** Inside an `enum`, `const`, boolean or null
  predicate of scalars a cell holds exactly the listed values that meet the rest of its
  predicates, and each is a candidate, so a cell none lies in is empty. An enum of
  arrays or objects is left to valgebra: each number inside one has two spellings.
- **Interval arithmetic decides range cells.** Where every predicate bearing on a cell of
  the integer or fraction kind is a range — `type`, bounds and an integral `multipleOf`,
  nothing else — the cell is a question about intervals, decided exactly over the integers
  or over the reals minus the integers (`valplan/ranges.py`), and a member is constructed
  where it is non-empty. The fraction kind also holds the two infinities, which `json.loads`
  returns for `Infinity` and `-Infinity`: an infinity lies only past the open side, and the
  rule decides both exactly. `NaN` is a value of no schema, as valgebra-jsonschema reads JSON,
  which has none, so no kind holds it. A step makes a range a lattice: which integers a cell holds
  repeats with the least common multiple of its steps, so one period decides it, and a
  period of more than 100000 multiples is left to valgebra. Where other predicates bear on
  the cell too, its ranges alone still prove it empty when they leave no number, since leaving
  predicates out of a meet gives a superset, and a member built of them is one of the cell where
  it lies in it.
- **The same arithmetic decides cells by size.** A schema of `type` and its size bounds alone,
  `minLength` and `maxLength`, `minItems` and `maxItems`, or `minProperties` and `maxProperties`,
  is a range of the numbers of characters, items or keys. A string, array or object cell whose
  predicates leave no size is empty, and one they leave a size is shown a value of it, up to
  65536. A string is empty, or has a character or more: valgebra proves it of the two sets, and
  leaves it open once a listed word joins their union.
- **Records merge into candidates.** No draw from one schema lies in the meet of two that require
  different keys. A record of each predicate the cell lies inside, merged into one, may, and so
  may an array of one such record.

A cell proven empty is dropped. A cell a candidate falls in is *inhabited*. The candidates are
the listed constants, a fixed set of generic values at the edges of common bounds, the values a
sampler draws from each slot's schema (`valgebra_jsonschema.sample`), the members interval
arithmetic builds and the merged records, and membership is the only judge of each. A cell no candidate falls in is
inhabited too where valgebra refutes its inclusion in the empty set, a statement that some value
lies in it; it has no member to show. A cell whose set valgebra builds none for, past its 128
recursive definitions, is not asked, and its kind stands in for its set.
Every other cell is *undecided* and kept: it may be empty, so the planner must still cover it.
Keeping it can make the planner miss a program; it cannot make it accept a wrong one.

## The planner

The state is the variables the agent holds, each typed by its cells (`valplan/synth.py`).

- A **call** is enabled when every required argument can be bound to a variable whose
  cells all lie inside the argument's cells, and the assembled argument record lies inside
  the whole input schema. For a plain input schema — each property constrained on its own,
  nothing across them — the per-argument checks imply it; otherwise valgebra must prove
  it. A call adds the guaranteed result fields as variables.
- A **guarded call** handles a variable an argument only overlaps: `if v in tool.arg`, the
  *then* branch calls the tool with `v` narrowed to the overlap, and the *else* branch
  continues with `v` narrowed to the rest. Where several arguments are only overlapped, the tests
  nest, one for each.
- A **test of listed values** reads what a tool reported: where its schema lists the values that
  tell the goal's apart, `if c1.state in ('done',)` returns the field, and the *else* branch goes
  on. valgebra proves the test holds exactly where the field lies in the goal. A free text that
  happens to be spelled as an answer is no report of one, and is never tested so, nor is a task
  input.
- A **key test**, `if 'ref' in c1.$`, holds the field a result may lack where it carries it, and
  the fields that one carries. Where the schema relates two keys, as an `anyOf` requiring one or
  the other, the absence of the first shows the second, on valgebra's proof, and a program may be
  strong past the test. Each test is an observation that splits what is known of the result
  (Bertoli, Cimatti, Roveri and Traverso 2006).
- A **return** hands back a variable whose cells all lie in the goal.
- A program is **strong** when every path reaches the goal: strong planning under the
  nondeterminism of tool outputs (Cimatti, Pistore, Roveri and Traverso 2003), with the
  outcomes partitioned by the cells rather than enumerated.

The search deepens iteratively on the calls and tests along a path (Korf 1985), so the first
program found is a shallowest one. It starts at a bound no program goes below, and leaves a state
whose bound exceeds the depth left: the steps to a return where no step takes a value away and
every step possible is taken at once, an admissible heuristic (Bonet and Geffner 2001). A state
found to fail at a depth is kept, with whether the bound on depth was why. Calls no later step reads are then removed, each remaining call
moves into the one branch of a later test that reads it — a path should not make a call
it does not need, since a call can act on the world — and the program is checked once more
over the cells before it is returned.

Where no strong program exists within the depth, the same search lets an *else* branch stop when its
*then* branch succeeds. Of the weak programs as shallow it takes the one whose stops leave the
fewest of the values tested uncovered, each listed value counted alike and a cell of others as one.
Each stop then gets its own search for a continuation within the depth its path has left, strong or
weak in turn. This weak search tests no free text for an argument: a subject line that reads
`enterprise` happens to look like the argument, where a pattern, a range or a list says what a value
is. A wide search follows where it finds nothing, and at a stop before any call: it tests a value
for an argument before any call that takes it, past a call of another tool too. The last one tests
free texts as well. A stop therefore means "this program does not cover these values", not "no
program can": a deeper search or a decided cell may cover them.

Each stop is reported with the cells its variable is narrowed to there: every uncovered
value when those cells lie inside a predicate that lists its values, examples and a count
of undecided cells otherwise, and the keys its result was found to lack (`valplan.synth.gaps`).

## Why a program is sound

Each binding is accepted only on a proof: cell inclusion, which implies inclusion of the
predicates, plus the whole input record. The proofs come from valgebra and from three
exact rules in this package — pairwise relations proven by valgebra, enumeration of listed
values, arithmetic on ranges of numbers and of sizes — each tested on its own. A static type test on a value
narrows by set difference over a partition, so the two branches together cover every value and overlap in
none. An undecided cell is kept and covered. A task input or a tool result whose cells
are all proven empty is refused: a variable no value can take lies inside every set, and a
strong plan takes an action only where its outcomes are non-empty (Cimatti, Pistore,
Roveri and Traverso 2003).

The verifier is valgebra-planning's (`valplan/verify.py` writes a program in its language,
through `valplan/_planning.py`): it checks every program again with valgebra alone, without
the cells, the search or the three rules. It shares the contract reader and valgebra with the
planner, so it checks the planning and not those two; the reader is valgebra-planning's on
valgebra-jsonschema, each held to its own suite, and valgebra's proofs are held against every
drawn value (`tests/test_properties.py`). A tool whose input constrains each argument alone
gets no link for its argument record, which holds once each argument does. Where only the interval rule proves a link, a step past the
period valgebra's floats read, the verifier reports `undecided` for it.

## valgebra-planning

[valgebra-planning](https://github.com/ppigazzini/valgebra-planning) is the package this method
grew into, written anew under MIT OR Apache-2.0. valplan reads each tool through its contract
reader and judges each program with its verifier; the search, the cells and their rules here
are valplan's own, so a technique can be tried here without touching what the package
promises.

A technique measured here enters valgebra-planning only as a change of its own there, with its
own tests, after a study here shows what it gains on libraries both planners read; valgebra-planning
never imports valplan, and nothing here is copied into it. A technique that gains nothing stays
here, or goes.

## Limits

- **Types are the specification.** Two slots with the same schema cannot be told apart: a
  task's `subject` string and a customer `name` string are interchangeable to the planner.
  Distinct schemas — patterns, enums, ranges — are what make a plan mean what it should.
- **What is not modeled.** Side effects beyond "a call happens", tool errors (an MCP
  result with `isError`, a missing `structuredContent`), constants written into a call, the items
  of an array, and a result field past three levels. valgebra-planning's planner reads tool
  errors, constants a task fixes, and policies and flow rules on the calls, and no study here
  compares the two on them. "Whatever the tools return" means whatever values inside their
  output schemas.
- **Search bounds.** The planner searches to a depth bound (6 calls and tests per path by
  default) over the cells it could decide. Every argument of a guarded call must be held, whole or
  in part, when its first test is made, so a call only the *then* branch needs counts on the *else*
  path too, and a program within the bound can need a deeper search to be found. Of each call
  it takes the first binding whose argument record checks and that no call before it on the path
  was made with, among at most 16 candidates
  (`MAX_BINDINGS`): a result's type does not depend on the binding, so one stands for all,
  and a library whose first 16 candidates all fail the record check can hide a program.
- **Opaque keywords.** A slot that uses `patternProperties`, `propertyNames`,
  `uniqueItems`, `min/maxContains` or a fractional `multipleOf` has exact membership but
  leaves relations through it undecided ([the compiler](https://github.com/ppigazzini/valgebra-jsonschema/blob/main/docs/compiler.md)).
