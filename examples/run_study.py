#!/usr/bin/env python3
"""Run the full study and write results/study.json."""

from __future__ import annotations

import json
from pathlib import Path

from worksun.study import run_study


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    results_dir = root / "results"
    results_dir.mkdir(exist_ok=True)
    result = run_study(processes=4, verbose=True)
    out = results_dir / "study.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(root)}")


if __name__ == "__main__":
    main()
