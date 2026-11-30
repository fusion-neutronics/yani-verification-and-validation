# YANI verification and validation

This repository hosts simulation results and repository scripts for running YANI and compare the results with open benchmarks

**The site showing the results is at
<https://fusion-neutronics.github.io/yani-verification-and-validation/>.**

[yani]: https://github.com/fusion-neutronics/yani

## The benchmarks

| benchmark | what is measured | cases | another code's results |
| --- | --- | ---: | --- |
| [FNS decay heat](benchmarks/fns_decay_heat) | specific decay heat after a 14 MeV irradiation | 132 | yes, TENDL-2017 |
| [Effective cross sections](benchmarks/effective_cross_sections) | spectrum-averaged cross sections in 23 fields | 365 | yes, TENDL-2017 |

Both are published by the IAEA through [CoNDERC][conderc]. What makes these
archives worth building on is that each one carries three things, not one:

* **The measurement.** Decay heat measured at FNS after a 14 MeV irradiation,
  and effective cross sections measured by foil activation, each with its
  experimental uncertainty. This is the part that makes a run validation rather
  than a code comparison.
* **The conditions needed to reproduce it.** The neutron field as group fluxes,
  and for the decay-heat cases the foil composition and mass and the irradiation
  and cooling schedule. So a case is defined by the archive itself rather than by
  our reading of a paper.
* **Another code's calculated results for the same cases**, produced with
  FISPACT-II. So every plot here shows the measurement, yani, and an independent
  inventory code, and a disagreement can be attributed rather than just noted.

Those published calculations used TENDL-2017 cross sections and UKAEA's
`decay_2012` decay library, so the default combination for the yani runs is
`tendl-2017+ukdd-2012`, which keeps the comparison like for like. `ukdd-2012`
is yani's keyword for that library (yani 0.37.0 and later): decay_2012 data
processed for FISPACT-II by UKAEA, from
https://git.oecd-nea.org/fispact/nuclear_data, licensed under CC BY 4.0.

[conderc]: https://nds.iaea.org/conderc/

**If you know of an open benchmark that is not here,
[raise an issue](../../issues) and we will add it.**

## Running one

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python benchmarks/fns_decay_heat/run.py --case Fe
python benchmarks/fns_decay_heat/run.py --list
```

## Error bars on the calculated side

yani can propagate nuclear-data uncertainty, so both benchmarks take
`--uncertainty`: the activation cross sections are resampled from their ENDF
MF=33 covariance, folded against the benchmark's own spectrum, and the schedule
re-solved per replica.

```bash
python benchmarks/fns_decay_heat/run.py --case Fe --uncertainty --samples 32
```

It is off by default because it costs one solve per replica rather than one in
total. On the iron foil it reports:

```
measurement sigma 5.4% (median), 0/21 yani points inside it
nuclear-data sigma on yani 16.7% (median), 21/21 points agreeing within the two combined
covariance:  2572 nuclide(s) perturbed, 5 with none published
             rate coverage down to 1% (Li7 (n,d))
```

That is the band doing the job it exists for. yani and FISPACT-II both sit 7.3%
from the measurement on this foil, which is outside the measurement's own 5.4%
at every one of its 21 points. Against the nuclear data's 16.7%, every point
agrees. The two codes are not both wrong about the physics; they are both
reading cross sections that are not known to better than that.

A run says what it left out rather than letting a small sigma read as "well
known": which nuclides carry no published covariance, how much of each reaction
rate the covariance grid actually spans, and which sources are not propagated at
all. [The methodology page](docs/methodology.md) says what it covers, why the
band is an ensemble spread rather than a quadrature sum, and what is still held
at its evaluated value.


## Running all of it

```bash
python tools/run_all.py --plan      # what would run, and roughly how long
python tools/run_all.py             # run it
```

`--plan` prints the exact commands and an estimate, and checks the things worth
knowing before starting rather than three hours in: whether yani is installed,
whether the benchmark data is there, and whether the disk can hold the nuclear
data a full run caches. It runs nothing.

**Every stage resumes.** Sweeps write after each solve, through a temporary file
and a rename, and skip what is already in their output. So Ctrl-C is safe, a run
can be split across days, and re-running after a crash costs only the solve that
was in flight. Nothing needs to be finished in one sitting.

Useful shapes for a long run:

```bash
# just the like-for-like combination, all 132 decay-heat experiments
python tools/run_all.py --stage fns --combination tendl-2017+ukdd-2012

# every combination, but only the campaign that covers all 73 foils
python tools/run_all.py --experiment 2000exp_5min

# a machine with cores to spare
python tools/run_all.py --workers 8

# with nuclear-data error bars; --plan folds the replica count into the estimate
python tools/run_all.py --plan --uncertainty --samples 32

