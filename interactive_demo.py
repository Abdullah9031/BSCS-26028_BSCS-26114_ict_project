"""Simple CLI runner for inspecting a single simulation run."""

import argparse

from traffic_sim import (
    FixedTimerController,
    NaiveGreedyController,
    OptimizedAdaptiveController,
    SimulationConfig,
    TrafficSimulator,
    get_scenarios,
)


def main() -> None:
    scenarios = {s.key: s for s in get_scenarios()}
    parser = argparse.ArgumentParser(description="Run a single traffic signal simulation.")
    parser.add_argument(
        "--controller",
        choices=["fixed", "naive", "adaptive", "adaptive_ev"],
        default="adaptive_ev",
    )
    parser.add_argument(
        "--scenario",
        choices=list(scenarios.keys()),
        default="emergency_mixed",
    )
    parser.add_argument("--duration", type=int, default=1800)
    parser.add_argument("--seed", type=int, default=101)
    args = parser.parse_args()

    if args.controller == "fixed":
        ctrl = FixedTimerController(green_s=30.0)
    elif args.controller == "naive":
        ctrl = NaiveGreedyController()
    elif args.controller == "adaptive":
        ctrl = OptimizedAdaptiveController(enable_ev_preemption=False)
    else:
        ctrl = OptimizedAdaptiveController(enable_ev_preemption=True)

    sc = scenarios[args.scenario]
    sim = TrafficSimulator(SimulationConfig(duration_s=args.duration))
    res = sim.run(
        controller=ctrl,
        scenario_name=sc.title,
        demand_profile=sc.demand_profile,
        ev_prob_per_s=sc.ev_prob_per_s,
        seed=args.seed,
    )

    print(f"\nController : {res.controller_name}")
    print(f"Scenario   : {res.scenario_name} ({args.duration}s, seed={args.seed})")
    print(f"Served     : {res.total_served}/{res.total_arrived} ({res.throughput_veh_per_min:.1f} veh/min)")
    print(f"Avg Wait   : {res.avg_wait_s:.2f}s | P95: {res.p95_wait_s:.2f}s | Max: {res.max_wait_s:.2f}s")
    print(f"Avg Queue  : {res.avg_queue_length:.2f} | Max Queue: {res.max_queue_length}")
    print(f"Switches   : {res.phase_switches} (Clearance lost time: {res.clearance_pct:.1f}%)")
    if res.ev_total > 0:
        print(
            f"Emergency  : {res.ev_served}/{res.ev_total} served | "
            f"Avg EV Wait: {res.ev_avg_wait_s:.2f}s | Max EV Wait: {res.ev_max_wait_s:.2f}s"
        )


if __name__ == "__main__":
    main()
