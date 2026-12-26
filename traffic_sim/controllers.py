"""Traffic signal controller implementations.

Compares:
1. FixedTimerController: Traditional fixed-cycle signal.
2. NaiveGreedyController: Common flawed adaptive pattern (switches on raw car count
   with no min-green/hysteresis/aging), included to illustrate why naive adaptive
   signals often underperform fixed timers.
3. OptimizedAdaptiveController: Production-style actuated/adaptive controller with:
   - Minimum & maximum green bounds (anti-thrashing + anti-starvation)
   - Gap-out detection when active queue clears
   - Weighted pressure + waiting-time aging score
   - Switch hysteresis margin
   - Optional safe emergency vehicle (EV) preemption with clearance intervals
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from .models import IntersectionSnapshot, LightState, Phase


class BaseController(ABC):
    """Abstract interface for signal phase selection."""

    name: str = "base"

    @abstractmethod
    def should_switch(self, snap: IntersectionSnapshot) -> bool:
        """Return True when the controller wants to end the current GREEN phase."""


class FixedTimerController(BaseController):
    """Traditional fixed-time signal with constant green duration per phase."""

    def __init__(self, green_s: float = 30.0, name: str = "Fixed Timer (30s)") -> None:
        self.green_s = green_s
        self.name = name

    def should_switch(self, snap: IntersectionSnapshot) -> bool:
        if snap.light_state != LightState.GREEN:
            return False
        return snap.time_in_green >= self.green_s


class NaiveGreedyController(BaseController):
    """Illustrates the typical pitfall that makes adaptive signals slower than fixed timers.

    It switches immediately whenever the opposing phase has strictly more waiting cars,
    ignoring startup lost time, yellow/all-red clearance overhead, min-green, and wait aging.
    """

    def __init__(self, check_interval_s: float = 2.0, name: str = "Naive Greedy Adaptive") -> None:
        self.check_interval_s = check_interval_s
        self.name = name

    def should_switch(self, snap: IntersectionSnapshot) -> bool:
        if snap.light_state != LightState.GREEN:
            return False
        if snap.time_in_green < self.check_interval_s:
            return False
        active_q = snap.phase_queue(snap.active_phase)
        opp_q = snap.phase_queue(snap.active_phase.opposite)
        return opp_q > active_q


class OptimizedAdaptiveController(BaseController):
    """Optimized pressure-based adaptive controller with optional EV preemption."""

    def __init__(
        self,
        min_green_s: float = 12.0,
        max_green_s: float = 50.0,
        gap_out_s: float = 2.0,
        queue_weight: float = 1.0,
        wait_age_weight: float = 0.25,
        switch_margin: float = 1.85,
        switch_additive_bias: float = 6.0,
        min_switch_green_s: float = 24.0,
        enable_ev_preemption: bool = True,
        name: Optional[str] = None,
    ) -> None:
        self.min_green_s = min_green_s
        self.max_green_s = max_green_s
        self.gap_out_s = gap_out_s
        self.queue_weight = queue_weight
        self.wait_age_weight = wait_age_weight
        self.switch_margin = switch_margin
        self.switch_additive_bias = switch_additive_bias
        self.min_switch_green_s = min_switch_green_s
        self.enable_ev_preemption = enable_ev_preemption
        if name is not None:
            self.name = name
        else:
            self.name = (
                "Adaptive + EV Preemption"
                if enable_ev_preemption
                else "Optimized Adaptive"
            )
        self._empty_active_time: float = 0.0
        self._last_phase: Optional[Phase] = None

    def reset(self) -> None:
        self._empty_active_time = 0.0
        self._last_phase = None

    def _phase_score(self, snap: IntersectionSnapshot, phase: Phase) -> float:
        """Compute urgency score combining queue pressure and waiting-time aging."""
        q_total = snap.phase_queue(phase)
        q_max = snap.phase_max_queue(phase)
        max_wait = snap.phase_max_wait(phase)
        # Emphasize the heaviest lane slightly and penalize long waits linearly
        return (
            self.queue_weight * (q_total + 0.35 * q_max)
            + self.wait_age_weight * max_wait
        )

    def should_switch(self, snap: IntersectionSnapshot) -> bool:
        if snap.light_state != LightState.GREEN:
            self._empty_active_time = 0.0
            self._last_phase = snap.active_phase
            return False

        if self._last_phase != snap.active_phase:
            self._empty_active_time = 0.0
            self._last_phase = snap.active_phase

        active = snap.active_phase
        opposite = active.opposite

        active_q = snap.phase_queue(active)
        opp_q = snap.phase_queue(opposite)

        # Track how long the active green phase has been completely empty
        if active_q == 0:
            self._empty_active_time += 1.0
        else:
            self._empty_active_time = 0.0

        # 1. Emergency Vehicle Preemption (safety-first: simulator handles yellow + all-red)
        if self.enable_ev_preemption:
            active_ev = snap.phase_emergency_count(active)
            opp_ev = snap.phase_emergency_count(opposite)
            if active_ev > 0:
                # Hold green so the emergency vehicle on this phase clears immediately
                return False
            if opp_ev > 0:
                # Preempt safely as soon as possible for waiting emergency vehicle
                return True

        # 2. Enforce minimum green (prevents startup/clearance overhead thrashing)
        if snap.time_in_green < self.min_green_s:
            return False

        # 3. Gap-out: don't waste green time on an empty phase if cars are waiting
        if opp_q > 0 and self._empty_active_time >= self.gap_out_s:
            return True

        # 4. If opposing phase has no waiting cars, stay green (zero unnecessary switches)
        if opp_q == 0:
            return False

        # 5. Anti-starvation cap: force switch when max green is reached
        if snap.time_in_green >= self.max_green_s:
            return True

        # 6. Hysteresis-guarded pressure + wait-aging switch (only after min_switch_green_s
        #    so balanced traffic doesn't waste time in yellow/all-red clearance)
        if snap.time_in_green < self.min_switch_green_s:
            return False

        active_score = self._phase_score(snap, active)
        opp_score = self._phase_score(snap, opposite)

        # If the opposing side is clearly more urgent (by both ratio and absolute margin), switch
        if opp_score > active_score * self.switch_margin + self.switch_additive_bias:
            return True

        return False
