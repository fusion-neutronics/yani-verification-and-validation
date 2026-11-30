"""yani verification and validation on the shared vv package: the project, references, records and runs.

No yani solve runs here and nothing is downloaded: the references and the
converted 0.21.0 records are the committed ones, and a run is driven with a
stand-in benchmark and yani module.
"""
import json
import math
import types

import pytest
from vv import release_check
from vv.publish import collect
from vv.records import find_record

from yani_verify import benchmarks, environments, references, run_task
from yani_verify.benchmarks import BENCHMARKS_BY_KEY, FISPACT, MEASUREMENT, log_distance
from yani_verify.project import PROJECT, RELEASE_CHECK_MODELS

APPLES = benchmarks.libraries().APPLES_TO_APPLES


def test_the_models_are_the_three_benchmarks_on_every_combination():
    assert PROJECT.models() == ["fns-decay-heat", "effective-cross-sections", "fission-decay-heat"]
    libs = PROJECT.libraries()
    assert len(libs) == 11 and all(why is None for why in libs.values())
    assert APPLES in libs and PROJECT.defined("fns-decay-heat", "endf-b8.1")
    assert not PROJECT.defined("fns-decay-heat", "nonsense")


@pytest.mark.parametrize("model, n", [("fns-decay-heat", 132), ("effective-cross-sections", 365),
                                      ("fission-decay-heat", 13)])
def test_each_benchmark_has_its_items(model, n):
    items = BENCHMARKS_BY_KEY[model].items()
    assert len(items) == n == len(set(items))


@pytest.mark.parametrize("model, counts", [
    ("fns-decay-heat", {MEASUREMENT: 132, FISPACT: 130}),
    ("effective-cross-sections", {MEASUREMENT: 365, FISPACT: 365}),
    ("fission-decay-heat", {MEASUREMENT: 13}),
])
def test_the_committed_references_are_the_data_files_values(model, counts):
    benchmark = BENCHMARKS_BY_KEY[model]
    for name, n in counts.items():
        assert len(list((benchmark.reference_dir() / name).glob("*.json"))) == n
    # Every committed record is what the data file gives now: rewrite them
    # (python -m yani_verify.references) after a data file changes.
    for item in benchmark.items():
        for name, results in benchmark.references(item).items():
            committed = json.loads(references.reference_path(benchmark, name, item).read_text())
            assert committed == references.record(benchmark, name, item, results), (model, name, item)


def test_the_distance_is_the_mean_log_ratio_over_the_points_both_have():
    assert log_distance([1.1, 2.0, None, 0.0], [1.0, 2.0, 3.0, 1.0]) == pytest.approx(math.log(1.1) / 2)
    assert log_distance([1.0], [None]) is None
    assert log_distance([0.9], [1.0]) == pytest.approx(log_distance([1.0], [0.9]))


def test_the_distance_matches_the_old_results_own_metric():
    """The converted Fe result's distance from the measurement is the sweep's mean |ln C/E|."""
    benchmark = BENCHMARKS_BY_KEY["fns-decay-heat"]
    old = json.loads((benchmark.path / "results" / "tendl-2017.json").read_text())["results"]["Fe/2000exp_5min"]
    found = find_record(benchmark.cache_dir(), "tendl-2017", run_task.CODE, "Fe/2000exp_5min",
                        settings=run_task.settings_for("tendl-2017"))
    assert found is not None
    d = benchmark.distances(found[1]["results"], references.load(benchmark, "Fe/2000exp_5min"))
    assert d[MEASUREMENT] == pytest.approx(old["metrics"]["mean_log_deviation_percent"] / 100, rel=1e-9)
    assert d[FISPACT] == pytest.approx(log_distance(old["yani_uW_per_g"], old["fispact_uW_per_g"]))


def test_a_record_holds_every_release_the_solve_reported():
    """yani reports only what the solve read, so nothing is dropped."""
    reported = {"ukdd-2012": {"release": "r1"}, "tendl-2017": {"release": "r2"}}
    assert benchmarks.releases(reported) == reported
    assert benchmarks.releases(None) == {}


@pytest.mark.parametrize("spec, kind, ref", [("yani==0.36.0", "release", "0.36.0"),
                                             (" yani @ 5d64f58 ", "commit", "5d64f58")])
def test_codes_name_yani_with_an_exact_version_or_commit(spec, kind, ref):
    env = environments.parse_code(spec)
    assert (env.kind, env.ref) == (kind, ref)
    assert PROJECT.parse_code(spec).name == "yani"


@pytest.mark.parametrize("spec", ["yani", "yani>=0.30", "yamc==0.28.0", "fispact==5"])
def test_anything_else_is_refused(spec):
    with pytest.raises(ValueError, match="yani"):
        environments.parse_code(spec)


