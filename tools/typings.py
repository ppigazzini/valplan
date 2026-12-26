"""Plan with one search under four typings of the same tools, and judge each program alike.

    uv run python tools/typings.py
    uv run python tools/typings.py --json docs/studies/typings.json
    uv run python tools/typings.py --check docs/studies/typings.json

valplan's planner reads each library four times, and only the types differ:

* **names**: each schema is a type of its own, and a value fits an argument of the same schema
  alone, as tools are chained by the names of their types;
* **language types**: the type a schema has in TypeScript or in a Python signature, its kind, its
  literals, its unions and its records, with no pattern, no bound and no length;
* **language types, a call made**: the same, where no input is returned as the answer: the shortest
  program from a text to a text is the text;
* **sets**: the schema itself.

A program found under a typing is then read against the contracts as they are. valgebra-planning's
verifier judges each link, and its runner runs the program 200 times on the simulated tools of
`tools/random_libraries.py`, which refuse an argument outside their contract. A program is *sound*
where every link of it is proven.

The tasks are the 35 of `tools/planners.py`, planned to depth 6, and the 2100 random libraries of
`tools/random_libraries.py`, planned to depth 5. The counts are the same for every ``--jobs``.
"""

import argparse
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import planners
import random_libraries
from valgebra_jsonschema.sample import Sampler
from valgebra_planning.contracts import read_contract
from valgebra_planning.contracts import read_task as planning_task
from valgebra_planning.run import run

from valplan.contracts import task as read_task
from valplan.contracts import tools as read_tools
from valplan.program import Program
from valplan.synth import Planner, witnesses
from valplan.verify import block, verify

type Schema = dict[str, Any]

FORMAT = 1
#: The keywords a language type keeps. A union keeps the branches that state a type of their own.
KEPT = ("type", "enum", "const", "required")
UNIONS = ("anyOf", "oneOf")
CALLED = "language types, a call made"


def named(schema: Schema, names: dict[str, str]) -> Schema:
    """Return ``schema`` with the type of each field a name of its own, one name for one schema."""
    if schema.get("type") == "object" and "properties" in schema:
        fields = {key: named(value, names) for key, value in schema["properties"].items()}
        return {"type": "object", "properties": fields, "required": schema.get("required", [])}
    text = json.dumps(schema, sort_keys=True)
    name = names.setdefault(text, f"T{len(names)}")
    return {"type": "string", "pattern": f"^{name}$"}


def erased(schema: Schema) -> Schema:
    """Return ``schema`` as the type a language gives it."""
    kept = {key: schema[key] for key in KEPT if key in schema}
    if "properties" in schema:
        kept["properties"] = {key: erased(value) for key, value in schema["properties"].items()}
    if "items" in schema and isinstance(schema["items"], dict):
        kept["items"] = erased(schema["items"])
    for union in UNIONS:
        branches = [erased(branch) for branch in schema.get(union, [])]
        if branches and all({"type", "enum", "const"} & branch.keys() for branch in branches):
            kept["anyOf"] = branches
    return kept


def typed(typing: str, listing: Schema, spec: Schema) -> tuple[Schema, Schema]:
    """Return the library and the task as ``typing`` reads them."""
    names: dict[str, str] = {}
    read = {
        "names": lambda s: named(s, names),
        "language types": erased,
        CALLED: erased,
        "sets": lambda s: s,
    }[typing]
    tools = [
        {
            **tool,
            "inputSchema": read(tool["inputSchema"]),
            "outputSchema": read(tool["outputSchema"]),
        }
        for tool in listing["tools"]
    ]
    return {"tools": tools}, {**spec, "inputs": read(spec["inputs"]), "goal": read(spec["goal"])}


TYPINGS = ("names", "language types", CALLED, "sets")


def _found(typing: str, listing: Schema, spec: Schema, depth: int) -> tuple[Program | None, bool]:
    """Return the program valplan finds, and whether it is strong under the types it read."""
    listing, spec = typed(typing, listing, spec)
    lib, task = read_tools(listing), read_task(spec)
    planner = Planner(lib, task, witnesses(lib, task))
    if typing == CALLED:
        held = tuple(replace(v, told=False) for v in planner.start.held)
        planner.start = replace(planner.start, held=held)
    program = planner.plan(depth, weak=True)
    return program, program is not None and not planner.weak


