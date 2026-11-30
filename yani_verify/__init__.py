"""yani verification and validation on the shared ``vv`` package.

* :mod:`yani_verify.benchmarks`: the benchmarks as models, their items,
  references and solvers.
* :mod:`yani_verify.references`: the committed measurement and FISPACT-II
  reference records.
* :mod:`yani_verify.environments`: one Python environment per yani version.
* :mod:`yani_verify.run_task`: solving one benchmark on one combination,
  writing a record per item.
* :mod:`yani_verify.project`: the project ``vv plan`` / ``vv run`` /
  ``vv compare`` / ``vv publish`` / ``vv run --release-check`` use.
* :mod:`yani_verify.convert`: the one-off conversion of the old result files.
"""