def test_the_converted_records_belong_to_yani_0_21_0():
    code = PROJECT.parse_code("yani==0.21.0")
    assert len(PROJECT.records("fns-decay-heat", APPLES, code)) == 132
    assert len(PROJECT.records("effective-cross-sections", "tendl-2017", code)) == 365
    assert PROJECT.records("fns-decay-heat", APPLES, PROJECT.parse_code("yani==0.30.0")) == []
    assert len(PROJECT.fixed_records("fns-decay-heat", APPLES)) == 262


def test_grades_are_distances_from_each_reference_with_no_band():
    run = collect(PROJECT, models=["fns-decay-heat"], libraries=[APPLES], codes=["yani==0.21.0"])
    grades = PROJECT.grades(run)
    assert len(grades) == 132
    fe = grades[("fns-decay-heat", APPLES, "yani", "Fe/2000exp_5min")]
    assert fe.band is None and set(fe.distances) == {MEASUREMENT, FISPACT}
    assert fe.note.startswith("measurement ")
    # Co/1996exp_5min has no FISPACT-II curve in the archive.
    assert set(grades[("fns-decay-heat", APPLES, "yani", "Co/1996exp_5min")].distances) == {MEASUREMENT}


def test_the_release_check_is_fns_and_ecs_on_the_like_for_like_combination():
    check = PROJECT.release_check
    assert list(check.models) == RELEASE_CHECK_MODELS
    assert list(check.libraries) == [APPLES] and list(check.references) == [] and not check.bands
    assert check.tolerance == 1e-3


def test_a_release_check_against_a_published_run_of_the_same_records_flags_nothing(monkeypatch):
    published = collect(PROJECT, models=RELEASE_CHECK_MODELS, libraries=[APPLES], codes=["yani==0.21.0"])
    published.tag, published.date = "vv-test", "2026-11-28T00:00:00+00:00"
    monkeypatch.setattr(release_check, "published_runs", lambda root: [{"manifest": "runs/vv-test.json"}])
    monkeypatch.setattr(release_check, "_load_run", lambda root, summary: published)
    report = release_check.report(PROJECT, ["yani==0.21.0"])
    assert report.ok and report.count("same") == 132 + 365
    assert "nothing got worse" in report.format()


# --- running ---------------------------------------------------------------------


class MissingEvaluations(Exception):
    """Named like the FNS benchmark's own data refusal."""


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    """A two-item benchmark in a temporary cache, and a yani module that records what was applied."""
    fake_yani = types.SimpleNamespace(__version__="9.9.9", __commit__="ab" * 20, __commit_dirty__=False)
    monkeypatch.setitem(__import__("sys").modules, "yani", fake_yani)
    solved = []

    def solve(item, combination):
        solved.append(item)
        if item == "gap":
            raise MissingEvaluations("no evaluation for Os190")
        if item == "broken":
            raise RuntimeError("boom")
        return {"barns": 2.0}

    bench = benchmarks.Benchmark("toy", "toy", lambda: ["ok", "gap"], lambda item: {}, solve, "barns")
    monkeypatch.setattr(benchmarks.Benchmark, "cache_dir", lambda self: tmp_path / "cache")
    monkeypatch.setitem(run_task.BENCHMARKS_BY_KEY, "toy", bench)
    return types.SimpleNamespace(yani=fake_yani, solved=solved, cache=tmp_path / "cache", bench=bench)


def test_a_run_records_each_item_once_and_lists_data_refusals(stand_in, monkeypatch, capsys):
    assert run_task.run("toy/tendl-2017") == 0
    assert stand_in.yani.neutron_cross_section_data == "tendl-2017"  # the combination was applied
    record = find_record(stand_in.cache, "tendl-2017", "yani", "ok", settings={"combination": "tendl-2017"})
    assert record[1]["code_identity"]["build_id"] == "9.9.9+g" + "ab" * 6
    assert record[1]["results"]["barns"] == 2.0
    assert "data cannot solve" in capsys.readouterr().out
    # A second run solves only what has no record.
    stand_in.solved.clear()
    assert run_task.run("toy/tendl-2017") == 0
    assert stand_in.solved == ["gap"]


def test_any_other_failure_fails_the_job_and_still_records_the_rest(stand_in, monkeypatch):
    bench = benchmarks.Benchmark("toy", "toy", lambda: ["broken", "ok"], lambda item: {},
                                 stand_in.bench.solve, "barns")
    monkeypatch.setitem(run_task.BENCHMARKS_BY_KEY, "toy", bench)
    assert run_task.run("toy/tendl-2017") == 1
    assert find_record(stand_in.cache, "tendl-2017", "yani", "ok", settings={"combination": "tendl-2017"})
    assert not find_record(stand_in.cache, "tendl-2017", "yani", "broken",
                           settings={"combination": "tendl-2017"})
