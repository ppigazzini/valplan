"""Cut one list of predicates with valplan's cell rules and with valgebra-planning's cut.

    uv run python tools/rules.py
    uv run python tools/rules.py --json docs/studies/rules.json
    uv run python tools/rules.py --check docs/studies/rules.json

The predicates are the ones valgebra-planning's planner cuts for a task (its `predicates`), in
the order of their names, so both cuts read the same sets. valgebra-planning's `abstract` cuts
them, and valplan's abstraction cuts them bare, with each of its five rules alone, and with all
five: listed values deciding a finite cell; interval arithmetic deciding a range cell; the same
arithmetic deciding a string, array or object cell by the sizes its predicates leave; records
several predicates hold merged into one candidate; and a union's cell asked branch by branch.
Every valplan cut is handed one pool of members, drawn from each predicate's schema by a stream
seeded by its names. A row counts the cells a cut keeps, those it cannot prove empty; how many of
them it proves neither empty nor inhabited, the undecided ones; and how many it proves inhabited
with no member found, by valgebra's refutation of their inclusion in the empty set. The first
measures what a rule proves empty, the second what is left unknown, and the third what a rule
leaves valgebra to show where it builds no member.

The tasks are the census's, a string to a string over the reference servers' 70 tools, and
valplan's numbers family at 32 and 64 tools, seed 0, whose ranges are what the interval rule
reads. Times are printed and not recorded. Each cut runs in a worker process, one per core by
default (``--jobs``).
"""

import argparse
import json
import os
import random
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from census import SERVERS
from valgebra_jsonschema import Compiler, Unsupported, branches, finite, interval, length
from valgebra_jsonschema.sample import Sampler
from valgebra_planning.cells import Predicate, abstract
from valgebra_planning.contracts import read_contract, read_task
from valgebra_planning.planner import predicates

from valplan.abstraction import Abstraction
from valplan.bench import library

FORMAT = 2
ROOT = Path(__file__).resolve().parent.parent
#: Members drawn from each predicate's schema for valplan's cuts.
DRAWS = 24
RULES = ("bare", "listed", "intervals", "lengths", "merged records", "union branches", "all")


def _census() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    tools = []
    for server in SERVERS:
        stored = json.loads((ROOT / "examples" / "census" / f"{server}.json").read_text("utf-8"))
        tools += [{**tool, "name": f"{server}.{tool['name']}"} for tool in stored["tools"]]
    return tools, {"text": {"type": "string"}}, {"type": "string"}


def _numbers(size: int) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    listing, spec = library(size, 0, "numbers")
    held = {name: spec["inputs"]["properties"][name] for name in spec["inputs"]["required"]}
    return listing["tools"], held, spec["goal"]


def _predicates(
    tools: list[dict[str, Any]], held: dict[str, Any], goal: dict[str, Any]
) -> list[Predicate]:
    contracts = {tool["name"]: read_contract(tool) for tool in tools}
    return predicates(contracts, read_task("task", held, goal))


def _pool(found: list[Predicate]) -> list[Any]:
    pool: list[Any] = []
    for predicate in found:
        rng = random.Random(f"0:{predicate.names!r}")
        try:
            pool += Sampler(predicate.root, rng).draw(predicate.schema, DRAWS)
        except Unsupported, RecursionError:
            continue
    return pool


def _valplan(found: list[Predicate], pool: list[Any], rule: str) -> Abstraction:
    sets = [p.values for p in found]
    listed = {p.values: v for p in found if (v := finite(p.schema, p.root)) is not None}
    ranges = {p.values: r for p in found if (r := interval(p.schema)) is not None}
    lengths = {p.values: n for p in found if (n := length(p.schema)) is not None}
    unions = {}
    for p in found:
        if (parts := branches(p.schema)) is not None:
            compiler = Compiler(p.root)
            unions[p.values] = [compiler.compile(part) for part in parts]
    return Abstraction(
        sets,
        pool,
        finite=listed if rule in ("listed", "all") else None,
        ranges=ranges if rule in ("intervals", "all") else None,
        unions=unions if rule in ("union branches", "all") else None,
        lengths=lengths if rule in ("lengths", "all") else None,
        merge=rule in ("merged records", "all"),
    )


def _counts(cells: Sequence[Any]) -> dict[str, int]:
    """Return the cells kept, the undecided ones, and those inhabited with no member found."""
    return {
        "cells": len(cells),
        "undecided": sum(cell.status == "undecided" for cell in cells),
        "without a member": sum(cell.status == "inhabited" and not cell.witness for cell in cells),
    }


TASKS: dict[str, Callable[[], tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]]] = {
    "census": _census,
    "numbers 32": lambda: _numbers(32),
    "numbers 64": lambda: _numbers(64),
}


def _run(job: tuple[str, str]) -> tuple[dict[str, Any], str]:
    """Return one cut's row for one task, and its line of time.

    A module-level function of two names, so a worker process can run it: the predicates are
    compiled inside the worker, never sent to it.
    """
    name, cut = job
    found = _predicates(*TASKS[name]())
    pool = [] if cut == "valgebra-planning" else _pool(found)
    start = time.perf_counter()
    if cut == "valgebra-planning":
        cells: Sequence[Any] = abstract(found).cells
    else:
        cells = _valplan(found, pool, cut.removeprefix("valplan ")).cells
    line = f"{name} / {cut}: {time.perf_counter() - start:.2f} s"
    return {"task": name, "predicates": len(found), "cut": cut, **_counts(cells)}, line


def study(jobs: int = 1) -> tuple[dict[str, Any], list[str]]:
    """Return the study and a line of times for each cut, run ``jobs`` at a time.

    The rows come back in the order submitted, so the study is the same whatever the number of
    workers.
    """
    cuts = ["valgebra-planning", *(f"valplan {rule}" for rule in RULES)]
    todo = [(name, cut) for name in TASKS for cut in cuts]
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            done = list(pool.map(_run, todo))
    else:
        done = [_run(job) for job in todo]
    return {"format": FORMAT, "rows": [row for row, _ in done]}, [line for _, line in done]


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
    result, times = study(args.jobs)
    print("\n".join(times))
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.check:
        published = json.loads(args.check.read_text(encoding="utf-8"))
        if published != result:
            print(f"\nthe counts differ from {args.check}")
            return 1
        print(f"\nno difference against {args.check}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
