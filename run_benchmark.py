"""Run full benchmark comparing Fixed, Naive Greedy, and Optimized Adaptive controllers.

Outputs:
- results/benchmark_results.csv (all individual seed runs)
- results/benchmark_summary.json (aggregated mean/std metrics per scenario & controller)
- results/avg_wait_comparison.png (bar chart across all 6 scenarios)
- results/ev_wait_and_switches.png (EV response wait & clearance overhead comparison)
- results/queue_timeline_rush_hour.png (total queue length over time during rush-hour wave)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from traffic_sim import (
    FixedTimerController,
    NaiveGreedyController,
    OptimizedAdaptiveController,
    SimulationConfig,
    TrafficSimulator,
    get_scenarios,
)


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    config = SimulationConfig(duration_s=1800)  # 30 minutes per run
    sim = TrafficSimulator(config)
    scenarios = get_scenarios()
    seeds = list(range(101, 111))  # 10 random seeds per (scenario, controller)

    controller_factories = [
        lambda: FixedTimerController(green_s=30.0, name="Fixed Timer (30s)"),
        lambda: NaiveGreedyController(check_interval_s=2.0, name="Naive Greedy Adaptive"),
        lambda: OptimizedAdaptiveController(
            enable_ev_preemption=False, name="Optimized Adaptive"
        ),
        lambda: OptimizedAdaptiveController(
            enable_ev_preemption=True, name="Adaptive + EV Preemption"
        ),
    ]

    rows: List[dict] = []
    rush_series = {}

    for sc in scenarios:
        for make_ctrl in controller_factories:
            for idx, seed in enumerate(seeds):
                ctrl = make_ctrl()
                record = sc.key == "rush_hour_wave" and idx == 0
                res = sim.run(
                    controller=ctrl,
                    scenario_name=sc.title,
                    demand_profile=sc.demand_profile,
                    ev_prob_per_s=sc.ev_prob_per_s,
                    seed=seed,
                    record_series=record,
                )
                row = res.to_summary_dict()
                row["scenario_key"] = sc.key
                rows.append(row)
                if record:
                    rush_series[ctrl.name] = res.time_series_queues

    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "benchmark_results.csv", index=False)

    # Aggregate summary table
    summary_cols = [
        "avg_wait_s",
        "p95_wait_s",
        "max_wait_s",
        "avg_queue_length",
        "throughput_veh_per_min",
        "phase_switches",
        "clearance_pct",
        "ev_avg_wait_s",
        "ev_max_wait_s",
    ]
    agg = (
        df.groupby(["scenario_key", "scenario", "controller"], sort=False)[summary_cols]
        .mean()
        .round(2)
        .reset_index()
    )

    summary_payload = {
        "config": {
            "duration_s": config.duration_s,
            "yellow_s": config.yellow_s,
            "all_red_s": config.all_red_s,
            "saturation_flow_veh_per_s": config.saturation_flow_veh_per_s,
            "startup_lost_s": config.startup_lost_s,
            "seeds_per_pair": len(seeds),
            "total_simulations": len(df),
        },
        "results": agg.to_dict(orient="records"),
    }
    (out_dir / "benchmark_summary.json").write_text(
        json.dumps(summary_payload, indent=2), encoding="utf-8"
    )

    # Print formatted console summary
    print("\n=== BENCHMARK SUMMARY (Mean over 10 seeds, 30-min runs) ===")
    for sc in scenarios:
        sub = agg[agg["scenario_key"] == sc.key]
        print(f"\nScenario: {sc.title}")
        cols = [
            "controller",
            "avg_wait_s",
            "p95_wait_s",
            "max_wait_s",
            "avg_queue_length",
            "phase_switches",
            "clearance_pct",
        ]
        if sc.key == "emergency_mixed":
            cols.extend(["ev_avg_wait_s", "ev_max_wait_s"])
        print(sub[cols].to_string(index=False))

    # --- Plot 1: Average Wait Time Across Scenarios ---
    ctrl_order = [
        "Fixed Timer (30s)",
        "Naive Greedy Adaptive",
        "Optimized Adaptive",
        "Adaptive + EV Preemption",
    ]
    colors = ["#64748b", "#ef4444", "#0ea5e9", "#10b981"]

    fig, ax = plt.subplots(figsize=(11, 5.5))
    x = np.arange(len(scenarios))
    width = 0.2
    for i, cname in enumerate(ctrl_order):
        vals = [
            agg[(agg["scenario_key"] == sc.key) & (agg["controller"] == cname)][
                "avg_wait_s"
            ].values[0]
            for sc in scenarios
        ]
        bars = ax.bar(x + (i - 1.5) * width, vals, width, label=cname, color=colors[i])
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                f"{h:.1f}",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7,
                rotation=0,
            )

    ax.set_title("Average Vehicle Wait Time by Traffic Scenario (Lower is Better)", fontsize=13, fontweight="bold")
    ax.set_ylabel("Average Wait Time (seconds)")
    ax.set_xticks(x)
    ax.set_xticklabels([s.title for s in scenarios], rotation=15, ha="right")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=False, ncol=2)
    plt.tight_layout()
    plt.savefig(out_dir / "avg_wait_comparison.png", dpi=150)
    plt.close(fig)

    # --- Plot 2: Emergency Vehicle Wait & Clearance Overhead ---
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.8))
    em_sub = agg[agg["scenario_key"] == "emergency_mixed"].set_index("controller").loc[ctrl_order]
    ax1.bar(range(len(ctrl_order)), em_sub["ev_avg_wait_s"], color=colors)
    ax1.set_title("Emergency Vehicle Avg Wait\n(Emergency + Asymmetric)", fontsize=11, fontweight="bold")
    ax1.set_ylabel("Avg EV Wait (seconds)")
    ax1.set_xticks(range(len(ctrl_order)))
    ax1.set_xticklabels(["Fixed", "Naive\nGreedy", "Optimized\nAdaptive", "Adaptive\n+ EV"], fontsize=9)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    for idx_b, val in enumerate(em_sub["ev_avg_wait_s"]):
        ax1.text(idx_b, val + 0.6, f"{val:.1f}s", ha="center", va="bottom", fontsize=9, fontweight="bold")

    mean_clear = agg.groupby("controller")["clearance_pct"].mean().loc[ctrl_order]
    ax2.bar(range(len(ctrl_order)), mean_clear, color=colors)
    ax2.set_title("Yellow + All-Red Clearance Overhead\n(Avg % Across All Scenarios)", fontsize=11, fontweight="bold")
    ax2.set_ylabel("Lost Time to Switching (%)")
    ax2.set_xticks(range(len(ctrl_order)))
    ax2.set_xticklabels(["Fixed", "Naive\nGreedy", "Optimized\nAdaptive", "Adaptive\n+ EV"], fontsize=9)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for idx_b, val in enumerate(mean_clear):
        ax2.text(idx_b, val + 0.5, f"{val:.1f}%", ha="center", va="bottom", fontsize=9, fontweight="bold")

    plt.tight_layout()
    plt.savefig(out_dir / "ev_wait_and_switches.png", dpi=150)
    plt.close(fig)

    # --- Plot 3: Queue Timeline During Rush-Hour Shift ---
    fig, ax = plt.subplots(figsize=(11, 4.8))
    t_min = np.arange(config.duration_s) / 60.0
    for i, cname in enumerate(ctrl_order):
        if cname in rush_series:
            # 15-second moving average for smooth readability
            s = pd.Series(rush_series[cname]).rolling(15, min_periods=1).mean()
            ax.plot(t_min, s, label=cname, color=colors[i], linewidth=1.8, alpha=0.9)

    ax.axvline(15.0, color="#334155", linestyle=":", linewidth=1.2, label="Peak Direction Shift (N-S → E-W)")
    ax.set_title("Total Intersection Queue Over Time — Rush-Hour Shift Scenario", fontsize=12, fontweight="bold")
    ax.set_xlabel("Simulation Time (minutes)")
    ax.set_ylabel("Total Queued Vehicles (15s avg)")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(frameon=False, loc="upper left")
    plt.tight_layout()
    plt.savefig(out_dir / "queue_timeline_rush_hour.png", dpi=150)
    plt.close(fig)

    print(f"\nSaved CSV, JSON, and 3 PNG charts to: {out_dir}")


if __name__ == "__main__":
    main()
