"""Automated test suite for the dynamic traffic signal control system."""

import unittest

import numpy as np

from traffic_sim import (
    Approach,
    FixedTimerController,
    NaiveGreedyController,
    OptimizedAdaptiveController,
    Phase,
    SimulationConfig,
    TrafficSimulator,
    get_scenarios,
)
from traffic_sim.models import IntersectionSnapshot, LightState


def _make_snapshot(
    active_phase=Phase.NS,
    light_state=LightState.GREEN,
    time_in_green=15.0,
    q_ns=(5, 5),
    q_ew=(0, 0),
    w_ns=(10.0, 10.0),
    w_ew=(0.0, 0.0),
    ev_ns=(0, 0),
    ev_ew=(0, 0),
):
    return IntersectionSnapshot(
        time_s=100.0,
        active_phase=active_phase,
        light_state=light_state,
        time_in_state=time_in_green,
        time_in_green=time_in_green,
        queue_lengths={
            Approach.NORTH: q_ns[0],
            Approach.SOUTH: q_ns[1],
            Approach.EAST: q_ew[0],
            Approach.WEST: q_ew[1],
        },
        max_wait_times={
            Approach.NORTH: w_ns[0],
            Approach.SOUTH: w_ns[1],
            Approach.EAST: w_ew[0],
            Approach.WEST: w_ew[1],
        },
        emergency_counts={
            Approach.NORTH: ev_ns[0],
            Approach.SOUTH: ev_ns[1],
            Approach.EAST: ev_ew[0],
            Approach.WEST: ev_ew[1],
        },
        emergency_waits={a: 0.0 for a in Approach},
    )


class TestControllerInvariants(unittest.TestCase):
    def test_fixed_timer_respects_green_duration(self):
        ctrl = FixedTimerController(green_s=30.0)
        self.assertFalse(ctrl.should_switch(_make_snapshot(time_in_green=29.0)))
        self.assertTrue(ctrl.should_switch(_make_snapshot(time_in_green=30.0)))

    def test_adaptive_respects_min_green_for_normal_traffic(self):
        ctrl = OptimizedAdaptiveController(min_green_s=10.0, max_green_s=42.0)
        snap = _make_snapshot(time_in_green=5.0, q_ns=(0, 0), q_ew=(20, 20), w_ew=(40.0, 40.0))
        self.assertFalse(ctrl.should_switch(snap))

    def test_adaptive_respects_max_green_anti_starvation(self):
        ctrl = OptimizedAdaptiveController(min_green_s=10.0, max_green_s=42.0)
        snap = _make_snapshot(time_in_green=42.0, q_ns=(30, 30), q_ew=(1, 0), w_ew=(25.0, 0.0))
        self.assertTrue(ctrl.should_switch(snap))

    def test_adaptive_holds_green_when_opposite_empty(self):
        ctrl = OptimizedAdaptiveController(min_green_s=10.0, max_green_s=42.0)
        snap = _make_snapshot(time_in_green=50.0, q_ns=(3, 2), q_ew=(0, 0))
        self.assertFalse(ctrl.should_switch(snap))

    def test_ev_preemption_switches_for_opposing_ev_even_before_min_green(self):
        ctrl = OptimizedAdaptiveController(min_green_s=10.0, enable_ev_preemption=True)
        snap = _make_snapshot(time_in_green=3.0, q_ns=(10, 10), q_ew=(1, 0), ev_ew=(1, 0))
        self.assertTrue(ctrl.should_switch(snap))

    def test_ev_preemption_holds_green_for_active_ev(self):
        ctrl = OptimizedAdaptiveController(min_green_s=10.0, max_green_s=42.0, enable_ev_preemption=True)
        snap = _make_snapshot(time_in_green=60.0, q_ns=(1, 0), q_ew=(20, 20), ev_ns=(1, 0))
        self.assertFalse(ctrl.should_switch(snap))

    def test_never_switches_during_yellow_or_all_red(self):
        ctrl = OptimizedAdaptiveController(enable_ev_preemption=True)
        for state in (LightState.YELLOW, LightState.ALL_RED):
            snap = _make_snapshot(light_state=state, time_in_green=0.0, ev_ew=(1, 0))
            self.assertFalse(ctrl.should_switch(snap))


class TestPerformanceBenchmarks(unittest.TestCase):
    def setUp(self):
        self.sim = TrafficSimulator(SimulationConfig(duration_s=1200))
        self.scenarios = {s.key: s for s in get_scenarios()}

    def test_adaptive_beats_fixed_on_heavy_asymmetric(self):
        sc = self.scenarios["heavy_asymmetric"]
        fixed_waits = []
        adapt_waits = []
        for seed in (1, 2, 3):
            fixed_waits.append(
                self.sim.run(FixedTimerController(30.0), sc.key, sc.demand_profile, seed=seed).avg_wait_s
            )
            adapt_waits.append(
                self.sim.run(OptimizedAdaptiveController(enable_ev_preemption=True), sc.key, sc.demand_profile, seed=seed).avg_wait_s
            )
        self.assertLess(np.mean(adapt_waits), np.mean(fixed_waits))

    def test_adaptive_beats_naive_greedy_on_moderate_traffic(self):
        sc = self.scenarios["moderate_balanced"]
        naive_waits = []
        adapt_waits = []
        for seed in (1, 2, 3):
            naive_res = self.sim.run(NaiveGreedyController(), sc.key, sc.demand_profile, seed=seed)
            adapt_res = self.sim.run(OptimizedAdaptiveController(), sc.key, sc.demand_profile, seed=seed)
            naive_waits.append(naive_res.avg_wait_s)
            adapt_waits.append(adapt_res.avg_wait_s)
        self.assertLess(np.mean(adapt_waits), np.mean(naive_waits))

    def test_ev_preemption_reduces_emergency_wait(self):
        sc = self.scenarios["emergency_mixed"]
        fixed_ev = []
        adapt_ev = []
        for seed in (10, 11, 12, 13, 14):
            fixed_ev.append(
                self.sim.run(
                    FixedTimerController(30.0),
                    sc.key,
                    sc.demand_profile,
                    ev_prob_per_s=sc.ev_prob_per_s,
                    seed=seed,
                ).ev_avg_wait_s
            )
            adapt_ev.append(
                self.sim.run(
                    OptimizedAdaptiveController(enable_ev_preemption=True),
                    sc.key,
                    sc.demand_profile,
                    ev_prob_per_s=sc.ev_prob_per_s,
                    seed=seed,
                ).ev_avg_wait_s
            )
        self.assertLess(np.mean(adapt_ev), np.mean(fixed_ev))


if __name__ == "__main__":
    unittest.main()
