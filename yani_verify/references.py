"""The committed reference records: the measurement, and FISPACT-II's published results.

Each benchmark's references come from its own data file, which
``benchmarks/<name>/build_data.py`` derives from the IAEA CoNDERC archive:
the measured values with their uncertainties, and the results FISPACT-II
published for the same cases (TENDL-2017, as the archive states). They are
written once as records in the shared ``vv`` format, one per item and
reference, under ``benchmarks/<name>/references/<reference>/<item>.json``, and
belong to every run of that benchmark (``YaniProject.fixed_records``), so a
published run carries the exact values it was compared with.

Rewrite them after a data file changes::

    python -m yani_verify.references
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vv.records import SCHEMA, encode, settings_hash

from .benchmarks import BENCHMARKS_BY_KEY, FISPACT, MEASUREMENT, REPO_ROOT, Benchmark

DATA_FILES = {
    "fns-decay-heat": "benchmarks/fns_decay_heat/data/fns_data.json",
    "effective-cross-sections": "benchmarks/effective_cross_sections/data/rr_data.json",
    "fission-decay-heat": "benchmarks/fission_decay_heat/data/fission_data.json",
}
VERSIONS = {MEASUREMENT: "CoNDERC measurement", FISPACT: "CoNDERC FISPACT-II (TENDL-2017)"}


def safe_item(item: str) -> str:
    """The file name an item's records go under (``/`` as ``_``, as ``vv.records`` does)."""
    return item.replace("/", "_")


def reference_path(benchmark: Benchmark, reference: str, item: str) -> Path:
    return benchmark.reference_dir() / reference / f"{safe_item(item)}.json"


def record(benchmark: Benchmark, reference: str, item: str, results: dict) -> dict:
    """One reference record. Its build is the data file it was read from, by sha256."""
    data_file = DATA_FILES[benchmark.key]
    digest = hashlib.sha256((REPO_ROOT / data_file).read_bytes()).hexdigest()
    identity = {"name": reference, "version": VERSIONS[reference], "commit": None, "dirty": None,
                "binary_sha": None, "backend": None, "build_id": f"conderc+sha{digest[:12]}",
                "source": {"file": data_file, "sha256": digest}}
    settings = {"benchmark": benchmark.key}
    return {"schema": SCHEMA, "library": None, "code": reference, "item": item,
            "code_identity": identity, "settings": settings, "settings_hash": settings_hash(settings),
            "run": {"date": None, "host": None, "elapsed_seconds": None}, "results": encode(results)}


def write(benchmark: Benchmark) -> int:
    """Write every reference record of ``benchmark``; return how many."""
    folder = benchmark.reference_dir()
    for old in folder.glob("*/*.json"):
        old.unlink()
    n = 0
    for item in benchmark.items():
        for reference, results in benchmark.references(item).items():
            path = reference_path(benchmark, reference, item)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record(benchmark, reference, item, results), indent=1,
                                       allow_nan=False) + "\n")
            n += 1
    return n


def load(benchmark: Benchmark, item: str) -> dict[str, dict]:
    """The committed reference results of one item, by reference name."""
    out = {}
    for path in sorted(benchmark.reference_dir().glob(f"*/{safe_item(item)}.json")):
        data = json.loads(path.read_text())
        out[data["code"]] = data["results"]
    return out


def main(argv=None) -> int:
    import argparse

    argparse.ArgumentParser(prog="python -m yani_verify.references",
                            description="Write the reference records from the benchmarks' data files.").parse_args(argv)
    for benchmark in BENCHMARKS_BY_KEY.values():
        n = write(benchmark)
        print(f"{benchmark.key}: {n} reference records in {benchmark.reference_dir().relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
