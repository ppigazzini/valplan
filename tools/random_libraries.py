"""Plan random libraries with valplan and with valgebra-planning, and run what each finds.

    uv run python tools/random_libraries.py
    uv run python tools/random_libraries.py --json docs/studies/random.json
    uv run python tools/random_libraries.py --check docs/studies/random.json

Each library holds 3 to 8 tools of one to three arguments and one to three result fields, over a
few identifiers, listed words, integer ranges, booleans and `null`, and a task of one or two
inputs. In the first family every result field is required; in the second a quarter of them may
be lacking; in the third a result may also be a record or `null`, or relate two keys by an
`anyOf` or a `oneOf`. Most libraries hold no program at all, and most programs are weak.

Both planners search to depth 5, and valgebra-planning's verifier judges every program. Each
program then runs 200 times under valgebra-planning's runner, on one set of simulated tools: a
tool answers a call with a value drawn from its output schema, chosen by the call and the run
alone, so both programs meet the same answers. A row counts the libraries by the kind of program
each planner finds, and by whose program reaches the goal in more of the runs.

Libraries run in worker processes, one per core by default (``--jobs``), and the counts are the
same for every number of them.
"""

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from valgebra_jsonschema import Unsupported
from valgebra_jsonschema.sample import Sampler
from valgebra_planning.contracts import read_contract
from valgebra_planning.contracts import read_task as planning_task
from valgebra_planning.planner import plan
from valgebra_planning.program import Block
from valgebra_planning.run import run
from valgebra_planning.verify import verify as planning_verify

from valplan.contracts import task as read_task
from valplan.contracts import tools as read_tools
from valplan.synth import Planner, witnesses
from valplan.verify import block, verify

FORMAT = 1
FAMILIES = ("required", "optional", "related")
LIBRARIES = 700
#: The first seed of the study. The planner's choices among programs are tried on lower ones, so its
#: counts are read on libraries no choice was fitted to.
SEED = 1_000_000
DEPTH = 5
RUNS = 200
KINDS = ("none", "weak", "strong")
WORDS = ("a", "b", "c", "d")
#: The share of the results holding a record, and of those a record or `null` where they may.
NESTED, NULLABLE = 0.15, 0.7
#: The share of the fields a result may lack, and of the results relating two keys.
LACKED, RELATED = 0.25, 0.4
#: The share of the tools that may take three arguments, and of those requiring the first alone.
THIRD, FIRST = 0.3, 0.15

type Schema = dict[str, Any]


def _identifier(rng: random.Random, letters: str) -> Schema:
    return {"type": "string", "pattern": f"^{letters or rng.choice('kmnpq')}_[0-9]+$"}


def _value(rng: random.Random) -> Schema:
    """Return the schema of an argument, a field, an input or a goal."""
    match rng.randrange(9):
        case 0 | 1:
            return _identifier(rng, "")
        case 2 | 3:
            return {"enum": rng.sample(WORDS, rng.randint(1, 4))}
        case 4:
            low = rng.choice([0, 10, 20, 50])
            return {"type": "integer", "minimum": low, "maximum": low + rng.choice([10, 30, 50])}
        case 5:
            return {"anyOf": [_identifier(rng, ""), {"type": "null"}]}
        case 6:
            return rng.choice([{"type": "boolean"}, {"const": rng.choice([True, False, None])}])
        case 7:
            return rng.choice(
                [{"type": "string"}, _identifier(rng, f"[{rng.choice(['km', 'np', 'kn', 'mq'])}]")]
            )
    return {"anyOf": [_identifier(rng, ""), {"enum": rng.sample(WORDS, 1)}]}


def _record(rng: random.Random, names: str, most: int) -> Schema:
    fields = {name: _value(rng) for name in names[: rng.randint(1, most)]}
    return {"type": "object", "properties": fields, "required": list(fields)}


def _result(rng: random.Random, family: str) -> Schema:
    """Return an output schema of ``family``."""
    schema = _record(rng, "uvw", 3)
    fields = schema["properties"]
    if rng.random() < NESTED:
        inner = {"type": "object", "properties": {"i": fields["u"]}, "required": ["i"]}
        nullable = family == "related" and rng.random() < NULLABLE
        fields["u"] = {"anyOf": [inner, {"type": "null"}]} if nullable else inner
    if family != "required":
        schema["required"] = [name for name in fields if rng.random() >= LACKED]
    if family == "related" and len(fields) > 1 and rng.random() < RELATED:
        keys = rng.sample(sorted(fields), rng.randint(2, len(fields)))
        schema["required"] = [name for name in schema["required"] if name not in keys]
        schema[rng.choice(["anyOf", "oneOf"])] = [{"required": [key]} for key in keys]
    return schema


def library(family: str, seed: int) -> tuple[Schema, Schema]:
    """Return a listing of tools and a task."""
    rng = random.Random(f"{family}:{seed}")
    tools = []
    for at in range(rng.randint(3, 8)):
        takes = _record(rng, "xyz", 3 if rng.random() < THIRD else 2)
        if rng.random() < FIRST:
            takes["required"] = takes["required"][:1]
        tools.append({"name": f"t{at}", "inputSchema": takes, "outputSchema": _result(rng, family)})
    inputs = _record(rng, "ps", 2)
    return {"tools": tools}, {"name": f"{family} {seed}", "inputs": inputs, "goal": _value(rng)}


