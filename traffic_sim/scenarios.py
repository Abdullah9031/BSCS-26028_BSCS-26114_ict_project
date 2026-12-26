"""Benchmark traffic scenarios for evaluating signal controllers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from .models import Approach
from .simulator import DemandProfile


@dataclass
class Scenario:
    key: str
    title: str
    description: str
    demand_profile: DemandProfile
    ev_prob_per_s: Dict[Approach, float] = field(default_factory=dict)


def _constant_profile(n: float, s: float, e: float, w: float) -> DemandProfile:
    def profile(t: float, duration: float) -> Dict[Approach, float]:
        return {
            Approach.NORTH: n,
            Approach.SOUTH: s,
            Approach.EAST: e,
            Approach.WEST: w,
        }

    return profile


def _rush_hour_wave(t: float, duration: float) -> Dict[Approach, float]:
    """Shifts heavy demand from N-S (first half) to E-W (second half)."""
    frac = t / max(1.0, duration)
    if frac < 0.45:
        return {
            Approach.NORTH: 0.28,
            Approach.SOUTH: 0.26,
            Approach.EAST: 0.06,
            Approach.WEST: 0.06,
        }
    if frac < 0.55:
        return {
            Approach.NORTH: 0.14,
            Approach.SOUTH: 0.14,
            Approach.EAST: 0.14,
            Approach.WEST: 0.14,
        }
    return {
        Approach.NORTH: 0.06,
        Approach.SOUTH: 0.06,
        Approach.EAST: 0.28,
        Approach.WEST: 0.26,
    }


def _bursty_platoons(t: float, duration: float) -> Dict[Approach, float]:
    """Alternating vehicle platoon bursts simulating upstream coordinated traffic."""
    cycle = int(t // 90) % 2
    if cycle == 0:
        return {
            Approach.NORTH: 0.30,
            Approach.SOUTH: 0.24,
            Approach.EAST: 0.04,
            Approach.WEST: 0.04,
        }
    return {
        Approach.NORTH: 0.04,
        Approach.SOUTH: 0.04,
        Approach.EAST: 0.30,
        Approach.WEST: 0.24,
    }


def get_scenarios() -> List[Scenario]:
    return [
        Scenario(
            key="light_balanced",
            title="Light Balanced",
            description="Low symmetric traffic across all 4 approaches.",
            demand_profile=_constant_profile(0.06, 0.06, 0.06, 0.06),
        ),
        Scenario(
            key="moderate_balanced",
            title="Moderate Balanced",
            description="Steady moderate symmetric traffic across all approaches.",
            demand_profile=_constant_profile(0.14, 0.14, 0.14, 0.14),
        ),
        Scenario(
            key="heavy_asymmetric",
            title="Heavy Asymmetric",
            description="Congested main arterial (N-S) with light cross street (E-W).",
            demand_profile=_constant_profile(0.28, 0.26, 0.05, 0.05),
        ),
        Scenario(
            key="rush_hour_wave",
            title="Rush-Hour Shift",
            description="Heavy N-S morning surge transitioning to heavy E-W surge.",
            demand_profile=_rush_hour_wave,
        ),
        Scenario(
            key="bursty_platoons",
            title="Bursty Platoons",
            description="Alternating 90s high-density arrival bursts between N-S and E-W.",
            demand_profile=_bursty_platoons,
        ),
        Scenario(
            key="emergency_mixed",
            title="Emergency + Asymmetric",
            description="Heavy asymmetric traffic with random emergency vehicles on all lanes.",
            demand_profile=_constant_profile(0.24, 0.22, 0.07, 0.07),
            ev_prob_per_s={
                Approach.NORTH: 0.0015,
                Approach.SOUTH: 0.0015,
                Approach.EAST: 0.0020,
                Approach.WEST: 0.0020,
            },
        ),
    ]
