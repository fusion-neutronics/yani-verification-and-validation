"""The yani project for the shared ``vv`` package: ``vv plan``, ``vv run``, ``vv compare``, ``vv publish``.

``vv`` finds it through ``vv.toml`` at the repository root::

    vv plan --models all --libraries tendl-2017+ukdd-2012 --codes yani==0.37.0
    vv run  --models fns-decay-heat --libraries tendl-2017+ukdd-2012 --codes yani==0.37.0
    vv run  --release-check yani@5d64f58

* **Models** are the benchmarks (:mod:`yani_verify.benchmarks`):
  ``fns-decay-heat``, ``effective-cross-sections`` and ``fission-decay-heat``.
* **Libraries** are the data combinations of ``benchmarks/common/libraries.py``
  (``tendl-2017+ukdd-2012``, ``endf-b8.1``, ...). yani fetches the data it
  needs on first use, so every combination is available.
* **Codes** are ``yani==<version>`` (PyPI) or ``yani@<commit>`` (built from a
  yamc-and-yani checkout), each in its own environment
  (:mod:`yani_verify.environments`).

Every item is compared with the measurement and, where the archive publishes
them, FISPACT-II's results: the committed reference records
(:mod:`yani_verify.references`), which belong to every run. Neither is taken
to be right, so the release check grades by distance from each, not in bands,
and flags any result that moves further from either.
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Sequence

import vv
from vv.records import cached_items, find_record, iter_records

from . import environments
from .benchmarks import BENCHMARKS_BY_KEY, MEASUREMENT, REPO_ROOT, libraries
from .run_task import CODE, settings_for

# Rough times to build an environment: installing wheels, or compiling yani.
_BUILD_SECONDS = {"release": 180.0, "commit": 1200.0}

RELEASE_CHECK_MODELS = ["fns-decay-heat", "effective-cross-sections"]
"""What a release check runs: the two benchmarks with both a measurement and FISPACT-II."""


def _vv_src() -> Path:
    """The folder ``vv`` is imported from here, which the runs import it from too."""
    return Path(vv.__file__).resolve().parents[1]


class YaniProject(vv.Project):
    """The benchmarks, data combinations and yani versions of yani verification and validation."""

    name = "yani verification and validation"
    root = REPO_ROOT

    def __init__(self, core_dir: Path | str | None = None):
        self.core_dir = core_dir

    def models(self) -> list[str]:
        return list(BENCHMARKS_BY_KEY)

    def libraries(self) -> dict[str, str | None]:
        """Every combination, all available: yani fetches their data on first use."""
        return {c.name: None for c in libraries().COMBINATIONS}

    def defined(self, model: str, library: str) -> bool:
        return model in BENCHMARKS_BY_KEY and library in libraries().BY_NAME

    def parse_code(self, spec: str) -> vv.Code:
        env = environments.parse_code(spec)
        return vv.Code(
            spec=str(env),
            name=CODE,
            environment=functools.partial(environments.python_for, env, core=self.core_dir),
            is_ready=functools.partial(environments.is_ready, env, core=self.core_dir),
            check=functools.partial(environments.check_available, env, core=self.core_dir),
            build_seconds=_BUILD_SECONDS[env.kind],
        )

    def _accepts(self, code: vv.Code):
        """Which stored records belong to ``code``: its version, or its commit, from a clean build."""
        env = environments.parse_code(code.spec)
        if env.kind == "release":
            return lambda r: r.get("code_identity", {}).get("version") == env.ref

        @functools.lru_cache(maxsize=1)
        def commit() -> str:
            if len(env.ref) == 40:
                return env.ref
            return environments.resolve_commit(environments.core_dir(self.core_dir), env.ref)

        def accept(r):
            ci = r.get("code_identity", {})
            return (ci.get("commit") or "").startswith(commit()) and not ci.get("dirty")
        return accept

    def records(self, model: str, library: str, code: vv.Code) -> list[Path]:
        """The newest record of each stored item that belongs to ``code`` and was solved on ``library``."""
        cache = BENCHMARKS_BY_KEY[model].cache_dir()
        accept = self._accepts(code)
        out = []
        for item in cached_items(cache, library, CODE):
            found = find_record(cache, library, CODE, item, settings=settings_for(library), accept=accept)
            if found is not None:
                out.append(found[0])
        return out

    def fixed_records(self, model: str, library: str) -> list[Path]:
        """The committed measurement and FISPACT-II records of ``model``, part of every run of it."""
        folder = BENCHMARKS_BY_KEY[model].reference_dir()
        return sorted(folder.glob("*/*.json")) if folder.is_dir() else []

    def rows(self, model: str, library: str, code: vv.Code, codes: Sequence[vv.Code]) -> list[vv.Row]:
        """The items of one benchmark, how many ``code`` has a record of on ``library``, and earlier times."""
        benchmark = BENCHMARKS_BY_KEY[model]
        items = benchmark.items()
        accept = self._accepts(code)
        settings = settings_for(library)
        cache = benchmark.cache_dir()
        done, seconds = 0, []
        for item in items:
            found = find_record(cache, library, CODE, item, settings=settings, accept=accept)
            if found is not None:
                done += 1
            for _, record in iter_records(cache, library, CODE, item):
                elapsed = (record.get("run") or {}).get("elapsed_seconds")
                if elapsed:
                    seconds.append(float(elapsed))
                break
        return [vv.Row(label=CODE, items=items, done=done,
                       seconds_per_item=sum(seconds) / len(seconds) if seconds else None)]

    def command(self, job: vv.Job, codes: Sequence[vv.Code], python: Path) -> vv.Command:
        """``python -m yani_verify.run_task <model>/<combination>`` in the code's environment."""
        env = {"PYTHONPATH": os.pathsep.join([str(_vv_src()), str(REPO_ROOT)])}
        return vv.Command([str(python), "-m", "yani_verify.run_task", f"{job.model}/{job.library}"], env,
                          cwd=REPO_ROOT)

    @property
    def release_check(self) -> vv.ReleaseCheck:
        """What ``vv run --release-check`` runs before a yani release.

        FNS decay heat and the effective cross sections, the two benchmarks
        with both a measurement and FISPACT-II's results, on the combination
        the published FISPACT-II runs used. No bands: a result is flagged when
        it moves further from either reference (fusion-neutronics/yamc-and-yani#55).

        The tolerance is 0.1 percentage point of the distance (mean |ln(C/R)|).
        yani is deterministic, but a republished data release moves results in
        the fourth significant figure without changing anything that needs
        explaining: against yani 0.21.0, 0.36.0 moved 43 items further from a
        reference at 1e-9, many invisibly, and 20 at 1e-3, every one a real
        change (fusion-neutronics/yamc-and-yani#113 among them).
        """
        return vv.ReleaseCheck(models=RELEASE_CHECK_MODELS, libraries=[libraries().APPLES_TO_APPLES],
                               references=[], tolerance=1e-3)

    def grades(self, run) -> dict[tuple[str, str, str, str], vv.Grade]:
        """yani's distance from each reference, per item: the mean |ln(C/R)| over the compared points."""
        from vv.publish import record_bytes

        by_item: dict = {}
        for e in run.entries:
            data = json.loads(record_bytes(Path(self.root), e))
            by_item.setdefault((e.model, e.library, e.item), {})[e.label] = data.get("results") or {}
        out = {}
        for (model, library, item), results in by_item.items():
            if CODE not in results or model not in BENCHMARKS_BY_KEY:
                continue
            references = {name: r for name, r in results.items() if name != CODE}
            distances = BENCHMARKS_BY_KEY[model].distances(results[CODE], references)
            if not distances:
                continue
            note = ", ".join(f"{name} {100 * d:.2f}%" for name, d in sorted(
                distances.items(), key=lambda kv: kv[0] != MEASUREMENT))
            out[(model, library, CODE, item)] = vv.Grade(note=note, distances=distances)
        return out


PROJECT = YaniProject()
"""The project ``vv.toml`` names, with the core checkout from ``$YANI_CORE_ROOT`` or ``../yamc-and-yani``."""
