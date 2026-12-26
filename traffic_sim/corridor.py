"""3-Intersection Arterial Corridor Simulator (I1 <-> I2 <-> I3).

Models:
- 3 connected signalized intersections along an East-West main arterial.
- 3 independent North-South cross streets (one at each intersection).
- Finite-capacity connecting road links with travel time delay and REAL spillover
  blocking (if a downstream block is full, upstream cars cannot enter).
- Compares:
  1. Fixed Timer (30s) — uncoordinated fixed cycles at all 3 intersections
  2. Uncoordinated Adaptive — independent OptimizedAdaptiveController at each node
  3. Coordinated Corridor Adaptive + EV — adds backpressure spillover guard,
     green-wave platoon handoff alerts, and cascading EV corridor preemption.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Tuple

import numpy as np

from .models import LightState, Phase


@dataclass
class CorridorVehicle:
    vehicle_id: int
    origin: str
    direction: str  # "EW_E" (I1->I2->I3), "EW_W" (I3->I2->I1), or "NS_0"/"NS_1"/"NS_2"
    arrival_time: float
    is_emergency: bool = False
    departure_time: Optional[float] = None
    total_wait_s: float = 0.0
    stops: int = 0
    is_stopped: bool = False


@dataclass
class InTransitVehicle:
    vehicle: CorridorVehicle
    target_node: int
    lane_key: str  # "E" (heading east) or "W" (heading west)
    ready_time: float


@dataclass
class CorridorConfig:
    duration_s: int = 1800
    num_nodes: int = 3
    link_travel_s: float = 18.0      # Travel time between adjacent intersections
    link_capacity: int = 16          # Max cars per direction on a connecting block (spillover!)
    yellow_s: float = 3.0
    all_red_s: float = 2.0
    sat_flow_veh_per_s: float = 0.50 # 1800 veh/hr/lane
    startup_lost_s: float = 2.0
    dt_s: float = 1.0


@dataclass
class CorridorResult:
    mode: str
    scenario: str
    seed: int
    total_arrived: int
    total_exited: int
    throughput_per_min: float
    avg_travel_wait_s: float
    p95_wait_s: float
    avg_stops_per_veh: float
    spillover_blocks: int
    clearance_pct: float
    ev_total: int
    ev_exited: int
    ev_avg_wait_s: float
    ev_max_wait_s: float
    avg_corridor_queue: float

    def to_dict(self) -> Dict[str, object]:
        return {
            "controller": self.mode,
            "scenario": self.scenario,
            "seed": self.seed,
            "total_arrived": self.total_arrived,
            "total_exited": self.total_exited,
            "throughput_per_min": round(self.throughput_per_min, 2),
            "avg_wait_s": round(self.avg_travel_wait_s, 2),
            "p95_wait_s": round(self.p95_wait_s, 2),
            "avg_stops": round(self.avg_stops_per_veh, 2),
            "spillover_blocks": self.spillover_blocks,
            "clearance_pct": round(self.clearance_pct, 2),
            "ev_total": self.ev_total,
            "ev_exited": self.ev_exited,
            "ev_avg_wait_s": round(self.ev_avg_wait_s, 2),
            "ev_max_wait_s": round(self.ev_max_wait_s, 2),
            "avg_queue": round(self.avg_corridor_queue, 2),
        }


@dataclass
class NodeState:
    node_id: int
    phase: Phase = Phase.EW
    light_state: LightState = LightState.GREEN
    time_in_state: float = 0.0
    time_in_green: float = 0.0
    empty_active_s: float = 0.0
    queues: Dict[str, Deque[CorridorVehicle]] = field(
        default_factory=lambda: {
            "E": deque(),  # Eastbound (enters from West)
            "W": deque(),  # Westbound (enters from East)
            "N": deque(),  # Northbound cross street
            "S": deque(),  # Southbound cross street
        }
    )
    discharge_credit: Dict[str, float] = field(
        default_factory=lambda: {"E": 0.0, "W": 0.0, "N": 0.0, "S": 0.0}
    )
    incoming_platoon_eta: float = -1.0   # Coordinated green-wave countdown
    incoming_ev_alert_eta: float = -1.0  # Cascading EV preemption countdown


# Demand function returns dict: {entry_key: rate_veh_per_s}
# Keys: "EW_E" (west entry -> I1), "EW_W" (east entry -> I3), "N0","S0","N1","S1","N2","S2"
CorridorDemand = Callable[[float, float], Dict[str, float]]


class CorridorSimulator:
    """Simulates a 3-intersection arterial corridor with spillover & V2I coordination."""

    def __init__(self, config: Optional[CorridorConfig] = None) -> None:
        self.config = config or CorridorConfig()

    def _link_occupancy(
        self,
        nodes: List[NodeState],
        in_transit: List[InTransitVehicle],
        target_node: int,
        lane_key: str,
    ) -> int:
        queued = len(nodes[target_node].queues[lane_key])
        moving = sum(
            1 for tv in in_transit if tv.target_node == target_node and tv.lane_key == lane_key
        )
        return queued + moving

    def _should_switch(
        self,
        mode: str,
        node: NodeState,
        nodes: List[NodeState],
        in_transit: List[InTransitVehicle],
        t: float,
    ) -> bool:
        if node.light_state != LightState.GREEN:
            node.empty_active_s = 0.0
            return False

        ew_q = len(node.queues["E"]) + len(node.queues["W"])
        ns_q = len(node.queues["N"]) + len(node.queues["S"])
        active_q = ew_q if node.phase == Phase.EW else ns_q
        opp_q = ns_q if node.phase == Phase.EW else ew_q

        if active_q == 0:
            node.empty_active_s += 1.0
        else:
            node.empty_active_s = 0.0

        # 1. Fixed Timer (30s)
        if mode == "Fixed Timer (30s)":
            return node.time_in_green >= 30.0

        # Local EV counts
        ew_ev = sum(1 for k in ("E", "W") for v in node.queues[k] if v.is_emergency)
        ns_ev = sum(1 for k in ("N", "S") for v in node.queues[k] if v.is_emergency)
        active_ev = ew_ev if node.phase == Phase.EW else ns_ev
        opp_ev = ns_ev if node.phase == Phase.EW else ew_ev

        # 2. Coordinated Corridor extras
        coordinated = mode == "Coordinated Corridor + EV"
        if coordinated:
            # Cascading EV preemption: clear E-W early if an ambulance is approaching from upstream!
            ev_alert_active = (
                node.incoming_ev_alert_eta >= 0
                and node.incoming_ev_alert_eta <= 10.0
            )
            if active_ev > 0:
                return False
            if node.phase == Phase.EW and ev_alert_active:
                return False
            if node.phase == Phase.NS and ev_alert_active and ns_ev == 0:
                return True
            if opp_ev > 0:
                return True

            # Downstream spillover guard (backpressure):
            # If EW is green and both downstream blocks are nearly full (>=80%), switch to NS
            if node.phase == Phase.EW and node.time_in_green >= 10.0 and ns_q > 0:
                e_blocked = (
                    node.node_id < self.config.num_nodes - 1
                    and len(node.queues["E"]) > 0
                    and self._link_occupancy(nodes, in_transit, node.node_id + 1, "E")
                    >= int(self.config.link_capacity * 0.85)
                )
                w_blocked = (
                    node.node_id > 0
                    and len(node.queues["W"]) > 0
                    and self._link_occupancy(nodes, in_transit, node.node_id - 1, "W")
                    >= int(self.config.link_capacity * 0.85)
                )
                if (e_blocked and len(node.queues["W"]) == 0) or (
                    w_blocked and len(node.queues["E"]) == 0
                ) or (e_blocked and w_blocked):
                    return True

            # Green-wave platoon hold: if a platoon is about to arrive on EW (ETA <= 6s), hold EW green
            platoon_arriving = (
                node.phase == Phase.EW
                and node.incoming_platoon_eta >= 0
                and node.incoming_platoon_eta <= 6.0
                and node.time_in_green < 55.0
            )
            if platoon_arriving:
                return False
        else:
            # Uncoordinated Adaptive (still has local EV preemption? Let's keep it pure local adaptive
            # without cross-node handoff so the corridor coordination benefit is crystal clear.)
            if active_ev > 0:
                return False
            if opp_ev > 0:
                return True

        # Shared optimized adaptive rules (min green, gap-out, max green, hysteresis + wait aging)
        if node.time_in_green < 12.0:
            return False

        if opp_q > 0 and node.empty_active_s >= 2.0:
            # If coordinated and NS is green while an EW platoon is about to arrive, switch early
            return True

        if opp_q == 0:
            return False

        if node.time_in_green >= 46.0:
            return True

        # If coordinated and NS is green, let incoming EW platoon pull the light early
        if coordinated and node.phase == Phase.NS and node.incoming_platoon_eta >= 0 and node.incoming_platoon_eta <= 5.0 and node.time_in_green >= 12.0:
            return True

        if node.time_in_green < 22.0:
            return False

        def max_wait(keys: Tuple[str, str]) -> float:
            waits = [t - node.queues[k][0].arrival_time for k in keys if node.queues[k]]
            return max(waits) if waits else 0.0

        active_keys = ("E", "W") if node.phase == Phase.EW else ("N", "S")
        opp_keys = ("N", "S") if node.phase == Phase.EW else ("E", "W")
        active_score = active_q + 0.25 * max_wait(active_keys)
        opp_score = opp_q + 0.25 * max_wait(opp_keys)
        return opp_score > active_score * 1.75 + 5.0

    def run(
        self,
        mode: str,
        scenario_name: str,
        demand_fn: CorridorDemand,
        ev_prob_per_s: float = 0.0,
        seed: int = 42,
    ) -> CorridorResult:
        rng = np.random.default_rng(seed)
        cfg = self.config
        dt = cfg.dt_s
        n_steps = int(round(cfg.duration_s / dt))

        nodes = [NodeState(node_id=i) for i in range(cfg.num_nodes)]
        # Slight offset for fixed timer won't matter under uncoordinated, start same
        in_transit: List[InTransitVehicle] = []
        all_vehicles: List[CorridorVehicle] = []
        exited: List[CorridorVehicle] = []

        next_id = 1
        spillover_blocks = 0
        clearance_s_total = 0.0
        queue_sum = 0.0
        ev_total = 0

        for step in range(n_steps):
            t = step * dt

            # 1. Move in-transit vehicles into downstream queues
            remaining_transit: List[InTransitVehicle] = []
            for tv in in_transit:
                if t >= tv.ready_time:
                    nodes[tv.target_node].queues[tv.lane_key].append(tv.vehicle)
                else:
                    remaining_transit.append(tv)
            in_transit = remaining_transit

            # Countdown V2I alerts
            for nd in nodes:
                if nd.incoming_platoon_eta >= 0:
                    nd.incoming_platoon_eta -= dt
                    if nd.incoming_platoon_eta < -2.0:
                        nd.incoming_platoon_eta = -1.0
                if nd.incoming_ev_alert_eta >= 0:
                    nd.incoming_ev_alert_eta -= dt
                    if nd.incoming_ev_alert_eta < -2.0:
                        nd.incoming_ev_alert_eta = -1.0

            # 2. External arrivals
            rates = demand_fn(t, float(cfg.duration_s))
            entries = [
                ("EW_E", 0, "E"),
                ("EW_W", cfg.num_nodes - 1, "W"),
                ("N0", 0, "N"), ("S0", 0, "S"),
                ("N1", 1, "N"), ("S1", 1, "S"),
                ("N2", 2, "N"), ("S2", 2, "S"),
            ]
            for key, node_idx, lane in entries:
                lam = max(0.0, rates.get(key, 0.0)) * dt
                arr = int(rng.poisson(lam)) if lam > 0 else 0
                for _ in range(arr):
                    v = CorridorVehicle(
                        vehicle_id=next_id,
                        origin=key,
                        direction=key,
                        arrival_time=t,
                        is_emergency=False,
                    )
                    next_id += 1
                    all_vehicles.append(v)
                    nodes[node_idx].queues[lane].append(v)

            # Random corridor ambulance (Eastbound from I1->I3 or Westbound I3->I1)
            if ev_prob_per_s > 0 and rng.random() < ev_prob_per_s * dt:
                go_east = rng.random() < 0.5
                v = CorridorVehicle(
                    vehicle_id=next_id,
                    origin="EW_E" if go_east else "EW_W",
                    direction="EW_E" if go_east else "EW_W",
                    arrival_time=t,
                    is_emergency=True,
                )
                next_id += 1
                ev_total += 1
                all_vehicles.append(v)
                if go_east:
                    nodes[0].queues["E"].append(v)
                else:
                    nodes[cfg.num_nodes - 1].queues["W"].append(v)

            # 3. Update waits & stops for queued vehicles
            for nd in nodes:
                for lane_key, q in nd.queues.items():
                    is_red = not (
                        nd.light_state == LightState.GREEN
                        and (
                            (nd.phase == Phase.EW and lane_key in ("E", "W"))
                            or (nd.phase == Phase.NS and lane_key in ("N", "S"))
                        )
                    )
                    for v in q:
                        if is_red:
                            v.total_wait_s += dt
                            if not v.is_stopped:
                                v.stops += 1
                                v.is_stopped = True
                        else:
                            v.is_stopped = False

            # 4. Step each intersection signal & discharge
            for nd in nodes:
                if nd.light_state == LightState.GREEN:
                    factor = 0.25 if nd.time_in_green < cfg.startup_lost_s else 1.0
                    active_lanes = ("E", "W") if nd.phase == Phase.EW else ("N", "S")
                    for lane_key in active_lanes:
                        q = nd.queues[lane_key]
                        if not q:
                            nd.discharge_credit[lane_key] = 0.0
                            continue

                        nd.discharge_credit[lane_key] += cfg.sat_flow_veh_per_s * factor * dt
                        while nd.discharge_credit[lane_key] >= 1.0 and q:
                            # Check downstream spillover for arterial E/W movement
                            if lane_key == "E" and nd.node_id < cfg.num_nodes - 1:
                                occ = self._link_occupancy(nodes, in_transit, nd.node_id + 1, "E")
                                if occ >= cfg.link_capacity:
                                    spillover_blocks += 1
                                    nd.discharge_credit[lane_key] = 0.0
                                    break
                            if lane_key == "W" and nd.node_id > 0:
                                occ = self._link_occupancy(nodes, in_transit, nd.node_id - 1, "W")
                                if occ >= cfg.link_capacity:
                                    spillover_blocks += 1
                                    nd.discharge_credit[lane_key] = 0.0
                                    break

                            veh = q.popleft()
                            veh.is_stopped = False
                            nd.discharge_credit[lane_key] -= 1.0

                            # Route to next node or exit network
                            if lane_key == "E" and nd.node_id < cfg.num_nodes - 1:
                                next_node = nd.node_id + 1
                                in_transit.append(
                                    InTransitVehicle(veh, next_node, "E", t + cfg.link_travel_s)
                                )
                                if mode == "Coordinated Corridor + EV":
                                    if veh.is_emergency:
                                        nodes[next_node].incoming_ev_alert_eta = cfg.link_travel_s
                                    elif len(q) >= 2:
                                        nodes[next_node].incoming_platoon_eta = cfg.link_travel_s
                            elif lane_key == "W" and nd.node_id > 0:
                                next_node = nd.node_id - 1
                                in_transit.append(
                                    InTransitVehicle(veh, next_node, "W", t + cfg.link_travel_s)
                                )
                                if mode == "Coordinated Corridor + EV":
                                    if veh.is_emergency:
                                        nodes[next_node].incoming_ev_alert_eta = cfg.link_travel_s
                                    elif len(q) >= 2:
                                        nodes[next_node].incoming_platoon_eta = cfg.link_travel_s
                            else:
                                veh.departure_time = t + dt
                                exited.append(veh)

                    if self._should_switch(mode, nd, nodes, in_transit, t):
                        nd.light_state = LightState.YELLOW
                        nd.time_in_state = 0.0
                    else:
                        nd.time_in_state += dt
                        nd.time_in_green += dt

                elif nd.light_state == LightState.YELLOW:
                    clearance_s_total += dt
                    nd.time_in_state += dt
                    if nd.time_in_state >= cfg.yellow_s:
                        nd.light_state = LightState.ALL_RED
                        nd.time_in_state = 0.0

                elif nd.light_state == LightState.ALL_RED:
                    clearance_s_total += dt
                    nd.time_in_state += dt
                    if nd.time_in_state >= cfg.all_red_s:
                        nd.phase = nd.phase.opposite
                        nd.light_state = LightState.GREEN
                        nd.time_in_state = 0.0
                        nd.time_in_green = 0.0
                        for k in ("E", "W", "N", "S"):
                            nd.discharge_credit[k] = 0.0

            # Track total queued cars across all 3 intersections
            queue_sum += sum(len(q) for nd in nodes for q in nd.queues.values())

        # Aggregate metrics across ALL vehicles (exited + still queued/in-transit)
        waits = [v.total_wait_s for v in all_vehicles]
        stops = [v.stops for v in all_vehicles]
        ev_waits = [v.total_wait_s for v in all_vehicles if v.is_emergency]
        ev_exited = sum(1 for v in exited if v.is_emergency)

        avg_wait = float(np.mean(waits)) if waits else 0.0
        p95_wait = float(np.percentile(waits, 95)) if waits else 0.0
        avg_stops = float(np.mean(stops)) if stops else 0.0
        ev_avg = float(np.mean(ev_waits)) if ev_waits else 0.0
        ev_max = float(np.max(ev_waits)) if ev_waits else 0.0

        throughput = len(exited) / (cfg.duration_s / 60.0)
        clearance_pct = (clearance_s_total / (cfg.duration_s * cfg.num_nodes)) * 100.0
        avg_q = queue_sum / max(1, n_steps)

        return CorridorResult(
            mode=mode,
            scenario=scenario_name,
            seed=seed,
            total_arrived=len(all_vehicles),
            total_exited=len(exited),
            throughput_per_min=throughput,
            avg_travel_wait_s=avg_wait,
            p95_wait_s=p95_wait,
            avg_stops_per_veh=avg_stops,
            spillover_blocks=spillover_blocks,
            clearance_pct=clearance_pct,
            ev_total=ev_total,
            ev_exited=ev_exited,
            ev_avg_wait_s=ev_avg,
            ev_max_wait_s=ev_max,
            avg_corridor_queue=avg_q,
        )
