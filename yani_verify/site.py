"""Build the site: the results explorer from the published runs, and the prose pages from Markdown.

    python tools/build_site.py          # the sweep pages and figures, into docs/benchmarks/
    python -m yani_verify.site site     # the whole site, into site/

The landing page (``web/index.html``) is the results explorer, in the style of
the yamc verification and validation site and on the shared ``vv`` assets. It
reads ``index.json``, written here from the newest published run (and the one
before, to show what moved), and lazy-loads each record from ``records/``.

Every page under ``docs/`` is rendered from its Markdown into the same site,
with the same header and styles: the overview, the methodology, the benchmark
pages (``tools/build_site.py`` writes those from the sweeps), the studies,
the proposed campaign and how to add a benchmark. Nothing is simulated and no
nuclear data is read.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import time
from pathlib import Path

from vv import site as vv_site
from vv.publish import shown_runs
from vv.records import decode

from .benchmarks import BENCHMARKS_BY_KEY, FISPACT, MEASUREMENT, REPO_ROOT
from .run_task import CODE

DOCS = REPO_ROOT / "docs"
WEB = REPO_ROOT / "web"
SITE_NAME = "yani verification and validation"
REPOSITORY = "https://github.com/fusion-neutronics/yani-verification-and-validation"

PAGES = [
    # (title, Markdown under docs/, page in the site)
    ("Overview", "index.md", "overview.html"),
    ("How the comparisons are made", "methodology.md", "methodology.html"),
    ("FNS decay heat", "benchmarks/fns-decay-heat.md", "benchmarks/fns-decay-heat.html"),
    ("Effective cross sections", "benchmarks/effective-cross-sections.md", "benchmarks/effective-cross-sections.html"),
    ("Fission decay heat", "benchmarks/fission-decay-heat.md", "benchmarks/fission-decay-heat.html"),
    ("Self-shielding", "studies/self-shielding.md", "studies/self-shielding.html"),
    ("Temperature", "studies/temperature.md", "studies/temperature.html"),
    ("Group structure", "studies/group-structure.md", "studies/group-structure.html"),
    ("Proposal for a new campaign", "proposed-experiments.md", "proposed-experiments.html"),
    ("Add a benchmark", "contributing.md", "contributing.html"),
]
"""The prose pages, in the order the navigation lists them after the results."""

NAV = [("Results", "index.html")] + [(title, page) for title, _, page in PAGES]

MODELS = {
    "fns-decay-heat": {
        "label": "FNS decay heat", "kind": "curve", "group": "Foil", "case": "Experiment",
        "time": "times", "time_unit_key": "time_unit", "value": "heat_uW_per_g",
        "sigma": "heat_sigma_uW_per_g", "unit": "µW/g", "quantity": "Decay heat",
        "page": "benchmarks/fns-decay-heat.html"},
    "effective-cross-sections": {
        "label": "Effective cross sections", "kind": "scalar", "group": "Spectrum", "case": "Reaction",
        "value": "barns", "sigma": "sigma_barns", "unit": "b", "quantity": "Effective cross section",
        "page": "benchmarks/effective-cross-sections.html"},
    "fission-decay-heat": {
        "label": "Fission decay heat", "kind": "curve", "group": "System", "case": "Dataset",
        "time": "times_s", "time_unit": "seconds", "value": "total_MeV_per_fission_s",
        "sigma": "total_sigma_MeV_per_fission_s", "unit": "MeV/fission", "quantity": "Decay power",
        "note": "In the archive's convention: t·f(t) for a burst, per unit fission rate for a finite irradiation.",
        "page": "benchmarks/fission-decay-heat.html"},
}
"""What the explorer needs to show each benchmark: its labels, and which result keys hold what."""

REFERENCES = {MEASUREMENT: "Measurement", FISPACT: "FISPACT-II"}
"""The references a result is compared with, by the label their records are filed under."""


# --- the index ---------------------------------------------------------------


def _rows(run, site=None) -> list[dict]:
    """One row per benchmark item of ``run``: its records, and yani's distance from each reference."""
    out = []
    for (model, library, item), by_label in sorted(vv_site.item_records(REPO_ROOT, run, site).items()):
        benchmark = BENCHMARKS_BY_KEY.get(model)
        if benchmark is None:
            continue
        results = {label: decode(v["record"].get("results") or {}) for label, v in by_label.items()}
        yani = by_label.get(CODE)
        group, _, case = item.partition("/")
        out.append({
            "id": f"{model}/{library}/{item}",
            "model": model, "library": library, "item": item, "group": group, "case": case,
            "files": {label: v["file"] for label, v in by_label.items()},
            "build": yani["record"]["code_identity"].get("build_id") if yani else None,
            "distances": benchmark.distances(results[CODE], {k: r for k, r in results.items() if k != CODE})
            if yani else {},
        })
    return out


