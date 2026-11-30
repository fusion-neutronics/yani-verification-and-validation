"""Convert the committed result files into records, once.

The sweeps wrote one file per benchmark and combination
(``benchmarks/<name>/results/<combination>.json``), all from yani 0.21.0 on
the 2026-10-12.1 data release. This writes each solved item as a record in the
shared format, filed as yani 0.21.0 with its commit unknown (that release did
not report one), so those results stay comparable with every later run::

    python -m yani_verify.convert

A record already there is left alone, so running it again changes nothing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vv.records import build_id, record_dir, save_record

from .benchmarks import BENCHMARKS_BY_KEY, REPO_ROOT, libraries
from .run_task import CODE, settings_for


def _identity(version: str) -> dict:
    return {"name": CODE, "version": version, "commit": None, "dirty": None, "binary_sha": None,
            "backend": None, "build_id": build_id(version, None, None, None)}


def _fns_items(document: dict):
    for key, entry in document["results"].items():
        yield key, {"time_unit": entry["time_unit"], "times": entry["times"],
                    "heat_uW_per_g": entry["yani_uW_per_g"], "leaders": entry.get("leaders", []),
                    "data_releases": document["combination"].get("data_releases", {})}, entry.get("solve_seconds")


def _ecs_items(document: dict):
    for row in document["results"]:
        if row.get("yani_barns") is None:
            continue
        yield f"{row['spectrum']}/{row['reaction']}", {
            "barns": row["yani_barns"], "data_releases": document["combination"].get("data_releases", {})}, None


def _fission_items(document: dict):
    for curve in document["curves"]:
        yield f"{curve['system']}/{curve['dataset']}", {
            "times_s": curve["times_s"],
            "total_MeV_per_fission_s": curve["calculated_t_f_MeV_per_fission"],
            "f_MeV_per_fission_s": curve["calculated_MeV_per_fission_s"],
            "fissions": curve.get("fissions"),
            "data_releases": document["combination"].get("data_releases", {})}, curve.get("solve_seconds")


SOURCES = {
    "fns-decay-heat": ("benchmarks/fns_decay_heat/results", _fns_items),
    "effective-cross-sections": ("benchmarks/effective_cross_sections/results", _ecs_items),
}


def _result_files(model: str):
    """``(combination name, document)`` for each committed result file of ``model``."""
    if model == "fission-decay-heat":
        path = REPO_ROOT / "benchmarks/fission_decay_heat/results/fission-decay-heat.json"
        if path.is_file():
            document = json.loads(path.read_text())
            yield document["combination"]["name"] if isinstance(document["combination"], dict) \
                else document["combination"], document, _fission_items
        return
    folder, items = SOURCES[model]
    for path in sorted((REPO_ROOT / folder).glob("*.json")):
        if path.stem in libraries().BY_NAME:
            yield path.stem, json.loads(path.read_text()), items


def convert() -> dict[str, int]:
    """Write a record for every converted item not already recorded; return how many per model."""
    counts = {}
    for model, benchmark in BENCHMARKS_BY_KEY.items():
        n = 0
        for combination, document, items in _result_files(model):
            ident = _identity(document["yani_version"])
            for item, results, seconds in items(document):
                path = record_dir(benchmark.cache_dir(), combination, CODE, item) / f"{ident['build_id']}.json"
                if path.exists():
                    continue
                written = save_record(benchmark.cache_dir(), combination, CODE, item, results, identity=ident,
                                      settings=settings_for(combination), elapsed_seconds=seconds)
                # A converted result has no run date of its own (see vv.records).
                record = json.loads(written.read_text())
                record["run"] = {"date": None, "host": None, "elapsed_seconds": seconds}
                written.write_text(json.dumps(record, indent=1, allow_nan=False) + "\n")
                n += 1
        counts[model] = n
    return counts


def main(argv=None) -> int:
    argparse.ArgumentParser(prog="python -m yani_verify.convert",
                            description=__doc__.split("\n\n")[0]).parse_args(argv)
    for model, n in convert().items():
        print(f"{model}: {n} records written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
