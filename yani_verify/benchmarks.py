"""The three benchmarks as models of the shared ``vv`` package.

Each model says what its items are, what each item is compared with (its
references: the measurement, and FISPACT-II's results where the IAEA archive
publishes them), how one item is solved with yani, and how far a result is
from each reference. The solving itself is the benchmark's own code in
``benchmarks/<name>/``, unchanged; this module only loads it and reshapes what
it returns into a record's results.

Models, by key:

* ``fns-decay-heat``: the 132 FNS decay-heat experiments (CoNDERC), items
  ``<foil>/<campaign>``, e.g. ``Fe/2000exp_5min``. Measurement and, for 130 of
  them, FISPACT-II.
* ``effective-cross-sections``: the 365 effective cross sections (CoNDERC),
  items ``<spectrum>/<reaction>``, e.g. ``JAEA-FNS-pos3/N-14(n,2n)N-13``.
  Measurement and FISPACT-II.
* ``fission-decay-heat``: the 13 validated fission decay-heat curves, items
  ``<system>/<dataset>``, e.g. ``U235_thermal/Dickens_pulse``. Measurement only.

A distance is the mean of |ln(C/R)| over the points where both the result C
and the reference R are positive, so 0.07 is about 7% apart, and moving 10%
high or 10% low counts the same.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = REPO_ROOT / "benchmarks"

MEASUREMENT = "measurement"
FISPACT = "fispact-ii"
"""The names the two references are filed under, beside yani's results."""


def load_module(name: str, path: Path):
    """Import a benchmark script by path under a unique name.

    Two benchmarks are each a ``run.py``, and they import their neighbours
    flat (``import case``, ``from common import libraries``), so the benchmark
    folder and ``benchmarks/`` go on the import path first.
    """
    if name in sys.modules:
        return sys.modules[name]
    for folder in (str(BENCHMARKS), str(path.parent)):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def libraries():
    """``benchmarks/common/libraries.py``: the data combinations."""
    return load_module("yani_vv_libraries", BENCHMARKS / "common" / "libraries.py")


def log_distance(calculated, reference) -> float | None:
    """Mean |ln(C/R)| over the points where both are positive, or ``None`` if there are none."""
    pairs = [(c, r) for c, r in zip(calculated, reference)
             if c is not None and r is not None and c > 0 and r > 0]
    if not pairs:
        return None
    return sum(abs(math.log(c / r)) for c, r in pairs) / len(pairs)


@dataclass(frozen=True)
class Benchmark:
    """One model: its items, its references, and how an item is solved."""

    key: str
    folder: str
    items: Callable[[], list[str]]
    references: Callable[[str], dict[str, dict]]
    """Each reference's results for one item, by reference name (only those it has)."""
    solve: Callable[[str, object], dict]
    """yani's results for one item, with the combination already applied."""
    values: str
    """The results key holding the compared values, in the references and in yani's results alike."""

    @property
    def path(self) -> Path:
        return BENCHMARKS / self.folder

    def cache_dir(self) -> Path:
        """Where yani's records of this benchmark are kept."""
        return self.path / "cache"

    def reference_dir(self) -> Path:
        """Where the committed reference records of this benchmark are kept."""
        return self.path / "references"

    def distances(self, results: dict, references: dict[str, dict]) -> dict[str, float]:
        """How far yani's results are from each reference that has comparable values."""
        out = {}
        for name, ref in references.items():
            d = log_distance(_as_list(results.get(self.values)), _as_list(ref.get(self.values)))
            if d is not None:
                out[name] = d
        return out


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (int, float)):
        return [value]
    return list(value)


def releases(data_releases) -> dict:
    """The data releases a solve read, by library name, as plain dicts for its record.

    yani reports the libraries that solve read and no others, so this is the
    record as it stands.
    """
    return {key: dict(record) for key, record in (data_releases or {}).items()}


# --- FNS decay heat ----------------------------------------------------------


def _fns():
    return load_module("yani_vv_fns_run", BENCHMARKS / "fns_decay_heat" / "run.py")


def _fns_case():
    return load_module("case", BENCHMARKS / "fns_decay_heat" / "case.py")


def _fns_items() -> list[str]:
    return [f"{foil}/{experiment}" for foil, experiment in _fns_case().every()]


