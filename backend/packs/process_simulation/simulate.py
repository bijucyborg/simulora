"""SimPy discrete-event Monte Carlo simulator with branching, rework loops, and time-replay snapshots."""
from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict

import simpy
from pydantic import BaseModel, ConfigDict, Field

from .schema import Plan, Scenario

MAX_REWORKS = 5
REPLAY_BUCKETS = 24
WARMUP_DAYS = 2
MEASURE_DAYS = 5


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runs: int = Field(default=60, ge=5, le=500, description="Number of independent Monte Carlo multi-day runs")
    seed: int = Field(default=42)


class StageStats(BaseModel):
    stage_id: str
    workstations: int
    busy_share: float
    mean_queue: float
    max_queue: int
    mean_wait_minutes: float
    rework_count_per_day: float


class StageSnapshot(BaseModel):
    stage_id: str
    queue: int
    busy: int
    capacity: int
    utilization: float


class TimelinePoint(BaseModel):
    minute: int
    label: str
    completed: int
    reworked: int
    in_queues: int
    stages: list[StageSnapshot]


class FrontierPoint(BaseModel):
    extra_workstations: int
    allocation: dict[str, int]
    throughput_per_day: float
    mean_wait_minutes: float
    peak_utilization: float


class Reliability(BaseModel):
    runs: int
    throughput_per_day: float
    throughput_p10: float
    throughput_p90: float
    mean_cycle_minutes: float
    p50_cycle_minutes: float
    p95_cycle_minutes: float
    mean_wait_minutes: float
    p50_wait_minutes: float
    p95_wait_minutes: float
    within_target_wait: float
    rework_rate: float
    peak_utilization: float
    bottleneck_stage_id: str
    stages: list[StageStats]
    timeline: list[TimelinePoint]
    frontier: list[FrontierPoint]


def varied(settings: Settings) -> list[str]:
    return [
        "Random order arrival times and product mix across routes",
        "Work time spread (lognormal variation) at each stage",
        "Quality rework loops returning faulty items to earlier stages",
        "Random workstation absenteeism and equipment breakdowns (when set)",
    ]


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * p
    lo = math.floor(idx)
    hi = min(len(ordered) - 1, lo + 1)
    frac = idx - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def _lognormal(rng: random.Random, mean: float, cv: float) -> float:
    if mean <= 0 or cv <= 0:
        return max(0.05, mean)
    sigma = math.sqrt(math.log1p(cv * cv))
    mu = math.log(mean) - 0.5 * sigma * sigma
    return max(0.05, rng.lognormvariate(mu, sigma))


