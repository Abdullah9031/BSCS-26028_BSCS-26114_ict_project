"""Discrete-time 4-way intersection simulator with clearance intervals and EVs."""

from __future__ import annotations

from collections import deque
from typing import Callable, Deque, Dict, List, Optional

import numpy as np

from .controllers import BaseController
from .models import (
    Approach,
    IntersectionSnapshot,
    LightState,
    Phase,
    SimulationConfig,
    SimulationResult,
    Vehicle,
)

# Rate function signature: (time_s, duration_s) -> dict of {Approach: arrival_rate_veh_per_s}
DemandProfile = Callable[[float, float], Dict[Approach, float]]


class TrafficSimulator:
    """Simulates a 4-approach (N, S, E, W), 2-phase (NS, EW) signalized intersection."""

    def __init__(self, config: Optional[SimulationConfig] = None) -> None:
        self.config = config or SimulationConfig()

    def run(
        self,
        controller: BaseController,
        scenario_name: str,
        demand_profile: DemandProfile,
        ev_prob_per_s: Optional[Dict[Approach, float]] = None,
        seed: int = 42,
        record_series: bool = False,
    ) -> SimulationResult:
        rng = np.random.default_rng(seed)
        if hasattr(controller, "reset"):
            controller.reset()  # type: ignore[attr-defined]

        cfg = self.config
        dt = cfg.dt_s
        n_steps = int(round(cfg.duration_s / dt))

        queues: Dict[Approach, Deque[Vehicle]] = {a: deque() for a in Approach}
        served_vehicles: List[Vehicle] = []
        discharge_credit: Dict[Approach, float] = {a: 0.0 for a in Approach}

        active_phase = Phase.NS
        light_state = LightState.GREEN
        time_in_state = 0.0
        time_in_green = 0.0

        next_vehicle_id = 1
        total_arrived = 0
        phase_switches = 0
        clearance_time_s = 0.0
        queue_sum = 0.0
        max_queue = 0
        ev_total = 0

        series_queues: List[int] = []
        series_phases: List[str] = []

        ev_rates = ev_prob_per_s or {}

        for step in range(n_steps):
            t = step * dt

            # 1. Spawn arriving vehicles (Poisson process per approach)
            rates = demand_profile(t, float(cfg.duration_s))
            for approach in Approach:
                lam = max(0.0, rates.get(approach, 0.0)) * dt
                arrivals = int(rng.poisson(lam)) if lam > 0 else 0
                for _ in range(arrivals):
                    queues[approach].append(
                        Vehicle(
                            vehicle_id=next_vehicle_id,
                            approach=approach,
                            arrival_time=t,
                            is_emergency=False,
                        )
                    )
                    next_vehicle_id += 1
                    total_arrived += 1

                # Optional emergency vehicle arrival
                p_ev = ev_rates.get(approach, 0.0) * dt
                if p_ev > 0 and rng.random() < p_ev:
                    ev = Vehicle(
                        vehicle_id=next_vehicle_id,
                        approach=approach,
                        arrival_time=t,
                        is_emergency=True,
                    )
                    # Emergency vehicles can bypass some stopped traffic via shoulder/siren
                    # to reach near the front of the queue if already queued long enough.
                    queues[approach].append(ev)
                    next_vehicle_id += 1
                    total_arrived += 1
                    ev_total += 1

            # 2. Build snapshot for the controller
            q_lengths: Dict[Approach, int] = {}
            max_waits: Dict[Approach, float] = {}
            ev_counts: Dict[Approach, int] = {}
            ev_waits: Dict[Approach, float] = {}

            for approach in Approach:
                q = queues[approach]
                q_lengths[approach] = len(q)
                max_waits[approach] = (t - q[0].arrival_time) if q else 0.0
                evs = [v for v in q if v.is_emergency]
                ev_counts[approach] = len(evs)
                ev_waits[approach] = max((t - v.arrival_time) for v in evs) if evs else 0.0

            snap = IntersectionSnapshot(
                time_s=t,
                active_phase=active_phase,
                light_state=light_state,
                time_in_state=time_in_state,
                time_in_green=time_in_green,
                queue_lengths=q_lengths,
                max_wait_times=max_waits,
                emergency_counts=ev_counts,
                emergency_waits=ev_waits,
            )

            # 3. Discharge vehicles if GREEN (accounting for startup lost time)
            if light_state == LightState.GREEN:
                # Smooth ramp-up during startup lost time (0.25x -> 1.0x saturation flow)
                if time_in_green < cfg.startup_lost_s:
                    discharge_factor = 0.25
                else:
                    discharge_factor = 1.0

                for approach in active_phase.approaches:
                    if queues[approach]:
                        discharge_credit[approach] += (
                            cfg.saturation_flow_veh_per_s * discharge_factor * dt
                        )
                        while discharge_credit[approach] >= 1.0 and queues[approach]:
                            veh = queues[approach].popleft()
                            veh.departure_time = t + dt
                            served_vehicles.append(veh)
                            discharge_credit[approach] -= 1.0
                    else:
                        discharge_credit[approach] = 0.0

                # Ask controller whether to switch out of GREEN
                if controller.should_switch(snap):
                    light_state = LightState.YELLOW
                    time_in_state = 0.0
                    phase_switches += 1
                else:
                    time_in_state += dt
                    time_in_green += dt

            elif light_state == LightState.YELLOW:
                clearance_time_s += dt
                # During yellow, allow minimal tail-end clearance only if queue exists
                time_in_state += dt
                if time_in_state >= cfg.yellow_s:
                    light_state = LightState.ALL_RED
                    time_in_state = 0.0

            elif light_state == LightState.ALL_RED:
                clearance_time_s += dt
                time_in_state += dt
                if time_in_state >= cfg.all_red_s:
                    active_phase = active_phase.opposite
                    light_state = LightState.GREEN
                    time_in_state = 0.0
                    time_in_green = 0.0
                    for a in Approach:
                        discharge_credit[a] = 0.0

            # 4. Record queue statistics
            total_q = sum(len(q) for q in queues.values())
            queue_sum += total_q
            if total_q > max_queue:
                max_queue = total_q

            if record_series:
                series_queues.append(total_q)
                if light_state == LightState.GREEN:
                    series_phases.append(active_phase.value)
                else:
                    series_phases.append(light_state.value)

        # 5. Aggregate wait-time metrics (include unserved vehicles' accrued wait
        #    so controllers cannot artificially lower wait by starving queues)
        end_time = float(cfg.duration_s)
        all_waits: List[float] = [v.wait_time for v in served_vehicles]
        ev_waits_all: List[float] = [v.wait_time for v in served_vehicles if v.is_emergency]
        ev_served = len(ev_waits_all)

        for approach in Approach:
            for v in queues[approach]:
                w = end_time - v.arrival_time
                all_waits.append(w)
                if v.is_emergency:
                    ev_waits_all.append(w)

        if all_waits:
            arr_w = np.array(all_waits, dtype=float)
            avg_wait_s = float(np.mean(arr_w))
            p95_wait_s = float(np.percentile(arr_w, 95))
            max_wait_s = float(np.max(arr_w))
        else:
            avg_wait_s = p95_wait_s = max_wait_s = 0.0

        if ev_waits_all:
            arr_ev = np.array(ev_waits_all, dtype=float)
            ev_avg_wait_s = float(np.mean(arr_ev))
            ev_max_wait_s = float(np.max(arr_ev))
        else:
            ev_avg_wait_s = ev_max_wait_s = 0.0

        total_served = len(served_vehicles)
        throughput_per_min = total_served / (cfg.duration_s / 60.0)
        avg_queue = queue_sum / max(1, n_steps)
        clearance_pct = (clearance_time_s / cfg.duration_s) * 100.0

        return SimulationResult(
            controller_name=controller.name,
            scenario_name=scenario_name,
            seed=seed,
            total_arrived=total_arrived,
            total_served=total_served,
            throughput_veh_per_min=throughput_per_min,
            avg_wait_s=avg_wait_s,
            p95_wait_s=p95_wait_s,
            max_wait_s=max_wait_s,
            avg_queue_length=avg_queue,
            max_queue_length=max_queue,
            phase_switches=phase_switches,
            clearance_time_s=clearance_time_s,
            clearance_pct=clearance_pct,
            ev_total=ev_total,
            ev_served=ev_served,
            ev_avg_wait_s=ev_avg_wait_s,
            ev_max_wait_s=ev_max_wait_s,
            time_series_queues=series_queues,
            time_series_phases=series_phases,
        )
