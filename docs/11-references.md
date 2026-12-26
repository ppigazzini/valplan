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
- L. Attouche, M.-A. Baazizi, D. Colazzo, Y. Ding, L. Escher, M. Fruth, G. Ghelli,
  C. Sartiani, S. Scherzinger. A test suite for JSON Schema containment. ER 2021 demos,
  CEUR-WS 2958. Its [pairs](https://github.com/sdbs-uni-p/json-schema-containment-testsuite)
  (MIT) are the questions of `tools/containment.py`.
- A. Habib, A. Shinnar, M. Hirzel, M. Pradel. Finding data compatibility bugs with JSON
  subschema checking. ISSTA 2021. [arXiv:1911.12651](https://arxiv.org/abs/1911.12651)
- S. Geng, H. Cooper, M. Moskal, S. Jenkins, J. Berman, N. Ranchin, R. West, E. Horvitz,
  H. Nori. JSONSchemaBench: a rigorous benchmark of structured outputs for language models.
  [arXiv:2501.10868](https://arxiv.org/abs/2501.10868), 2025. Its 9558 schemas are the
  real-world corpus of `tools/corpus.py`.
- [JSON Schema draft 2020-12](https://json-schema.org/draft/2020-12) and the
  [JSON-Schema-Test-Suite](https://github.com/json-schema-org/JSON-Schema-Test-Suite) (MIT).

## Synthesis from typed components

- Z. Guo, M. James, D. Justo, J. Zhou, Z. Wang, R. Jhala, N. Polikarpova. Program
  synthesis by type-guided abstraction refinement. POPL 2020.
- Y. Feng, R. Martins, Y. Wang, I. Dillig, T. W. Reps. Component-based synthesis for
  complex APIs. POPL 2017.

## Software and protocols

- [valgebra](https://github.com/ppigazzini/valgebra) (MIT or Apache-2.0): the decision
  procedure.
- [Model Context Protocol](https://modelcontextprotocol.io/), revisions 2025-06-18 (a tool's
  `inputSchema` and `outputSchema`), 2025-11-25 (JSON Schema 2020-12 the default dialect, a
  `$schema` choosing another) and 2026-07-28 (`outputSchema` any schema and
  `structuredContent` any JSON value; a network `$ref` never dereferenced; a schema valid
  for its dialect, its depth bounded, and a tool name unique within one server).