def _one(job: tuple[str, Schema, Schema, int]) -> list[Counter[str]]:
    """Return what one library adds to the counts of each typing."""
    name, listing, spec, depth = job
    lib, task = read_tools(listing), read_task(spec)
    contracts = {tool["name"]: read_contract(tool) for tool in listing["tools"]}
    read = planning_task(spec["name"], spec["inputs"], spec["goal"])
    # The random study's own answers and inputs, so a program meets here what it meets there.
    seed = spec["name"] if name in random_libraries.FAMILIES else f"{name}:{spec['name']}"
    drawn = random_libraries.answers(listing, seed)
    given = Sampler(spec["inputs"], random.Random(f"{seed}:inputs")).draw(
        spec["inputs"], random_libraries.RUNS
    )
    rows = []
    for typing in TYPINGS:
        program, strong = _found(typing, listing, spec, depth)
        counts = Counter(tasks=1, runs=random_libraries.RUNS)
        rows.append(counts)
        if program is None:
            continue
        links = [c for c in verify(lib, task, program) if c.relation != "uncovered"]
        refuted = sum(not c.holds for c in links)
        counts["programs"] += 1
        counts["sound"] += not refuted
        counts["called strong"] += strong
        counts["strong and sound"] += strong and not refuted
        counts["links"] += len(links)
        counts["links not proven"] += refuted
        written = block(lib, task, program)
        for nth in range(random_libraries.RUNS):
            tools = {
                tool: random_libraries.simulated(tool, values, nth)
                for tool, values in drawn.items()
            }
            ended = run(written, contracts, read, given[nth % len(given)], tools)
            counts["runs reaching the goal"] += ended.ok
            counts["runs breaking a contract"] += ended.outcome == "refused"
    return rows


#: What a row counts, in its order.
COUNTED = (
    "tasks",
    "programs",
    "sound",
    "called strong",
    "strong and sound",
    "links",
    "links not proven",
    "runs",
    "runs reaching the goal",
    "runs breaking a contract",
)


def jobs_of() -> dict[str, list[tuple[str, Schema, Schema, int]]]:
    """Return the tasks of each set, with the depth their own study plans them to.

    The largest libraries come first, so no worker is left with one at the end.
    """
    study = [
        (name, listing, spec, planners.DEPTH)
        for name, listing, specs in planners.libraries()
        for spec in specs
    ]
    drawn = [
        (family, *random_libraries.library(family, seed), random_libraries.DEPTH)
        for family in random_libraries.FAMILIES
        for seed in range(random_libraries.SEED, random_libraries.SEED + random_libraries.LIBRARIES)
    ]
    study.sort(key=lambda job: -len(job[1]["tools"]))
    return {"the planners study": study, "random libraries": drawn}


def study(jobs: int = 1) -> dict[str, Any]:
    """Return the study: a row of counts for each set of tasks and each typing."""
    rows = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for tasks, todo in jobs_of().items():
            done = list(pool.map(_one, todo, chunksize=1 + len(todo) // 200))
            for at, typing in enumerate(TYPINGS):
                total = sum((one[at] for one in done), Counter[str]())
                rows.append(
                    {"set": tasks, "typing": typing, **{key: total[key] for key in COUNTED}}
                )
    return {"format": FORMAT, "rows": rows}


def main(argv: list[str]) -> int:
    """Run the study, then print, write or check it."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--json", type=Path)
    out.add_argument("--check", type=Path)
    parser.add_argument(
        "--jobs", type=int, default=os.process_cpu_count() or 1, help="worker processes"
    )
    args = parser.parse_args(argv)
    result = study(args.jobs)
    text = json.dumps(result, indent=2)
    print(text)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    if args.check:
        if json.loads(args.check.read_text(encoding="utf-8")) != result:
            print(f"\nthe counts differ from {args.check}")
            return 1
        print(f"\nno difference against {args.check}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
