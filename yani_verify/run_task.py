"""Solve one benchmark on one data combination with the installed yani, writing a record per item.

``vv run`` starts this in each yani version's own environment::

    python -m yani_verify.run_task fns-decay-heat/tendl-2017+ukdd-2012

The combination is applied once, at the start: yani reads its five data
settings from module state, so one process runs one combination. Then every
item without a record from this yani build and combination is solved in turn
and recorded at ``benchmarks/<name>/cache/<combination>/yani/<item>/<build>.json``,
while progress events go to the file ``VV_PROGRESS`` names (the live display).

An item the data cannot solve, a library with no evaluation for one of the
foil's elements say, is listed and left without a record; any other failure
also makes the process exit with status 1, so ``vv run`` reports the job and
its log.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
import traceback
from pathlib import Path

from vv import progress
from vv.records import build_id, find_record, save_record

from .benchmarks import BENCHMARKS_BY_KEY, libraries

CODE = "yani"
"""The name yani's results are filed under."""


def _binary_sha(module) -> str | None:
    """Short sha256 of the compiled extension, for a build its commit does not pin."""
    path = getattr(module, "__file__", None)
    if not path:
        return None
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    except OSError:
        return None


def identity() -> dict:
    """The installed yani build, as each record stores it."""
    import yani

    commit = getattr(yani, "__commit__", None)
    dirty = getattr(yani, "__commit_dirty__", None)
    sha = _binary_sha(getattr(yani, "_core", None)) if (not commit or dirty) else None
    return {"name": CODE, "version": yani.__version__, "commit": commit, "dirty": dirty,
            "binary_sha": sha, "backend": None, "build_id": build_id(yani.__version__, commit, dirty, sha)}


def settings_for(combination_name: str) -> dict:
    """The run settings a record is matched on: which data combination solved it."""
    return {"combination": combination_name}


# Exceptions that say the data cannot answer, not that something broke.
_DATA_REFUSALS = ("MissingEvaluations",)


def run(task: str) -> int:
    """Solve every item of ``task`` (``<model>/<combination>``) not yet recorded; return the exit status."""
    import yani

    model, _, combination_name = task.partition("/")
    benchmark = BENCHMARKS_BY_KEY[model]
    combination = libraries().resolve([combination_name])[0]
    libraries().apply(combination, yani)
    ident = identity()
    settings = settings_for(combination.name)
    items = benchmark.items()
    progress.report_plan(items, kind="item")
    cache = benchmark.cache_dir()
    refused, failed = [], []
    for item in items:
        if find_record(cache, combination.name, CODE, item, settings=settings, build_id=ident["build_id"]):
            progress.report_item(CODE, item, status="cached")
            continue
        progress.report_item_start(CODE, item)
        t0 = time.perf_counter()
        try:
            results = benchmark.solve(item, combination)
        except Exception as e:  # noqa: BLE001 - one item's failure is reported, the rest still run
            seconds = time.perf_counter() - t0
            (refused if type(e).__name__ in _DATA_REFUSALS else failed).append((item, e))
            print(f"{item}: {type(e).__name__}: {e}", flush=True)
            if type(e).__name__ not in _DATA_REFUSALS:
                traceback.print_exc()
            progress.report_item(CODE, item, status="computed", seconds=seconds)
            continue
        seconds = time.perf_counter() - t0
        save_record(cache, combination.name, CODE, item, results, identity=ident, settings=settings,
                    elapsed_seconds=seconds)
        progress.report_item(CODE, item, status="computed", seconds=seconds)
    if refused:
        print(f"{len(refused)} item(s) the {combination.name} data cannot solve, left without a record: "
              + ", ".join(item for item, _ in refused))
    if failed:
        print(f"{len(failed)} item(s) FAILED: " + ", ".join(item for item, _ in failed))
    return 1 if failed else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m yani_verify.run_task", description=__doc__.split("\n\n")[0])
    ap.add_argument("task", help="<model>/<combination>, e.g. fns-decay-heat/tendl-2017+ukdd-2012")
    return run(ap.parse_args(argv).task)


if __name__ == "__main__":
    sys.exit(main())