def _fns_references(item: str) -> dict[str, dict]:
    foil, experiment = item.split("/")
    case = _fns_case().load(foil, experiment)
    common = {"time_unit": case.time_unit, "times": case.times.tolist()}
    out = {MEASUREMENT: {**common, "heat_uW_per_g": case.measured.tolist(),
                         "heat_sigma_uW_per_g": case.uncertainty.tolist()}}
    if case.fispact is not None:
        out[FISPACT] = {**common, "heat_uW_per_g": case.fispact.tolist(), "library": case.fispact_library}
    return out


def _fns_solve(item: str, combination) -> dict:
    foil, experiment = item.split("/")
    fns = _fns()
    case = _fns_case().load(foil, experiment)
    solved = fns.run(case, combination)
    return {"time_unit": case.time_unit, "times": case.times.tolist(),
            "heat_uW_per_g": [float(h) for h in solved.heat],
            "leaders": fns.leaders(solved.breakdown),
            "data_releases": releases(solved.data_releases)}


# --- effective cross sections ------------------------------------------------


def _ecs():
    return load_module("yani_vv_ecs_run", BENCHMARKS / "effective_cross_sections" / "run.py")


def _ecs_document() -> dict:
    return json.loads((BENCHMARKS / "effective_cross_sections" / "data" / "rr_data.json").read_text())


def _ecs_rows() -> dict[str, dict]:
    return {f"{row['spectrum']}/{row['reaction']}": row for row in _ecs_document()["reactions"]}


def _ecs_items() -> list[str]:
    return list(_ecs_rows())


def _ecs_references(item: str) -> dict[str, dict]:
    row = _ecs_rows()[item]
    out = {MEASUREMENT: {"barns": row["measured_barns"], "sigma_barns": row["uncertainty_barns"]}}
    if row.get("fispact_barns") is not None:
        out[FISPACT] = {"barns": row["fispact_barns"]}
    return out


def _ecs_solve(item: str, combination) -> dict:
    ecs = _ecs()
    row = _ecs_rows()[item]
    source = ecs.source_for(ecs.load()["spectra"][row["spectrum"]])
    barns, _sigma, _info, read = ecs.effective_cross_section(row["target"], row["products"], source)
    return {"barns": float(barns), "data_releases": releases(read)}


# --- fission decay heat --------------------------------------------------------


def _fission():
    return load_module("yani_vv_fission_run", BENCHMARKS / "fission_decay_heat" / "run.py")


def _fission_items() -> list[str]:
    return [f"{system}/{dataset}" for system, dataset in _fission().VALIDATED]


def _fission_references(item: str) -> dict[str, dict]:
    system, dataset = item.split("/")
    case = _fission().document()["cases"][system][dataset]
    return {MEASUREMENT: {"times_s": case["times_s"],
                          "total_MeV_per_fission_s": case["total_MeV_per_fission_s"],
                          "total_sigma_MeV_per_fission_s": case.get("total_uncertainty")}}


def _fission_solve(item: str, combination) -> dict:
    system, dataset = item.split("/")
    case, solved, _scores = _fission().run_case(system, dataset, combination)
    # Compared in the archive's own convention (t*f(t) for a burst, per unit
    # fission rate for a finite irradiation; the benchmark's `published_scale`),
    # under the measurement's key. f(t) itself is kept beside it.
    return {"times_s": case["times_s"],
            "total_MeV_per_fission_s": [float(v) for v in solved["calculated_t_f_MeV_per_fission"]],
            "f_MeV_per_fission_s": [float(v) for v in solved["calculated_MeV_per_fission_s"]],
            "fissions": solved.get("fissions"),
            "data_releases": releases(solved.get("data_releases"))}


BENCHMARKS_BY_KEY = {b.key: b for b in (
    Benchmark("fns-decay-heat", "fns_decay_heat", _fns_items, _fns_references, _fns_solve, "heat_uW_per_g"),
    Benchmark("effective-cross-sections", "effective_cross_sections", _ecs_items, _ecs_references,
              _ecs_solve, "barns"),
    Benchmark("fission-decay-heat", "fission_decay_heat", _fission_items, _fission_references,
              _fission_solve, "total_MeV_per_fission_s"),
)}
