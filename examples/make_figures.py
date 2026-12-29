#!/usr/bin/env python3
"""Generate the three README/METHOD figures from results/study.json."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"
IMG.mkdir(parents=True, exist_ok=True)

COLORS = {
    "now": "#0072B2",     # blue
    "wait": "#D55E00",    # vermillion
    "steady": "#009E73",  # bluish green
}
INK = "#222222"
GRID = "#DDDDDD"
SUN = "#F0E442"
LABELS = {"now": "now", "wait": "wait", "steady": "steady"}


def _style(ax) -> None:
    ax.set_facecolor("white")
    ax.tick_params(colors=INK, labelsize=9)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#777777")
    ax.grid(True, color=GRID, linewidth=0.7, alpha=0.8)
    ax.set_axisbelow(True)


def _clock_axis() -> np.ndarray:
    return (np.arange(96) + 0.5) / 4.0


def make_hero(data: dict) -> None:
    profile = data["cloudy_day_atlanta_until5"]
    clocks = _clock_axis()
    mask = (clocks >= 5.0 - 1e-9) & (clocks <= 19.0 + 1e-9)
    x = clocks[mask]
    fig, ax = plt.subplots(figsize=(7.4, 4.3), facecolor="white")
    _style(ax)
    sun = np.asarray(profile["sun_kw"], dtype=float)[mask]
    ax.fill_between(x, 0.0, sun, color=SUN, alpha=0.35, linewidth=0, label="available sun")
    ax.plot(x, sun, color="#B8A900", linewidth=1.0, alpha=0.8)
    max_grid = 0.0
    for rule in ("now", "wait", "steady"):
        y = np.asarray(profile[rule], dtype=float)[mask]
        max_grid = max(max_grid, float(np.max(y)))
        ax.plot(x, y, color=COLORS[rule], linewidth=2.0, solid_joinstyle="round")
    ax.set_xlim(5.0, 19.0)
    ax.set_ylim(0.0, max(1.05 * max_grid, 1.05 * float(sun.max()), 1.0))
    ax.set_xlabel("local clock time (h)", color=INK, fontsize=10)
    ax.set_ylabel("grid power (kW)", color=INK, fontsize=10)
    ax.set_title("Cloudy day in Atlanta, cars stay until 5 pm", color=INK, fontsize=12)
    ax.set_xticks([5, 7, 9, 11, 13, 15, 17, 19])
    ax.text(13.2, 2.6, "sun", color="#7A6A00", fontsize=8)
    # Direct labels placed near each line's highest point, with small offsets.
    used = []
    for rule in ("now", "wait", "steady"):
        y = np.asarray(profile[rule], dtype=float)[mask]
        idx = int(np.argmax(y))
        x0 = float(x[min(max(idx, 4), len(x) - 11)])
        y0 = float(y[min(max(idx, 4), len(x) - 11)])
        dx = 0.25
        dy = 0.0
        for _ in range(20):
            candidate = (x0 + dx, y0 + dy)
            separate = all(
                abs(candidate[0] - u[0]) > 1.0
                or abs(candidate[1] - u[1]) > 0.07 * ax.get_ylim()[1]
                for u in used
            )
            if separate:
                break
            dy += 0.07 * ax.get_ylim()[1]
        used.append(candidate)
        ax.annotate(
            LABELS[rule],
            xy=(x0, y0),
            xytext=candidate,
            color=COLORS[rule],
            fontsize=10,
            fontweight="bold",
            arrowprops={"arrowstyle": "-", "color": COLORS[rule], "linewidth": 0.9},
        )
    ax.text(0.02, 0.93, f"date: {profile['date']}", transform=ax.transAxes,
            fontsize=9, color="#555555")
    fig.tight_layout()
    fig.savefig(IMG / "hero.png", dpi=150, facecolor="white")
    plt.close(fig)


def make_year(data: dict) -> None:
    rows = [r for r in data["table"] if r["city"] == "atlanta" and r["kwp"] == 100]
    best = {r["stay"]: r for r in data["best_possible"] if r["city"] == "atlanta"}
    fig, ax = plt.subplots(figsize=(6.6, 4.5), facecolor="white")
    _style(ax)
    label_offsets = {
        ("now", "until5"): ((8, -10), "left", "top"),
        ("now", "recorded"): ((-8, 9), "right", "bottom"),
        ("wait", "until5"): ((-9, -11), "right", "top"),
        ("wait", "recorded"): ((8, -11), "left", "top"),
        ("steady", "until5"): ((6, 6), "left", "bottom"),
        ("steady", "recorded"): ((7, -12), "left", "top"),
    }
    for rule in ("now", "wait", "steady"):
        for stay, filled in (("recorded", False), ("until5", True)):
            row = next(r for r in rows if r["rule"] == rule and r["stay"] == stay)
            ax.scatter(
                row["peak_kw"],
                row["share"],
                s=78,
                facecolor=COLORS[rule] if filled else "white",
                edgecolor=COLORS[rule],
                linewidth=1.8,
                marker="o",
                zorder=4,
            )
            tag = "until 5" if stay == "until5" else "recorded"
            (dx, dy), ha, va = label_offsets[(rule, stay)]
            ax.annotate(
                f"{rule}, {tag}",
                xy=(row["peak_kw"], row["share"]),
                xytext=(dx, dy),
                textcoords="offset points",
                ha=ha,
                va=va,
                fontsize=8,
                color=COLORS[rule],
            )
    for stay, filled in (("recorded", False), ("until5", True)):
        row = best[stay]
        ax.scatter(
            row["min_peak_kw"],
            row["share"],
            s=110,
            facecolor=INK if filled else "white",
            edgecolor=INK,
            linewidth=1.6,
            marker="D",
            zorder=5,
        )
        tag = "best, until 5" if stay == "until5" else "best, recorded"
        ax.annotate(
            tag,
            xy=(row["min_peak_kw"], row["share"]),
            xytext=(7, -12 if stay == "until5" else 7),
            textcoords="offset points",
            fontsize=8,
            color=INK,
        )
    ax.set_xlabel("year grid peak (kW)", color=INK, fontsize=10)
    ax.set_ylabel("solar share of car energy", color=INK, fontsize=10)
    ax.set_title("Atlanta: solar share and worst grid peak", color=INK, fontsize=12)
    ax.set_xlim(10, 108)
    ax.set_ylim(0.55, 1.0)
    # A small key for fill meaning, without duplicating colors.
    ax.scatter([], [], s=70, facecolor=INK, edgecolor=INK, marker="o", label="filled: until 5 pm")
    ax.scatter([], [], s=70, facecolor="white", edgecolor=INK, marker="o", label="open: recorded")
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(IMG / "year.png", dpi=150, facecolor="white")
    plt.close(fig)


def make_size(data: dict) -> None:
    rows = [r for r in data["table"] if r["city"] == "atlanta" and r["stay"] == "until5"]
    sizes = sorted({r["kwp"] for r in rows})
    fig, axes = plt.subplots(1, 2, figsize=(9.0, 3.9), facecolor="white")
    for ax in axes:
        _style(ax)
    for rule in ("now", "wait", "steady"):
        subset = sorted(
            [r for r in rows if r["rule"] == rule], key=lambda r: r["kwp"]
        )
        x = [r["kwp"] for r in subset]
        shares = [r["share"] for r in subset]
        peaks = [r["peak_kw"] for r in subset]
        axes[0].plot(x, shares, color=COLORS[rule], linewidth=2.0, marker="o", markersize=4)
        axes[1].plot(x, peaks, color=COLORS[rule], linewidth=2.0, marker="o", markersize=4)
        axes[0].annotate(
            rule,
            xy=(x[-1], shares[-1]),
            xytext=(4, 0),
            textcoords="offset points",
            va="center",
            fontsize=8,
            color=COLORS[rule],
        )
        axes[1].annotate(
            rule,
            xy=(x[-1], peaks[-1]),
            xytext=(4, 0),
            textcoords="offset points",
            va="center",
            fontsize=8,
            color=COLORS[rule],
        )
    axes[0].set_xlabel("canopy size (kWp)", color=INK, fontsize=10)
    axes[0].set_ylabel("solar share", color=INK, fontsize=10)
    axes[0].set_title("Solar share", color=INK, fontsize=11)
    axes[0].set_ylim(0.0, 1.02)
    axes[1].set_xlabel("canopy size (kWp)", color=INK, fontsize=10)
    axes[1].set_ylabel("year grid peak (kW)", color=INK, fontsize=10)
    axes[1].set_title("Grid peak", color=INK, fontsize=11)
    for ax in axes:
        ax.set_xlim(-8, max(sizes) + 32)
        ax.set_xticks(sizes)
    fig.suptitle("Atlanta, cars stay until 5 pm", color=INK, fontsize=12)
    fig.tight_layout()
    fig.savefig(IMG / "size.png", dpi=150, facecolor="white")
    plt.close(fig)


def main() -> None:
    data = json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))
    make_hero(data)
    make_year(data)
    make_size(data)
    print("wrote docs/img/hero.png, year.png, size.png")


if __name__ == "__main__":
    main()