def _simulate_once(
    s: Scenario,
    workstations: dict[str, int],
    seed: int,
    *,
    capture_timeline: bool = False,
) -> dict:
    """Run WARMUP_DAYS + MEASURE_DAYS of continuous multi-stage discrete-event simulation in SimPy."""
    rng = random.Random(seed)
    env = simpy.Environment()
    day_minutes = s.operating_hours_per_day * 60.0
    warmup_end = WARMUP_DAYS * day_minutes
    total_end = (WARMUP_DAYS + MEASURE_DAYS) * day_minutes
    speed = 1.0 - s.time_reduction_percent / 100.0
    stages_by_id = {st.id: st for st in s.stages}
    routes_by_id = {r.id: r for r in s.routes}
    route_weights = [r.share_percent for r in s.routes]
    route_list = list(s.routes)

    # Active workstations per stage (adjusted by daily absenteeism draw)
    active_cap: dict[str, int] = {}
    for st in s.stages:
        base_n = max(1, workstations[st.id])
        if st.absent_percent > 0:
            present = sum(1 for _ in range(base_n) if rng.random() >= st.absent_percent / 100.0)
            active_cap[st.id] = max(1, present)
        else:
            active_cap[st.id] = base_n

    resources = {sid: simpy.Resource(env, capacity=active_cap[sid]) for sid in stages_by_id}
    shared_res = [(set(t.stage_ids), simpy.Resource(env, capacity=t.quantity)) for t in s.shared]

    busy_time: dict[str, float] = defaultdict(float)
    queue_area: dict[str, float] = defaultdict(float)
    queue_len: dict[str, int] = defaultdict(int)
    queue_max: dict[str, int] = defaultdict(int)
    queue_changed: dict[str, float] = {sid: warmup_end for sid in stages_by_id}
    stage_waits: dict[str, list[float]] = defaultdict(list)
    rework_counts: dict[str, int] = defaultdict(int)
    in_service: dict[str, int] = defaultdict(int)

    completed_cycle: list[float] = []
    completed_wait: list[float] = []
    completed_count = 0
    reworked_orders = 0
    day_completed = 0
    day_reworked = 0

    def update_queue(sid: str, delta: int) -> None:
        now = env.now
        if now >= warmup_end:
            queue_area[sid] += queue_len[sid] * (now - max(queue_changed[sid], warmup_end))
        queue_changed[sid] = now
        queue_len[sid] += delta
        if now >= warmup_end and queue_len[sid] > queue_max[sid]:
            queue_max[sid] = queue_len[sid]

    def process_order(route_id: str) -> simpy.events.Event:
        nonlocal completed_count, reworked_orders, day_completed, day_reworked
        route = routes_by_id[route_id]
        created_at = env.now
        total_wait = 0.0
        reworks = 0
        had_rework = False
        idx = 0

        while idx < len(route.stages):
            sid = route.stages[idx]
            st = stages_by_id[sid]
            joined = env.now
            update_queue(sid, 1)

            with resources[sid].request() as req:
                yield req
                update_queue(sid, -1)
                wait = env.now - joined
                total_wait += wait
                if env.now >= warmup_end:
                    stage_waits[sid].append(wait)

                # Acquire any shared equipment needed by this stage
                extra_reqs = [res.request() for sids, res in shared_res if sid in sids]
                for er in extra_reqs:
                    yield er
                try:
                    base_mean = max(0.1, st.mean_minutes * route.time_multiplier * speed + s.extra_minutes_per_stage)
                    duration = _lognormal(rng, base_mean, st.variability)
                    # Breakdown interruption during service
                    if (
                        st.stops_every_minutes > 0
                        and st.stops_for_minutes > 0
                        and rng.random() < min(0.95, duration / st.stops_every_minutes)
                    ):
                        duration += rng.expovariate(1.0 / st.stops_for_minutes)
                    start_work = env.now
                    in_service[sid] += 1
                    yield env.timeout(duration)
                    in_service[sid] -= 1
                    end_work = env.now
                    if end_work > warmup_end:
                        overlap = min(end_work, total_end) - max(start_work, warmup_end)
                        if overlap > 0:
                            busy_time[sid] += overlap
                finally:
                    for (_, res), er in zip(
                        [(sids, r) for sids, r in shared_res if sid in sids],
                        extra_reqs,
                        strict=True,
                    ):
                        res.release(er)

            # Rework check after completing stage
            if (
                st.rework_percent > 0
                and st.rework_to_stage_id
                and reworks < MAX_REWORKS
                and rng.random() < st.rework_percent / 100.0
            ):
                reworks += 1
                had_rework = True
                if env.now >= warmup_end:
                    rework_counts[sid] += 1
                    if env.now < warmup_end + day_minutes:
                        day_reworked += 1
                if st.rework_to_stage_id in route.stages:
                    idx = route.stages.index(st.rework_to_stage_id)
                    continue
            idx += 1

        if env.now >= warmup_end and env.now <= total_end:
            completed_count += 1
            if had_rework:
                reworked_orders += 1
            completed_cycle.append(env.now - created_at)
            completed_wait.append(total_wait)
            if env.now < warmup_end + day_minutes:
                day_completed += 1

    def arrival_generator():
        rate_per_min = s.arrivals_per_day / day_minutes
        while env.now < total_end:
            inter = rng.expovariate(rate_per_min)
            yield env.timeout(inter)
            if env.now >= total_end:
                break
            chosen = rng.choices(route_list, weights=route_weights, k=1)[0]
            env.process(process_order(chosen.id))

    timeline: list[TimelinePoint] = []

    def recorder():
        step = day_minutes / REPLAY_BUCKETS
        yield env.timeout(warmup_end)
        for b in range(REPLAY_BUCKETS + 1):
            minute = round(b * step)
            h, m = divmod(minute, 60)
            snaps = [
                StageSnapshot(
                    stage_id=st.id,
                    queue=queue_len[st.id],
                    busy=in_service[st.id],
                    capacity=active_cap[st.id],
                    utilization=round(in_service[st.id] / active_cap[st.id], 3),
                )
                for st in s.stages
            ]
            timeline.append(TimelinePoint(
                minute=minute,
                label=f"{h:02d}:{m:02d}",
                completed=day_completed,
                reworked=day_reworked,
                in_queues=sum(queue_len.values()),
                stages=snaps,
            ))
            if b < REPLAY_BUCKETS:
                yield env.timeout(step)

    env.process(arrival_generator())
    if capture_timeline:
        env.process(recorder())
    env.run(until=total_end)

    # Flush final queue area
    measure_minutes = MEASURE_DAYS * day_minutes
    stage_out: dict[str, dict] = {}
    for st in s.stages:
        sid = st.id
        queue_area[sid] += queue_len[sid] * max(0.0, total_end - max(queue_changed[sid], warmup_end))
        cap_minutes = active_cap[sid] * measure_minutes
        stage_out[sid] = {
            "busy_share": min(1.0, busy_time[sid] / cap_minutes) if cap_minutes > 0 else 0.0,
            "mean_queue": queue_area[sid] / measure_minutes if measure_minutes > 0 else 0.0,
            "max_queue": queue_max[sid],
            "mean_wait": statistics.fmean(stage_waits[sid]) if stage_waits[sid] else 0.0,
            "rework_per_day": rework_counts[sid] / MEASURE_DAYS,
        }

    return {
        "throughput_per_day": completed_count / MEASURE_DAYS,
        "cycles": completed_cycle,
        "waits": completed_wait,
        "rework_rate": reworked_orders / completed_count if completed_count else 0.0,
        "stages": stage_out,
        "timeline": timeline,
    }


