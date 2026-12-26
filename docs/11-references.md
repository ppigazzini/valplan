# References

## Theory the method rests on

- A. Frisch, G. Castagna, V. Benzaken. Semantic subtyping: dealing set-theoretically with
  function, union, intersection, and negation types. Journal of the ACM 55(4), 2008.
  [doi:10.1145/1391289.1391293](https://doi.org/10.1145/1391289.1391293)
- G. Castagna. Typing records, maps, and structs. ICFP 2023.
  [doi:10.1145/3607838](https://doi.org/10.1145/3607838)
- S. Graf, H. Saidi. Construction of abstract state graphs with PVS. CAV 1997.
- E. Clarke, O. Grumberg, S. Jha, Y. Lu, H. Veith. Counterexample-guided abstraction
  refinement. CAV 2000.
- A. Cimatti, M. Pistore, M. Roveri, P. Traverso. Weak, strong, and strong cyclic planning
  via symbolic model checking. Artificial Intelligence 147(1-2), 2003.
- P. Bertoli, A. Cimatti, M. Roveri, P. Traverso. Strong planning under partial observability.
  Artificial Intelligence 170(4-5), 2006.
- B. Bonet, H. Geffner. Planning as heuristic search. Artificial Intelligence 129(1-2), 2001.
- R. E. Korf. Depth-first iterative-deepening: an optimal admissible tree search. Artificial
  Intelligence 27(1), 1985.

## JSON Schema

- L. Attouche, M.-A. Baazizi, D. Colazzo, G. Ghelli, C. Sartiani, S. Scherzinger.
  Validation of modern JSON Schema: formalization and complexity. POPL 2024.
- L. Attouche, M.-A. Baazizi, D. Colazzo, G. Ghelli, C. Sartiani, S. Scherzinger. Witness
  generation for JSON Schema. PVLDB 15(13), 2022.
- A. Habib, A. Shinnar, M. Hirzel, M. Pradel. Finding data compatibility bugs with JSON
  subschema checking. ISSTA 2021. [arXiv:1911.12651](https://arxiv.org/abs/1911.12651)
- [JSON Schema draft 2020-12](https://json-schema.org/draft/2020-12). The suites and corpora its
  compiler is held to are [valgebra-jsonschema's](https://github.com/ppigazzini/valgebra-jsonschema/blob/main/docs/results.md).

## Synthesis from typed components

- Z. Guo, M. James, D. Justo, J. Zhou, Z. Wang, R. Jhala, N. Polikarpova. Program
  synthesis by type-guided abstraction refinement. POPL 2020.
- Y. Feng, R. Martins, Y. Wang, I. Dillig, T. W. Reps. Component-based synthesis for
  complex APIs. POPL 2017.

## Software and protocols

- [valgebra](https://github.com/ppigazzini/valgebra) (MIT or Apache-2.0): the decision
  procedure.
- M. Gebser, R. Kaminski, B. Kaufmann, T. Schaub. Multi-shot ASP solving with clingo. Theory and
  Practice of Logic Programming 19(1), 2019. [clingo](https://github.com/potassco/clingo) (MIT)
  decides which tasks have a program, in `tools/reference.py`.
- [valgebra-jsonschema](https://github.com/ppigazzini/valgebra-jsonschema): the compiler from JSON
  Schema to valgebra's sets, and the sampler of a schema's values.
- [valgebra-planning](https://github.com/ppigazzini/valgebra-planning) (MIT or Apache-2.0): the
  contract reader and the verifier, and the planner this one is compared with.
- [Model Context Protocol](https://modelcontextprotocol.io/), revisions 2025-06-18 (a tool's
  `inputSchema` and `outputSchema`), 2025-11-25 (JSON Schema 2020-12 the default dialect, a
  `$schema` choosing another) and 2026-07-28 (`outputSchema` any schema and
  `structuredContent` any JSON value; a network `$ref` never dereferenced; a schema valid
  for its dialect, its depth bounded, and a tool name unique within one server).
