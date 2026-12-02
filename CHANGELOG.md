# Changelog

What changes between the versions Zenodo archives, for a reader holding a version's DOI.
[doi:10.5281/zenodo.23686600](https://doi.org/10.5281/zenodo.23686600) resolves to the newest.

## 0.0.2 - 2026-11-17

### Changed

- JSON Schema is read by [valgebra-jsonschema](https://github.com/ppigazzini/valgebra-jsonschema)
  0.0.12, and each tool's slots by [valgebra-planning](https://github.com/ppigazzini/valgebra-planning)
  0.0.14's contract reader, on valgebra 0.0.38; each is held below its next `0.0.x` minor.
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

- A task's inputs reach valgebra-planning's verifier as the object schema the task names, so an
  input naming a definition of that object, `{"$ref": "#/$defs/id"}`, is verified. Each input's
  subschema was read apart from the document it sits in, and `verify` raised `Unsupported`, "names
  nothing in the document", for a task the task reader had read.
- A root `$ref` of a tool's output or a task's inputs is followed as valgebra-jsonschema's
  `read_tool` and valgebra-planning's contract reader follow it: through any chain, beside keywords
  that assert nothing, an `x-` key or an `$anchor` among them, each reference resolved under the
  base of the schema object holding it. A chain past eight references, a reference beside such a
  key or beside the object's own `type`, and one inside an embedded resource named no object, so
  an object result was read whole beside its fields and a task's inputs were refused.

## 0.0.1 - 2026-10-27

The first version, [doi:10.5281/zenodo.23686601](https://doi.org/10.5281/zenodo.23686601).