def _frontier(s: Scenario, base_ws: dict[str, int], seed: int) -> list[FrontierPoint]:
    """Evaluate +0..+4 marginal bottleneck workstation investments for the Pareto capacity curve."""
    ws = dict(base_ws)
    added: dict[str, int] = {}
    points: list[FrontierPoint] = []
    for extra in range(5):
        runs = [_simulate_once(s, ws, seed + 10_000 + extra * 100 + i) for i in range(12)]
        tp = statistics.fmean(r["throughput_per_day"] for r in runs)
        all_waits = [w for r in runs for w in r["waits"]]
        mean_w = statistics.fmean(all_waits) if all_waits else 0.0
        util_by_stage = {
            st.id: statistics.fmean(r["stages"][st.id]["busy_share"] for r in runs)
            for st in s.stages
        }
        worst = max(util_by_stage, key=util_by_stage.__getitem__)
        points.append(FrontierPoint(
            extra_workstations=extra,
            allocation=dict(added),
            throughput_per_day=round(tp, 2),
            mean_wait_minutes=round(mean_w, 1),
            peak_utilization=round(util_by_stage[worst], 3),
        ))
        ws[worst] += 1
        added[worst] = added.get(worst, 0) + 1
    return points


def simulate(s: Scenario, plan: Plan, settings: Settings | None = None) -> Reliability:
    cfg = settings or Settings()
    workstations = {p.stage_id: p.total_workstations for p in plan.stages}
    results = [
        _simulate_once(s, workstations, cfg.seed + i, capture_timeline=(i == 0))
        for i in range(cfg.runs)
    ]

    throughputs = [r["throughput_per_day"] for r in results]
    all_cycles = [c for r in results for c in r["cycles"]]
    all_waits = [w for r in results for w in r["waits"]]
    rework_rate = statistics.fmean(r["rework_rate"] for r in results)

    stage_stats: list[StageStats] = []
    for st in s.stages:
        sid = st.id
        stage_stats.append(StageStats(
            stage_id=sid,
            workstations=workstations[sid],
            busy_share=round(statistics.fmean(r["stages"][sid]["busy_share"] for r in results), 4),
            mean_queue=round(statistics.fmean(r["stages"][sid]["mean_queue"] for r in results), 2),
            max_queue=max(r["stages"][sid]["max_queue"] for r in results),
            mean_wait_minutes=round(statistics.fmean(r["stages"][sid]["mean_wait"] for r in results), 1),
            rework_count_per_day=round(statistics.fmean(r["stages"][sid]["rework_per_day"] for r in results), 2),
        ))

    bottleneck = max(stage_stats, key=lambda x: (x.busy_share, x.mean_queue))
    within = sum(1 for w in all_waits if w <= s.target_wait_minutes) / len(all_waits) if all_waits else 1.0

    # Pick the run closest to median throughput for a clean representative timeline replay
    med_tp = statistics.median(throughputs)
    rep_idx = min(range(len(results)), key=lambda i: abs(results[i]["throughput_per_day"] - med_tp))
    timeline = (
        results[rep_idx]["timeline"]
        if results[rep_idx]["timeline"]
        else _simulate_once(s, workstations, cfg.seed + rep_idx, capture_timeline=True)["timeline"]
    )

    base_ws = {st.id: st.workstations for st in s.stages}
    frontier = _frontier(s, base_ws, cfg.seed)

    return Reliability(
        runs=cfg.runs,
        throughput_per_day=round(statistics.fmean(throughputs), 2),
        throughput_p10=round(_percentile(throughputs, 0.10), 2),
        throughput_p90=round(_percentile(throughputs, 0.90), 2),
        mean_cycle_minutes=round(statistics.fmean(all_cycles) if all_cycles else 0.0, 1),
        p50_cycle_minutes=round(_percentile(all_cycles, 0.50), 1),
        p95_cycle_minutes=round(_percentile(all_cycles, 0.95), 1),
        mean_wait_minutes=round(statistics.fmean(all_waits) if all_waits else 0.0, 1),
        p50_wait_minutes=round(_percentile(all_waits, 0.50), 1),
        p95_wait_minutes=round(_percentile(all_waits, 0.95), 1),
        within_target_wait=round(within, 4),
        rework_rate=round(rework_rate, 4),
        peak_utilization=bottleneck.busy_share,
        bottleneck_stage_id=bottleneck.stage_id,
        stages=stage_stats,
        timeline=timeline,
        frontier=frontier,
    )
