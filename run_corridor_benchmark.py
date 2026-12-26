"""Benchmark runner for the 3-intersection arterial corridor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from traffic_sim.corridor import CorridorConfig, CorridorSimulator


def get_corridor_scenarios():
    return [
        (
            "corridor_balanced",
            "Corridor Balanced",
            lambda t, d: {
                "EW_E": 0.16, "EW_W": 0.16,
                "N0": 0.10, "S0": 0.10,
                "N1": 0.10, "S1": 0.10,
                "N2": 0.10, "S2": 0.10,
            },
            0.0,
        ),
        (
            "corridor_arterial_heavy",
            "Heavy Arterial (E-W)",
            lambda t, d: {
                "EW_E": 0.30, "EW_W": 0.28,
                "N0": 0.06, "S0": 0.06,
                "N1": 0.08, "S1": 0.08,
                "N2": 0.06, "S2": 0.06,
            },
            0.0,
        ),
        (
            "corridor_rush_wave",
            "Rush-Hour Shift",
            lambda t, d: (
                {
                    "EW_E": 0.32, "EW_W": 0.10,
                    "N0": 0.07, "S0": 0.07,
                    "N1": 0.10, "S1": 0.10,
                    "N2": 0.07, "S2": 0.07,
                }
                if t < d * 0.5
                else {
                    "EW_E": 0.10, "EW_W": 0.32,
                    "N0": 0.07, "S0": 0.07,
                    "N1": 0.10, "S1": 0.10,
                    "N2": 0.07, "S2": 0.07,
                }
            ),
            0.0,
        ),
        (
            "corridor_emergency",
            "Corridor + Emergency",
            lambda t, d: {
                "EW_E": 0.26, "EW_W": 0.24,
                "N0": 0.08, "S0": 0.08,
                "N1": 0.09, "S1": 0.09,
                "N2": 0.08, "S2": 0.08,
            },
            0.005,
        ),
    ]


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    sim = CorridorSimulator(CorridorConfig(duration_s=1800))
    modes = [
        "Fixed Timer (30s)",
        "Uncoordinated Adaptive",
        "Coordinated Corridor + EV",
    ]
    seeds = list(range(201, 211))

    rows: List[Dict[str, object]] = []
    for key, title, demand_fn, ev_rate in get_corridor_scenarios():
        for mode in modes:
            for seed in seeds:
                res = sim.run(
                    mode=mode,
                    scenario_name=title,
                    demand_fn=demand_fn,
                    ev_prob_per_s=ev_rate,
                    seed=seed,
                )
                row = res.to_dict()
                row["scenario_key"] = key
                rows.append(row)

    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "corridor_benchmark_results.csv", index=False)

    cols = [
        "avg_wait_s",
        "p95_wait_s",
        "avg_stops",
        "spillover_blocks",
        "avg_queue",
        "clearance_pct",
        "ev_avg_wait_s",
        "ev_max_wait_s",
    ]
    agg = (
        df.groupby(["scenario_key", "scenario", "controller"], sort=False)[cols]
        .mean()
        .round(2)
        .reset_index()
    )

    (out_dir / "corridor_benchmark_summary.json").write_text(
        json.dumps(agg.to_dict(orient="records"), indent=2), encoding="utf-8"
    )

    print("\n=== 3-INTERSECTION CORRIDOR BENCHMARK (Mean over 10 seeds, 30-min runs) ===")
    for key, title, _, ev_rate in get_corridor_scenarios():
        print(f"\nScenario: {title}")
        show_cols = ["controller", "avg_wait_s", "avg_stops", "spillover_blocks", "avg_queue", "clearance_pct"]
        if ev_rate > 0:
            show_cols.extend(["ev_avg_wait_s", "ev_max_wait_s"])
        print(agg[agg["scenario_key"] == key][show_cols].to_string(index=False))

    # --- Plot corridor comparison ---
    colors = ["#64748b", "#0ea5e9", "#10b981"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8))

    scenarios = get_corridor_scenarios()
    x = np.arange(len(scenarios))
    width = 0.25
    for i, mode in enumerate(modes):
        vals = [
            agg[(agg["scenario_key"] == key) & (agg["controller"] == mode)]["avg_wait_s"].values[0]
            for key, _, _, _ in scenarios
        ]
        bars = ax1.bar(x + (i - 1) * width, vals, width, label=mode, color=colors[i])
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.0, f"{h:.1f}", ha="center", va="bottom", fontsize=7.5)

    ax1.set_title("3-Intersection Avg Total Wait (Lower is Better)", fontsize=11, fontweight="bold")
    ax1.set_ylabel("Avg Wait Across Corridor (seconds)")
    ax1.set_xticks(x)
    ax1.set_xticklabels([t for _, t, _, _ in scenarios], rotation=15, ha="right", fontsize=8.5)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.legend(frameon=False, fontsize=8)

    # Panel 2: Emergency Wait & Avg Stops in Corridor + Emergency
    em_sub = agg[agg["scenario_key"] == "corridor_emergency"].set_index("controller").loc[modes]
    bars2 = ax2.bar(range(len(modes)), em_sub["ev_avg_wait_s"], color=colors)
    ax2.set_title("Ambulance Avg Wait Across 3 Intersections\n(Corridor + Emergency Scenario)", fontsize=11, fontweight="bold")
    ax2.set_ylabel("Avg EV Wait Time (seconds)")
    ax2.set_xticks(range(len(modes)))
    ax2.set_xticklabels(["Fixed\n(30s)", "Uncoordinated\nAdaptive", "Coordinated\nCorridor + EV"], fontsize=8.5)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for idx_b, val in enumerate(em_sub["ev_avg_wait_s"]):
        ax2.text(idx_b, val + 1.5, f"{val:.1f}s", ha="center", va="bottom", fontsize=9, fontweight="bold")

    plt.tight_layout()
    plt.savefig(out_dir / "corridor_comparison.png", dpi=150)
    plt.close(fig)
    print(f"\nSaved corridor CSV, JSON, and PNG chart to {out_dir}")


if __name__ == "__main__":
    main()