# rebuild the pages from results already on disk, solving nothing
python tools/run_all.py --stage site
```

## The site

The site is built in CI and needs neither yani nor nuclear data:

```bash
pip install -r requirements-docs.txt
python tools/build_site.py          # the sweep pages and figures, into docs/benchmarks/
python -m yani_verify.site site     # the whole site, into site/
python -m http.server -d site       # preview at http://localhost:8000
```

Its landing page (`web/index.html`) is the results explorer, in the style of the yamc verification
and validation site and on the shared `vv` styles and helpers: every case of the newest published run,
its distance from the measurement and from FISPACT-II, and how that moved since the run before. Every
page under `docs/` is rendered from its Markdown into the same site, with the same header.

A solve is single-threaded and takes a couple of minutes, most of it spent
reducing a 2800-nuclide network down to what one foil can reach, so `--workers`
is close to a linear speed-up. It costs about 1.6 GB of memory per worker, which
is what sets the sensible ceiling rather than the core count.

The OpenMC comparison is a stage of its own and stays off unless you point it at
a depletion chain, since it needs an OpenMC install and an HDF5 cross-section
library the rest does not:

```bash
python benchmarks/fns_decay_heat/run_openmc.py --list-chains
python tools/run_all.py --stage openmc --openmc-chain chain_endfb81_fast.xml
```

## Recording results with `vv`

Results are also kept as one record per item, in the format the yamc
verification and validation repository uses, through the shared `vv` package
(`vv.toml` names this repository's project, `yani_verify.project`). Each yani
version runs in its own environment, so two builds can be compared:

```bash
vv plan --models all --libraries tendl-2017+ukdd-2012 --codes yani==0.37.0
vv run  --models fns-decay-heat --libraries tendl-2017+ukdd-2012 --codes yani==0.37.0
vv compare --models all --libraries tendl-2017+ukdd-2012 --codes yani==0.37.0
vv run  --release-check yani@5d64f58
```

* **Models** are the benchmarks: `fns-decay-heat` (132 experiments),
  `effective-cross-sections` (365 spectrum and reaction pairs) and
  `fission-decay-heat` (13 curves).
* **Libraries** are the data combinations of `benchmarks/common/libraries.py`.
* **Codes** are `yani==<version>` from PyPI, or `yani@<commit>` built from a
  fusion-neutronics/yamc-and-yani checkout (`$YANI_CORE_ROOT`, else
  `../yamc-and-yani`). There is no default version. Environments are kept in
  `~/.cache/yani-verification/envs/`.

A run writes `benchmarks/<name>/cache/<combination>/yani/<item>/<build>.json`
and skips any item already recorded for that build and combination, so it
resumes. The measurement and FISPACT-II's published results are committed
records too, under `benchmarks/<name>/references/`, read from the benchmark's
data file (`python -m yani_verify.references` rewrites them after a data file
changes). The sweeps' result files from yani 0.21.0 were converted to records
once, with `python -m yani_verify.convert`.

Neither reference is taken to be right, so results are graded by their
distance from each one, the mean |ln(C/R)| over the compared points, not in
bands.

### Checking a yani release

Before a yani release is tagged, run the release check on the commit to be
tagged, from this checkout with fusion-neutronics/yamc-and-yani beside it
(`../yamc-and-yani`, or `$YANI_CORE_ROOT`):

```bash
vv run --release-check yani@<commit>
```

It builds yani at that commit, solves FNS decay heat and the effective cross
sections on `tendl-2017+ukdd-2012`, the data FISPACT-II's published results
used (497 cases, about half an hour once yani is built), and compares them
with the last published run. It flags every case that has moved more than 0.1
percentage point further from the measurement or from FISPACT-II. It only
reports. When a result moves away, it is either a
regression or a sign that the reference it moved away from is wrong, and the
release notes should say which. Once the release is out, publish a run of it
(`vv publish`), so the next release is checked against this one.

This replaces the nightly regression workflow, which solved one FNS foil
against a pinned number: the check covers every case of both benchmarks, and
compares like with like by naming the yani build it checks.

### Disk

yani caches nuclear data in the platform's cache directory (`yani.cache_dir()`
reports it: `~/.cache/yamc` on Linux, `~/Library/Caches/yamc` on macOS),
fetching what a calculation needs on first use, one folder per published
release of each library. TENDL-2017 comes to about 13 GB. The eleven combinations name
five libraries between them, so a full run is tens of gigabytes in that cache.
`--plan` checks for headroom and says so if there is not any.

## Layout

```
benchmarks/<name>/build_data.py    the published archive -> committed JSON
benchmarks/<name>/data/            that JSON
benchmarks/<name>/run.py           one case
benchmarks/<name>/sweep.py         every case x every data combination
benchmarks/<name>/results/         what the sweeps wrote; the benchmark pages read these
benchmarks/common/libraries.py     the nuclear-data combinations, shared
benchmarks/<name>/cache/           vv records of yani's results, per combination and build
benchmarks/<name>/references/      committed measurement and FISPACT-II records
tools/build_site.py                results -> docs/benchmarks/ pages and figures
web/                               the results explorer page and its styles
yani_verify/                       the vv project: benchmarks, environments, runs, references, site
vv.toml                            points vv at that project
```