def _answers(listing: Schema, name: str) -> dict[str, list[Any]]:
    """Return the values each tool answers with, drawn from its output schema."""
    return {
        tool["name"]: Sampler(tool["outputSchema"], random.Random(f"{name}:{tool['name']}")).draw(
            tool["outputSchema"], 60
        )
        for tool in listing["tools"]
    }


def _tool(name: str, answers: list[Any], nth: int) -> Callable[..., Any]:
    """Return a tool that answers a call by the call and the run's place alone."""

    def answer(**arguments: object) -> Any:
        asked = f"{nth}:{name}:{json.dumps(arguments, sort_keys=True)}"
        chosen = int.from_bytes(hashlib.sha256(asked.encode()).digest()[:6], "big")
        return answers[chosen % len(answers)]

    return answer


def _one(job: tuple[str, int]) -> Counter[str] | None:
    """Return the counts one library adds, or None where a schema is refused."""
    listing, spec = library(*job)
    try:
        lib, task = read_tools(listing), read_task(spec)
    except Unsupported:
        return None
    planner = Planner(lib, task, witnesses(lib, task))
    ours = planner.plan(DEPTH, weak=True)
    contracts = {tool["name"]: read_contract(tool) for tool in listing["tools"]}
    read = planning_task(spec["name"], spec["inputs"], spec["goal"])
    theirs = plan(contracts, read, depth=DEPTH)
    kinds = (
        "none" if ours is None else "weak" if planner.weak else "strong",
        "none" if theirs.program is None else "strong" if theirs.strong else "weak",
    )
    counts = Counter({f"{kinds[0]} / {kinds[1]}": 1})
    if ours is not None:
        checks = verify(lib, task, ours)
        counts["links not proven, valplan"] += sum(
            check.relation not in {"subset", "uncovered"} for check in checks
        )
    if theirs.program is not None:
        links = planning_verify(theirs.program, contracts, read).links
        counts["links not proven, valgebra-planning"] += sum(
            link.verdict != "proven" for link in links
        )
    if kinds == ("none", "none"):
        return counts
    found: list[Block | None] = [None if ours is None else block(lib, task, ours), theirs.program]
    reached = [0, 0]
    answers = _answers(listing, spec["name"])
    rng = random.Random(f"{spec['name']}:inputs")
    given = Sampler(spec["inputs"], rng).draw(spec["inputs"], RUNS)
    for nth in range(RUNS):
        tools = {name: _tool(name, values, nth) for name, values in answers.items()}
        for who, program in enumerate(found):
            if program is not None:
                ended = run(program, contracts, read, given[nth % len(given)], tools)
                reached[who] += ended.ok
                counts["runs refused"] += ended.outcome == "refused"
    more = (reached[0] > reached[1]) - (reached[0] < reached[1])
    counts[f"reaches the goal {('as often', 'more often', 'less often')[more]}"] += 1
    counts["runs"] += RUNS
    counts["runs reaching the goal, valplan"] += reached[0]
    counts["runs reaching the goal, valgebra-planning"] += reached[1]
    return counts


#: What a row counts, in its order, beside the libraries read.
COUNTED = (
    *(f"{ours} / {theirs}" for ours in KINDS for theirs in KINDS),
    "links not proven, valplan",
    "links not proven, valgebra-planning",
    "reaches the goal more often",
    "reaches the goal as often",
    "reaches the goal less often",
    "runs",
    "runs reaching the goal, valplan",
    "runs reaching the goal, valgebra-planning",
    "runs refused",
)


def study(jobs: int = 1, libraries: int = LIBRARIES, first: int = SEED) -> dict[str, Any]:
    """Return the study: a row of counts for each family."""
    todo = [(family, seed) for family in FAMILIES for seed in range(first, first + libraries)]
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            done = list(pool.map(_one, todo, chunksize=10))
    else:
        done = [_one(job) for job in todo]
    rows = []
    for family in FAMILIES:
        read = [one for (name, _), one in zip(todo, done, strict=True) if name == family and one]
        total = sum(read, Counter[str]())
        rows.append(
            {"family": family, "libraries": len(read), **{key: total[key] for key in COUNTED}}
        )
    return {"format": FORMAT, "depth": DEPTH, "seed": first, "rows": rows}


def main(argv: list[str]) -> int:
    """Run the study, then print, write or check it."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--json", type=Path)
    out.add_argument("--check", type=Path)
    parser.add_argument(
        "--jobs", type=int, default=os.process_cpu_count() or 1, help="worker processes"
    )
    parser.add_argument("--libraries", type=int, default=LIBRARIES, help="libraries per family")
    parser.add_argument("--first", type=int, default=SEED, help="the first library's seed")
    args = parser.parse_args(argv)
    result = study(args.jobs, args.libraries, args.first)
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
