"""Generate web/og.png (1280x640) with the title and the cloudy-day curves."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

BLUE = "#0072B2"
ORANGE = "#D55E00"
GREEN = "#009E73"
INK = "#14213a"
SOFT = "#51607a"
LINE = "#c9d1d9"
PAPER = "#f3f5f4"
SUN = "#E8B06A"


def main() -> int:
    study = json.loads((ROOT / "results" / "study.json").read_text("utf-8"))
    day = study["cloudy_day_atlanta_until5"]
    start = 20
    stop = 76
    hours = (np.arange(start, stop) + 0.5) * 0.25
    sun = np.asarray(day["sun_kw"][start:stop], dtype=float)
    rules = [
        ("now", "Charge on arrival", BLUE),
        ("wait", "Wait for the sun", ORANGE),
        ("steady", "Steady plus sun", GREEN),
    ]
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.facecolor": "#ffffff",
            "figure.facecolor": PAPER,
            "savefig.facecolor": PAPER,
        }
    )
    fig = plt.figure(figsize=(12.8, 6.4), dpi=100)
    fig.patch.set_facecolor(PAPER)
    ax = fig.add_axes([0.40, 0.14, 0.56, 0.58])
    ax.fill_between(hours, sun, color=SUN, alpha=0.55, linewidth=0, label="Sun available")
    for key, label, color in rules:
        values = np.asarray(day[key][start:stop], dtype=float)
        ax.plot(hours, values, color=color, lw=3.6, label=label, solid_capstyle="round")
    ax.set_xlim(5, 19)
    ax.set_ylim(0, 112)
    ax.set_xlabel("Local time (h)", fontsize=17, color=INK)
    ax.set_ylabel("Grid power (kW)", fontsize=17, color=INK)
    ax.set_xticks([5, 9, 13, 17, 19])
    ax.set_xticklabels(["05:00", "09:00", "13:00", "17:00", "19:00"])
    ax.tick_params(labelsize=13, colors=SOFT, length=4)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(LINE)
    ax.grid(True, color=LINE, lw=1.0, ls=(0, (2, 4)), alpha=0.8)
    ax.legend(
        loc="upper left",
        frameon=False,
        fontsize=13,
        labelcolor=INK,
    )
    fig.text(
        0.05,
        0.90,
        "Can cars charge with the sun?",
        fontsize=39,
        fontweight="bold",
        color=INK,
        ha="left",
        va="center",
    )
    fig.text(
        0.05,
        0.68,
        "Follow the sun,\nthen a cloud comes.",
        fontsize=24,
        color=INK,
        ha="left",
        va="center",
        linespacing=1.25,
    )
    fig.text(
        0.05,
        0.46,
        "Three charging rules,\n261 weekdays\nin 2015",
        fontsize=16,
        color=SOFT,
        ha="left",
        va="center",
        linespacing=1.35,
    )
    fig.text(
        0.05,
        0.27,
        "Atlanta, 100 kWp,\ncloudy day\n" + day["date"],
        fontsize=16,
        color=INK,
        ha="left",
        va="center",
        linespacing=1.35,
    )
    out = ROOT / "web" / "og.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100)
    plt.close(fig)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
