# Changelog

What changes between the versions Zenodo archives, for a reader holding a version's DOI.
[doi:10.5281/zenodo.23686600](https://doi.org/10.5281/zenodo.23686600) resolves to the newest.

## 0.0.2 - 2026-11-17

### Changed

- JSON Schema is read by [valgebra-jsonschema](https://github.com/ppigazzini/valgebra-jsonschema)
  0.0.20, and each tool's slots by [valgebra-planning](https://github.com/ppigazzini/valgebra-planning)
  0.0.20's contract reader, on valgebra 0.0.44; each is held below its next `0.0.x` minor.
- A resource inside a tool's schema or a task's that declares an older draft is read in that draft
  (JSON Schema 2020-12 Core, section 9.3.2): a draft-07 `maximum` beside a `$ref` there caps nothing.
- A string `const` or `enum` and an anchored `pattern` of its words are one set, as
  valgebra-jsonschema 0.0.18 compiles them, so a result `^(pro|free)$` fills an argument
  `enum: ["pro", "free"]` in a strong program, where the program tested the result first and
  stopped on the values the test refused. No study's library holds such a pair, and every study
  reads no difference.
- A candidate value settles a split, or refutes a relation between two predicates, before valgebra
  or a rule is asked, so no proof drops a cell a candidate lies in. A numeric cell its ranges alone
  do not decide is inhabited where a member built of them lies in it: the numbers in (20, 30.5]
  that are no multiple of 0.3 were undecided where the step was read first. No cell, program or
  link of a study moves.
- A run's `ContractError` for an argument record or a result names each place and the keyword
  broken there, `customer_id: pattern`, as valgebra-planning 0.0.19's `Contract.refused` writes
  them, after the value it showed alone.
- A tool's `ignored` names every keyword the draft of the schema holding it ignores, as
  valgebra-jsonschema's `ignored_keywords` lists them from the schemas as written: one inside
  `oneOf`, `not`, `if` and `contains`, and one its draft gives no effect without another, as a
  `then` beside no `if`.
- The census reads the seven reference servers at their releases of December 18: time, fetch and
  git 2026.12.18, everything and filesystem 2.5.0, memory 2.2.4 and sequential-thinking 2.2.2.
  They list 70 tools where 67, git's `git_diff_summary` and filesystem's `delete_file` and
  `delete_directory` the three more, 34 with an `outputSchema` where 31, and 135 arguments, 72 of
  them bare, where 129 and 68. Its cut takes 43 predicates where 41, `git_diff_summary`'s `scope`
  and its list of changed files, and gives 94 cells where 65, none undecided as before, asking
  valgebra 691 relations where 620: the list splits 28 array cells in two and `scope` a string
  cell. valplan's cut in the planners study and every cut of the census task in the rules study
  keep 94 cells where 65, none undecided; no member is found in 3 of valgebra-planning's, as
  before, and in 52 of valplan's where 25.
- valgebra 0.0.42 refutes the inclusion of each of the census's 22 undecided array cells in the
  empty set, so the census's cut, which asks valgebra so where it finds no member, leaves none
  undecided; it proves three more cells of valplan's own census cut empty, which gives 65 cells
  where 68, 25 undecided where 28. valgebra-planning 0.0.18 reads a result field a record may
  lack, `convert_time`'s `later_occurrence`, a record or `null`, among them, so the census's cut
  takes 41 predicates where 40, gives 65 cells where 64 and asks 620 relations where 618. With
  both, the rules study's cuts of the census task keep 65 cells where 67, valgebra-planning's
  none undecided where 25 and each of valplan's 25 where 28.
- valgebra-planning 0.0.17 and 0.0.18 expand fewer states on 19 of the planners study's 35 tasks:
  3 to 692 on the helpdesk where 3 to 1002, 16 to 26 and 9 to 46 on valplan's strings and numbers
  where 16 to 120 and 16 to 970. valgebra-planning 0.0.18 reads `find_customer`'s optional `name`,
  so the helpdesk's vat-for-customer cuts 20 cells where 19. No program, stop or link moves.
- A tool's `ignored` names each keyword its draft ignores that draft 2020-12 would read as an
  assertion, as valgebra-jsonschema 0.0.17's compiler records it: a draft-07 `maximum` beside a
  `$ref`, which caps nothing, is named where it was dropped with no record.
- A cell no member is found in is inhabited where valgebra refutes its inclusion in the empty set,
  a statement that some value lies in it, and shows no witness: `Cell.witness` is a tuple, the
  member found or none. A cell whose set valgebra builds none for, past its 128 recursive
  definitions, is not asked, its kind standing in for it. No cut of any study leaves a cell
  undecided: valplan's cut of the census in the planners study leaves none of its 65 where it
  left 25, and in the rules study each of valplan's census cuts none where 25 and its numbers
  cuts without the interval rule none where 12 and 29. The rules study, at format 2, counts the
  cells each cut shows inhabited with no member: 3 of valgebra-planning's census cut and 25 of
  each of valplan's, and 12 and 29 of valplan's numbers cuts without the interval rule, which
  builds a member for each cell. No cell, program or link moves.
- The census reads the seven reference servers at their first December releases: time 2026.12.5,
  fetch and git 2026.12.11, everything 2.4.1, filesystem 2.4.3, memory 2.2.3 and
  sequential-thinking 2.2.1. They list 67 tools where they listed 66, everything's
  `trigger-event` the one more, and 129 arguments, 68 of them bare, where 126 and 72: git bounds
  `max_count` at 1 and three `context_lines` at 0. Its cut takes 40 predicates where 37,
  `trigger-event`'s three arguments and `max_count` in, the plain integer the four git arguments
  shared out, and gives 64 cells where 60, 22 undecided as before, asking valgebra 618 relations
  where 507. In the planners study valplan's cut gives 68 cells where 64, and in the rules study
  every cut of the census task keeps 67 cells where 63; no undecided count moves.
- A tool's `inputSchema` is read only where its root states `type: "object"` itself, as
  valgebra-jsonschema 0.0.13's `read_tool` and the MCP SDK client read it: a root that is a bare
  `$ref` or lists `type: ["object"]` raises `Unsupported`, where it was read through its target,
  and a `$ref` beside `type: "object"` lists the arguments its target declares, where
  valgebra-planning 0.0.14 listed the root's own `properties`, none.
- A task's inputs are those valgebra-planning's task reader holds, reading the inputs object
  whole, and the verifier reads that reading: each name every record of the object holds, in the
  set valgebra-jsonschema's `Compiler.properties` reads at it, so an input an `allOf` branch
  requires, or a `$ref` beside the object's type declares, is held in the meet of every
  branch, where only the root's own `properties` were read and no such input was held. A name no
  program spells, `c1.id` or `class`, raises `ValueError`, where a name spelled like a call's
  result raised `Unsupported`, and inputs whose root states no object type, nor is a `$ref` to
  one, raise `Unsupported`. No study's task holds such an input, and every study reads no
  difference.
- The rules study draws a predicate's members from a stream seeded by its names as
  valgebra-planning 0.0.15 names a predicate, its kind, a tool or an input and each step of its
  path apart, where one text joined them. valplan's bare cut and its cuts by listed values and by
  union branches leave 12 of the 32-tool numbers task's 130 cells undecided where they left 10,
  and 29 of the 64-tool task's 260 where 32; seeded by the joined texts, the study reads every
  count it recorded. valgebra-planning's cuts and the other four studies read no difference.
- valgebra-planning 0.0.12 reads a string one character past each length bound a schema sets as
  a candidate a cell is read against, so its cut shows inhabited a cell of the strings longer
  than every bound. The census's cut leaves 22 of its 60 cells undecided where it left 23, each
  an array cell; on the rules study's census task valgebra-planning's cut leaves 25 of 63 where
  26; and in the planners study's valgebra-planning column the helpdesk's ticket and escalate
  decide the key cell they left undecided. No program, stop, link or state expanded moves.
- valgebra-planning 0.0.11 tests a key of a call's result into the goal and ranks first the weak
  program whose stops all lie in error blocks, then by its cells. In the planners study's
  valgebra-planning column the helpdesk's escalate takes another weak program, 3 stops and 4
  links, each proven, where it took 2 stops and 13 links, after 1002 states where it expanded 593;
  escalate and ticket cut one cell more, a key cell left undecided, and settle-latest-invoice one
  more, decided, after 30 states where it expanded 26. The helpdesk reads 19 to 38 cells and 3 to
  1002 states; no other task moves.
- valgebra-planning 0.0.10 remembers a failed state by what a call that may act left stale only
  where a fresh argument or a fresh flow rule reads it, so the planners study's
  valgebra-planning column expands fewer states on 18 of its 35 tasks: 3 to 593 on the helpdesk
  where 0.0.9 expanded 3 to 1148, 16 to 120 and 16 to 970 on valplan's strings and numbers
  where it expanded 16 to 161 and 16 to 1796. No program, cell, stop or link moves.
- Every program is judged by valgebra-planning's verifier. A tool whose input constrains each
  argument alone gets no link for its argument record, so the helpdesk's strong programs prove
  4 of 4 and 10 of 10 links; no program and no verdict moves.
- `NaN` is a value of no schema, as valgebra-jsonschema reads JSON, so the range rule's special
  numbers are the two infinities.
- `study.dumps(study, load)` takes the study's loader where it took its validator, and reads the
  text it writes back through it, as valgebra-jsonschema's does: a study `--json` writes is one
  `--check` reads, and a row whose cells do not add up, or that counts more proofs than checks,
  raises `StudyError` before a byte is written, where the record's shape alone was checked.

- A string, array or object cell its predicates' size bounds leave no size for is proven empty by
  the interval rule, and one they leave a size for is shown a value of it. An object or array cell
  is shown a record merged of one from each predicate it lies inside. In the rules study valplan's
  cut finds a member in all but 2 of the census's 94 cells.

- The planner cuts and calls only the tools the goal can be reached through, and cuts only the
  slots a program may read; it searches from an admissible bound on the steps to a return, and
  guards a call by a test for each argument a variable only overlaps. On the planners study's 35
  tasks it finds a program for every one, the parcels' "return a parcel" too, with no more stops,
  cells or states than valgebra-planning's planner on any. A study's `expanded` counts the states
  whose calls and tests are tried, as valgebra-planning counts them.
- A program may test a field on the values its tool's schema lists, `if c1.state in ('done',)`, and
  a result on a key it may lack, `if 'ref' in c1.$`, and reads an optional field past that test.
  In JSON the two are `"in": [...]` or `"not in": [...]`, and `"has": "ref"`. On the 2100 libraries
  of the random study no program is of a weaker kind than valgebra-planning's.

### Removed

- The compiler, `valplan/schema.py`, and its studies of the JSON-Schema-Test-Suite,
  JSONSchemaBench and the containment suite, which valgebra-jsonschema holds.
- The Python door, `valplan/native.py`: a tool is read from its JSON Schema alone.

### Added

- The census of the seven MCP reference servers' contracts, read offline from stored listings
  and live each week.
- The study of this planner and valgebra-planning's on the same tasks, and the study of each
  cell rule against valgebra-planning's cut.

### Fixed

- A task's inputs reach valgebra-planning's verifier as the object schema the task names, a
  root `$ref` naming one included, so an input naming a definition of that object,
  `{"$ref": "#/$defs/id"}`, is verified. Each input's
  subschema was read apart from the document it sits in, and `verify` raised `Unsupported`, "names
  nothing in the document", for a task the task reader had read.
- A root `$ref` of a tool's output or a task's inputs is followed through any chain, beside
  keywords that assert nothing, an `x-` key or an `$anchor` among them, each reference resolved
  under the base of the schema object holding it. A chain past eight references, a reference
  beside such a key or beside the object's own `type`, and one inside an embedded resource named
  no object, so an object result was read whole beside its fields and a task's inputs were
  refused.

## 0.0.1 - 2026-10-27

The first version, [doi:10.5281/zenodo.23686601](https://doi.org/10.5281/zenodo.23686601).
