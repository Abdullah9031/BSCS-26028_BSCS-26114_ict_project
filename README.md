# Dynamic Traffic Signal Control System (with Emergency Vehicle Preemption)

A complete, tested Python simulation of a 4-way (`N`, `S`, `E`, `W`), 2-phase (`NS` / `EW`) signalized intersection comparing:

1. **Fixed Timer (30s)** — Traditional constant-green cycle.
2. **Naive Greedy Adaptive** — Always switches to whichever phase has strictly more waiting cars (included specifically to show **why** naive adaptive controllers often perform *worse* than fixed timers).
3. **Optimized Adaptive** — Pressure + wait-aging controller with min/max green bounds, gap-out detection, and hysteresis.
4. **Adaptive + EV Preemption** — Same optimized adaptive controller plus safe emergency vehicle preemption (yellow + all-red clearance maintained before switching).

## Why Naive Adaptive Signals Are Often Slower Than Fixed Timers

In our benchmark, `Naive Greedy Adaptive` performs **dramatically worse** than a traditional 30s fixed timer (for example, **406.19s** vs **23.57s** average wait on Moderate Balanced traffic). The root causes are:

- **Clearance Lost Time Thrashing:** Every switch consumes 3s yellow + 2s all-red (`5s` lost). Switching constantly burns **37.0%** of total simulation time clearing the intersection vs **13.9%** for Fixed Timer.
- **Startup Lost Time:** Rapid cycling repeatedly pays the acceleration penalty of stopped vehicles at the start of every green.
- **No Hysteresis / Min-Green:** Flip-flopping whenever the opposing queue is 1 car longer wastes green capacity.
- **No Starvation Control:** Raw car count ignores waiting time, allowing side-street queues to stall.

### How `OptimizedAdaptiveController` Fixes It

- **Minimum green (`12s`) & switch guard (`24s`):** Stops thrashing during busy balanced traffic while allowing fast gap-out when lanes clear.
- **Gap-out detection (`2s` empty):** Cuts empty green phases early so waiting cars don't sit at red.
- **Maximum green cap (`50s`):** Guarantees cross-street traffic never starves.
- **Weighted pressure + wait-aging score with hysteresis (`1.85× + 6.0`):** Only cuts an active green short when the opposing phase is decisively more urgent.
- **Safe Emergency Vehicle Preemption:** Holds green while an EV is on the active phase; safely transitions through yellow + all-red to serve waiting EVs on the red phase.

## Project Structure

```text
dynamic_traffic_signal/
├── traffic_sim/
│   ├── __init__.py
│   ├── models.py          # Vehicle, Phase, Approach, Snapshot, Config, Result
│   ├── controllers.py     # Fixed, Naive Greedy, Optimized Adaptive (+ EV)
│   ├── simulator.py       # Discrete-time 4-way intersection engine
│   └── scenarios.py       # 6 traffic demand & emergency scenarios
├── tests/
│   └── test_simulation.py # 10 automated unit & performance tests
├── results/
│   ├── benchmark_results.csv
│   ├── benchmark_summary.json
│   ├── avg_wait_comparison.png
│   ├── ev_wait_and_switches.png
│   └── queue_timeline_rush_hour.png
├── run_benchmark.py       # Runs 240 simulations (6 scenarios × 4 controllers × 10 seeds)
├── interactive_demo.py    # Single-run CLI inspector
├── requirements.txt
└── README.md
```

## Quick Start

```bash
pip install -r requirements.txt

# Run automated unit & performance tests (10/10 passing)
python3 -m unittest discover -s tests -v

# Run full benchmark (generates CSV, JSON, and 3 PNG charts)
python3 run_benchmark.py

# Inspect a single run
python3 interactive_demo.py --controller adaptive_ev --scenario emergency_mixed --seed 101
```

## Verified Benchmark Results (Mean over 10 seeds, 30-minute runs)

| Scenario | Fixed Timer (30s) | Naive Greedy | Optimized Adaptive | Adaptive + EV | Improvement vs Fixed |
|---|---:|---:|---:|---:|---:|
| Light Balanced | 18.04s | 28.60s | 12.31s | 12.31s | **-31.8%** |
| Moderate Balanced | 23.57s | 406.19s | 20.15s | 20.15s | **-14.5%** |
| Heavy Asymmetric | 227.46s | 235.40s | 23.17s | 23.17s | **-89.8%** |
| Rush-Hour Shift | 143.96s | 283.74s | 24.73s | 24.73s | **-82.8%** |
| Bursty Platoons | 39.02s | 221.88s | 22.72s | 22.72s | **-41.8%** |
| Emergency + Asymmetric (all vehicles) | 133.85s | 320.52s | 20.90s | 24.59s | **-81.6%** |
| Emergency + Asymmetric (EV avg wait) | 65.94s | 532.44s | 24.08s | **15.27s** | **-76.8%** |
| Emergency + Asymmetric (EV max wait) | 277.80s | 1204.30s | 50.10s | **30.70s** | **-88.9%** |
