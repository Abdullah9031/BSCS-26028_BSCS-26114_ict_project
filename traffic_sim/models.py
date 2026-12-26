"""Core data models for the 4-way dynamic traffic signal simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class Approach(Enum):
    NORTH = "N"
    SOUTH = "S"
    EAST = "E"
    WEST = "W"


class Phase(Enum):
    NS = "NS"  # North & South green simultaneously
    EW = "EW"  # East & West green simultaneously

    @property
    def approaches(self) -> tuple[Approach, ...]:
        if self == Phase.NS:
            return (Approach.NORTH, Approach.SOUTH)
        return (Approach.EAST, Approach.WEST)

    @property
    def opposite(self) -> "Phase":
        return Phase.EW if self == Phase.NS else Phase.NS


class LightState(Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    ALL_RED = "ALL_RED"


@dataclass
class Vehicle:
    vehicle_id: int
    approach: Approach
    arrival_time: float
    is_emergency: bool = False
    departure_time: Optional[float] = None

    @property
    def wait_time(self) -> float:
        if self.departure_time is None:
            return 0.0
        return self.departure_time - self.arrival_time


@dataclass
class IntersectionSnapshot:
    """Read-only view passed to signal controllers at each tick."""

    time_s: float
    active_phase: Phase
    light_state: LightState
    time_in_state: float
    time_in_green: float
    queue_lengths: Dict[Approach, int]
    max_wait_times: Dict[Approach, float]
    emergency_counts: Dict[Approach, int]
    emergency_waits: Dict[Approach, float]

    def phase_queue(self, phase: Phase) -> int:
        return sum(self.queue_lengths[a] for a in phase.approaches)

    def phase_max_queue(self, phase: Phase) -> int:
        return max(self.queue_lengths[a] for a in phase.approaches)

    def phase_max_wait(self, phase: Phase) -> float:
        return max(self.max_wait_times[a] for a in phase.approaches)

    def phase_emergency_count(self, phase: Phase) -> int:
        return sum(self.emergency_counts[a] for a in phase.approaches)

    def phase_emergency_wait(self, phase: Phase) -> float:
        return max(self.emergency_waits[a] for a in phase.approaches)


@dataclass
class SimulationConfig:
    """Physical and timing parameters for the intersection."""

    duration_s: int = 1800  # 30 minutes per run
    yellow_s: float = 3.0
    all_red_s: float = 2.0
    saturation_flow_veh_per_s: float = 0.50  # 1,800 veh/hr per approach lane
    startup_lost_s: float = 2.0  # Reduced discharge at start of green
    dt_s: float = 1.0


@dataclass
class SimulationResult:
    controller_name: str
    scenario_name: str
    seed: int
    total_arrived: int
    total_served: int
    throughput_veh_per_min: float
    avg_wait_s: float
    p95_wait_s: float
    max_wait_s: float
    avg_queue_length: float
    max_queue_length: int
    phase_switches: int
    clearance_time_s: float
    clearance_pct: float
    ev_total: int
    ev_served: int
    ev_avg_wait_s: float
    ev_max_wait_s: float
    time_series_queues: List[int] = field(default_factory=list, repr=False)
    time_series_phases: List[str] = field(default_factory=list, repr=False)

    def to_summary_dict(self) -> Dict[str, object]:
        return {
            "controller": self.controller_name,
            "scenario": self.scenario_name,
            "seed": self.seed,
            "total_arrived": self.total_arrived,
            "total_served": self.total_served,
            "throughput_veh_per_min": round(self.throughput_veh_per_min, 2),
            "avg_wait_s": round(self.avg_wait_s, 2),
            "p95_wait_s": round(self.p95_wait_s, 2),
            "max_wait_s": round(self.max_wait_s, 2),
            "avg_queue_length": round(self.avg_queue_length, 2),
            "max_queue_length": self.max_queue_length,
            "phase_switches": self.phase_switches,
            "clearance_time_s": round(self.clearance_time_s, 1),
            "clearance_pct": round(self.clearance_pct, 2),
            "ev_total": self.ev_total,
            "ev_served": self.ev_served,
            "ev_avg_wait_s": round(self.ev_avg_wait_s, 2),
            "ev_max_wait_s": round(self.ev_max_wait_s, 2),
        }
