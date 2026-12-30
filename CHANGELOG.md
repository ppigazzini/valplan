# Changelog

What changes between the versions Zenodo archives, for a reader holding a version's DOI.
[doi:10.5281/zenodo.23686600](https://doi.org/10.5281/zenodo.23686600) resolves to the newest.

## 0.0.2 - 2026-11-17

### Added

- A program tests a field on the values its tool's schema lists, `if c1.state in ('done',)`, and a
  result on a key it may lack, `if 'ref' in c1.$`, and reads a field the output schema does not
  require past that test. In JSON the two are `"in": [...]` or `"not in": [...]`, and
  `"has": "ref"`.
- The census of the seven MCP reference servers' contracts, 70 tools read offline from stored
  listings.
- The study of this planner and valgebra-planning's on the same 35 tasks, on 2100 random libraries
  with every program run on simulated tools, and of each cell rule against valgebra-planning's cut.
- The study of which of those tasks have a program of any length, decided by the solver clingo, and
  the study of one search over names, over the types a schema has in a programming language, and
  over the sets.

### Changed

- JSON Schema is read by [valgebra-jsonschema](https://github.com/ppigazzini/valgebra-jsonschema)
  0.0.22, and each tool's slots by [valgebra-planning](https://github.com/ppigazzini/valgebra-planning)
  0.0.22's contract reader, on valgebra 0.0.46; each is held below its next `0.0.x` minor.
- Every program is judged by valgebra-planning's verifier. A tool whose input constrains each
  argument alone gets no link for its argument record, which holds once each argument does.
- The planner cuts and calls only the tools the goal can be reached through, and cuts only the slots
  a program may read. It searches from an admissible bound on the steps to a return, and guards a
  call by a test for each argument a variable only overlaps. Of the weak programs as shallow it takes
  the one whose stops leave the fewest values uncovered, and it continues each stop in turn. A
  study's `expanded` counts the states whose calls and tests are tried.
- A candidate value settles a split, or refutes a relation between two predicates, before valgebra
  or a rule is asked, so no proof drops a cell a candidate lies in.
- A cell no member is found in is inhabited where valgebra refutes its inclusion in the empty set, a
  statement that some value lies in it. `Cell.witness` is a tuple, the member found or none.
- A string, array or object cell is decided by its predicates' size bounds, as a numeric one is by
  their ranges, and an object or array cell is shown a record merged of one from each predicate it
  lies inside.
- A resource inside a tool's schema or a task's that declares an older draft is read in that draft
  (JSON Schema 2020-12 Core, section 9.3.2): a draft-07 `maximum` beside a `$ref` there caps nothing.
- A tool's `inputSchema` is read only where its root states `type: "object"` itself, as the MCP SDK
  client reads it. A root that is a bare `$ref` or lists `type: ["object"]` raises `Unsupported`, and
  a `$ref` beside `type: "object"` lists the arguments its target declares.
- A task holds each name every record of its inputs object holds, in the meet of every branch that
  constrains it, an input an `allOf` branch requires among them. A name no program spells, `c1.id` or
  `class`, raises `ValueError`, and inputs whose root states no object type, nor is a `$ref` to one,
  raise `Unsupported`.
- A string `const` or `enum` and an anchored `pattern` of its words are one set, so a result
  `^(pro|free)$` fills an argument `enum: ["pro", "free"]` in a strong program.
- A tool's `ignored` names every keyword the draft of the schema holding it ignores, one inside
  `oneOf`, `not`, `if` and `contains` included, and one its draft gives no effect without another, as
  a `then` beside no `if`.
- A run's `ContractError` for an argument record or a result names each place, the keyword broken
  there and what it asks for, `tier: enum ["pro", "free"]`, after the value. A pattern is named
  alone.
- `NaN` is a value of no schema, as valgebra-jsonschema reads JSON, so the range rule's special
  numbers are the two infinities.
- `study.dumps(study, load)` takes the study's loader and reads the text it writes back through it:
  a study `--json` writes is one `--check` reads, and a row whose cells do not add up, or that counts
  more proofs than checks, raises `StudyError` before a byte is written.

### Removed

- The compiler, `valplan/schema.py`, and its studies of the JSON-Schema-Test-Suite,
  JSONSchemaBench and the containment suite, which valgebra-jsonschema holds.
- The Python door, `valplan/native.py`: a tool is read from its JSON Schema alone.

### Fixed

- A task's inputs reach the verifier as the object schema the task names, so an input naming a
  definition of that object, `{"$ref": "#/$defs/id"}`, is verified.
- A root `$ref` of a tool's output or a task's inputs is followed through any chain, beside
  keywords that assert nothing, an `x-` key or an `$anchor` among them, each reference resolved
  under the base of the schema object holding it.

## 0.0.1 - 2026-10-27

The first version, [doi:10.5281/zenodo.23686601](https://doi.org/10.5281/zenodo.23686601).
