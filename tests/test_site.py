"""The site: its index from published runs, the prose pages from Markdown, and the whole build.

Runs are collected from the committed records (yani 0.37.0 as the newest,
the converted 0.21.0 records as the run before), so nothing is published,
solved or downloaded.
"""
import json

import pytest
from vv.publish import blob_id, collect

from yani_verify import site
from yani_verify.benchmarks import FISPACT, MEASUREMENT, libraries
from yani_verify.project import PROJECT

APPLES = libraries().APPLES_TO_APPLES


def _run(code, tag):
    run = collect(PROJECT, models=["fns-decay-heat"], libraries=[APPLES], codes=[code])
    run.tag, run.date = tag, "2026-11-28T00:00:00+00:00"
    return run


@pytest.fixture(scope="module")
def runs():
    return [_run("yani==0.37.0", "vv-new"), _run("yani==0.21.0", "vv-old")]


def test_the_index_has_a_row_per_case_with_distances_now_and_before(runs, tmp_path):
    index = site.build_index(runs, tmp_path)
    assert index["run"]["tag"] == "vv-new" and index["previous_run"]["tag"] == "vv-old"
    assert set(index["models"]) == {"fns-decay-heat", "effective-cross-sections", "fission-decay-heat"}
    rows = {r["item"]: r for r in index["benchmarks"]}
    assert len(rows) == 132
    fe = rows["Fe/2000exp_5min"]
    assert (fe["model"], fe["library"], fe["group"], fe["case"]) == ("fns-decay-heat", APPLES, "Fe", "2000exp_5min")
    assert set(fe["files"]) == {"yani", MEASUREMENT, FISPACT}
    assert fe["build"].startswith("0.37.0+g")
    assert set(fe["distances"]) == set(fe["previous"]["distances"]) == {MEASUREMENT, FISPACT}
    # Co/1996exp_5min has no FISPACT-II curve.
    assert set(rows["Co/1996exp_5min"]["distances"]) == {MEASUREMENT}
    # Each record is in the site as its exact published bytes.
    for label, path in fe["files"].items():
        data = (tmp_path / path).read_bytes()
        assert path == f"records/{blob_id(data)}.json"
        assert json.loads(data)["item"] == "Fe/2000exp_5min"


def test_the_index_distances_are_the_release_check_grades(runs):
    rows = {r["item"]: r for r in site.build_index(runs[:1])["benchmarks"]}
    grades = PROJECT.grades(runs[0])
    for (model, library, code, item), grade in grades.items():
        assert rows[item]["distances"] == pytest.approx(grade.distances)
    assert "previous" not in rows["Fe/2000exp_5min"]


def test_with_no_published_run_the_index_names_no_cases():
    index = site.build_index([])
    assert index["run"] is None and index["benchmarks"] == []


def test_markdown_links_to_pages_point_at_their_html():
    body, title = site.render_markdown(
        "# A *page*\n\nSee [the method](methodology.md), [a section](benchmarks/fns-decay-heat.md#the-result),"
        " [this one](#top), [CoNDERC](https://nds.iaea.org/conderc/fusion/) and [raw](https://x.org/a.md).\n\n"
        "!!! note \"Careful\"\n\n    An admonition.\n\n| a | b |\n| - | - |\n| 1 | 2 |\n")
    assert title == "A page"
    assert 'href="methodology.html"' in body
    assert 'href="benchmarks/fns-decay-heat.html#the-result"' in body
    assert 'href="#top"' in body and 'href="https://x.org/a.md"' in body
    assert 'class="admonition note"' in body and "<table>" in body


def test_the_navigation_marks_the_current_page_with_links_relative_to_it():
    nav = site.nav_html("studies/temperature.html", "../")
    assert '<a href="../index.html">Results</a>' in nav
    assert '<a href="../studies/temperature.html" aria-current="page">Temperature</a>' in nav
    assert nav.count('aria-current="page"') == 1


def test_the_build_writes_the_explorer_every_prose_page_and_the_shared_assets(runs, tmp_path):
    out = tmp_path / "site"
    index = site.build(out, runs)
    for name in ("index.html", "index.json", "vv.css", "vv.js", "site.css"):
        assert (out / name).is_file(), name
    landing = (out / "index.html").read_text()
    assert "<!-- vv:header -->" not in landing and 'aria-current="page">Results</a>' in landing
    assert json.loads((out / "index.json").read_text())["run"] == index["run"]
    for title, source, page in site.PAGES:
        text = (out / page).read_text()
        assert "<article class=\"prose\">" in text and f'aria-current="page">{title}</a>' in text, page
        prefix = "../" * page.count("/")
        assert f'href="{prefix}vv.css"' in text
    # Every link between pages lands on a page the site has.
    pages = {page for _, _, page in site.PAGES} | {"index.html"}
    overview = (out / "overview.html").read_text()
    for target in ("methodology.html", "benchmarks/fns-decay-heat.html", "contributing.html"):
        assert f'href="{target}' in overview and target in pages
