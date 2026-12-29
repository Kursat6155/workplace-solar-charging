# Contributing

Thank you for considering a contribution to `workplace-solar-charging`.

1. Open an issue or describe the change clearly before a large pull request.
2. Keep the public language professional English, with SI units and consistent terms.
3. Do not add invented data, statistics, users, or results. Any illustrative data
   must be labelled as illustrative.
4. Install the development and study extras with `pip install -e ".[dev,study]"`.
5. Run `ruff check .` and `pytest -q` before submitting.
6. If you change the model, parameters, or data, regenerate `results/study.json`
   with `python examples/run_study.py`, then regenerate the figures with
   `python examples/make_figures.py`, and include both in the pull request.
7. The derived data files are built with `python tools/make_data.py PATH` from
   the downloaded raw CSVs; do not commit the raw downloads.

Please report bugs and feature requests through the GitHub issue templates.
