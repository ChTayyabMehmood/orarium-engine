"""Render the experiment figures from recorded per-seed evidence."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

COLORS = {"ga": "#88432c", "sa": "#174c6c"}


def chart_data(rows, method, field, budget):
    values = []
    for row in (r for r in rows if r["method"] == method):
        points = iter(row["convergence"])
        current = next(points)
        following = next(points, None)
        series = []
        for evaluation in range(1, budget + 1):
            if following and evaluation == following["evaluations"]:
                current, following = following, next(points, None)
            series.append(current[field])
        values.append(series)
    return np.array(values)


def plot(result, field, title, ylabel, output):
    fig, ax = plt.subplots(figsize=(8.4, 3.7), layout="constrained")
    budget = result["parameters"]["evaluations"]
    x = range(1, budget + 1)
    for method in ("ga", "sa"):
        values = chart_data(result["runs"], method, field, budget)
        mean, sd = values.mean(axis=0), values.std(axis=0, ddof=1)
        ax.plot(x, mean, label=method.upper(), color=COLORS[method], linewidth=2.2, drawstyle="steps-post")
        ax.fill_between(x, np.maximum(0, mean - sd), mean + sd, color=COLORS[method], step="post", alpha=.12)
    ax.set(title=title, xlabel="Objective evaluations", ylabel=ylabel, xlim=(1, budget))
    ax.grid(axis="y", color="#dce1e8")
    ax.legend(frameon=False)
    fig.savefig(output, dpi=190)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    def load(name):
        return json.loads((args.evidence / f"{name}.json").read_text(encoding="utf-8"))

    args.out.mkdir(parents=True, exist_ok=True)
    cold = [load(f"cold-{size}") for size in (8, 15, 23)]
    plot(cold[-1], "hard", "Cold start across the full department", "Best hard penalty", args.out / "cold-convergence.png")
    plot(load("improve"), "soft", "Improvement from the same feasible timetable", "Best soft penalty", args.out / "feasible-convergence.png")

    fig, ax = plt.subplots(figsize=(8.4, 3.6), layout="constrained")
    x = [case["size"]["blocks"] for case in cold]
    for method in ("ga", "sa"):
        runtime = [case["summary"][method]["runtime_sec"] for case in cold]
        ax.errorbar(x, [v["mean"] for v in runtime], yerr=[v["stdev"] for v in runtime],
                    label=method.upper(), marker="o", color=COLORS[method], capsize=4)
    ax.set(title="Mean runtime at the same evaluation budget", xlabel="Required session blocks", ylabel="Wall time (seconds)", xticks=x)
    ax.grid(axis="y", color="#dce1e8")
    ax.legend(frameon=False)
    fig.savefig(args.out / "scaling.png", dpi=190)
    plt.close(fig)


if __name__ == "__main__":
    main()