def build_index(runs=None, site=None) -> dict:
    """The index of the newest published run, with the run before's distances beside each row.

    ``runs`` defaults to the runs the site shows (:func:`vv.publish.shown_runs`).
    With no published run the index names no benchmarks.
    """
    runs = shown_runs(REPO_ROOT) if runs is None else runs
    run = runs[0] if runs else None
    previous = runs[1] if len(runs) > 1 else None
    rows = _rows(run, site) if run else []
    if previous is not None:
        before = {r["id"]: r for r in _rows(previous)}
        for r in rows:
            was = before.get(r["id"])
            r["previous"] = {"build": was["build"], "distances": was["distances"]} if was else None
    return {
        "schema_version": 1,
        "generated_unix": int(time.time()),
        "run": vv_site.run_summary(run),
        "previous_run": vv_site.run_summary(previous),
        "models": MODELS,
        "references": REFERENCES,
        "code": CODE,
        "benchmarks": rows,
    }


# --- pages -------------------------------------------------------------------


def nav_html(current: str, prefix: str) -> str:
    """The site navigation, marking ``current`` (a page path), with links relative by ``prefix``."""
    links = []
    for title, page in NAV:
        here = ' aria-current="page"' if page == current else ""
        links.append(f'<a href="{prefix}{page}"{here}>{html.escape(title)}</a>')
    return '<nav class="site" aria-label="Site">' + "".join(links) + "</nav>"


def header_html(current: str, prefix: str) -> str:
    return (f'<header class="page"><p class="site-name"><a href="{prefix}index.html">{SITE_NAME}</a></p>'
            f"{nav_html(current, prefix)}</header>")


_MD_LINK = re.compile(r'href="(?![a-z][a-z0-9+.-]*:|/|#)([^"#]*?)\.md(#[^"]*)?"')


def render_markdown(text: str) -> tuple[str, str | None]:
    """``(html, title)`` of a Markdown page, with links to other pages pointing at their ``.html``."""
    import markdown

    md = markdown.Markdown(extensions=["tables", "fenced_code", "attr_list", "def_list", "md_in_html",
                                       "admonition", "toc", "sane_lists"])
    body = md.convert(text)
    body = _MD_LINK.sub(lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', body)
    title = None
    first = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    if first:
        title = html.unescape(re.sub(r"<[^>]+>", "", first.group(1))).strip()
    return body, title


def prose_page(source: Path, page: str, nav_title: str) -> str:
    """One prose page in the site's frame."""
    body, title = render_markdown(source.read_text())
    prefix = "../" * page.count("/")
    edit = f"{REPOSITORY}/blob/main/docs/{source.relative_to(DOCS).as_posix()}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title or nav_title)} · yani V&amp;V</title>
<link rel="stylesheet" href="{prefix}vv.css">
<link rel="stylesheet" href="{prefix}site.css">
</head>
<body>
<main>
{header_html(page, prefix)}
<article class="prose">
{body}
</article>
<footer>Rendered from <a href="{edit}">docs/{source.relative_to(DOCS).as_posix()}</a>.</footer>
</main>
</body>
</html>
"""


def build(out: Path | str, runs=None) -> dict:
    """Write the whole site into ``out``; return its index."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    vv_site.copy_assets(out)
    shutil.copyfile(WEB / "site.css", out / "site.css")
    landing = (WEB / "index.html").read_text().replace("<!-- vv:header -->", header_html("index.html", ""))
    (out / "index.html").write_text(landing)
    index = build_index(runs, out)
    (out / "index.json").write_text(json.dumps(index, separators=(",", ":"), allow_nan=False))
    for title, source, page in PAGES:
        path = out / page
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prose_page(DOCS / source, page, title))
    figures = DOCS / "benchmarks" / "figures"
    if figures.is_dir():
        shutil.copytree(figures, out / "benchmarks" / "figures")
    return index


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m yani_verify.site", description=__doc__.split("\n\n")[0])
    ap.add_argument("out", nargs="?", default="site", help="folder to write the site into (default: site)")
    args = ap.parse_args(argv)
    index = build(args.out)
    run = index["run"]
    print(f"{args.out}: {len(index['benchmarks'])} benchmark rows"
          + (f" from run {run['tag']}" if run else " (no published run yet)")
          + f", {len(PAGES)} prose pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
