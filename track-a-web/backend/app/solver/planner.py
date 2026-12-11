"""Local supply allocation: `plan(snapshot) -> PlanResult` using scipy.optimize.milp (HiGHS).

Pure function: numeric data and opaque IDs in, allocations out. No HTTP, no LLM, no database.

Lexicographic objective (all maximizations are negated for SciPy):
  1-3. allocated critical, then high, then normal units
  4.   number of fully covered need lines
  5.   sum(age_minutes[n] * q[n])
  6.   minimise sum(c[w,n] * x[w,n])
After each proven optimum its integer value is fixed before the next stage. Constant stages are
skipped. A shared time budget spans all stages.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

PRIORITIES = ("critical", "high", "normal")
MAX_AGE_MINUTES = 525_600  # one year: bounds the age objective
INT_TOL = 1e-6


@dataclass(frozen=True)
class NeedIn:
    id: str
    demand: int
    priority: str
    age_minutes: int


@dataclass(frozen=True)
class WarehouseIn:
    id: str
    supply: int


@dataclass(frozen=True)
class RouteIn:
    warehouse_id: str
    need_id: str
    cost: int


@dataclass(frozen=True)
class Snapshot:
    needs: Sequence[NeedIn]
    warehouses: Sequence[WarehouseIn]
    routes: Sequence[RouteIn]
    time_budget_s: float = 2.0


@dataclass(frozen=True)
class Allocation:
    need_id: str
    warehouse_id: str
    quantity: int


@dataclass
class Candidate:
    allocations: list[Allocation]
    objective: tuple[int, ...]
    uncovered: list[dict]


@dataclass
class PlanResult:
    status: str  # optimal | best_found | fallback | empty | failed
    chosen: str  # solver | baseline | none
    proposed: Candidate
    baseline: Candidate
    elapsed_ms: int
    stages: list[dict] = field(default_factory=list)

    @property
    def optimal(self) -> bool:
        return self.status == "optimal"


class InvalidSnapshot(ValueError):
    pass


# --------------------------------------------------------------------------- validation


def _check_snapshot(s: Snapshot) -> None:
    need_ids = set()
    for n in s.needs:
        if n.id in need_ids:
            raise InvalidSnapshot(f"duplicate need {n.id}")
        need_ids.add(n.id)
        if not isinstance(n.demand, int) or n.demand < 0:
            raise InvalidSnapshot("demand must be a nonnegative integer")
        if n.priority not in PRIORITIES:
            raise InvalidSnapshot(f"unknown priority {n.priority}")
        if not isinstance(n.age_minutes, int) or n.age_minutes < 0:
            raise InvalidSnapshot("age must be a nonnegative integer")
    wh_ids = set()
    for w in s.warehouses:
        if w.id in wh_ids:
            raise InvalidSnapshot(f"duplicate warehouse {w.id}")
        wh_ids.add(w.id)
        if not isinstance(w.supply, int) or w.supply < 0:
            raise InvalidSnapshot("supply must be a nonnegative integer")
    pairs = set()
    for r in s.routes:
        if r.warehouse_id not in wh_ids or r.need_id not in need_ids:
            raise InvalidSnapshot("route references unknown warehouse or need")
        if (r.warehouse_id, r.need_id) in pairs:
            raise InvalidSnapshot("duplicate route")
        pairs.add((r.warehouse_id, r.need_id))
        if not isinstance(r.cost, int) or r.cost < 0:
            raise InvalidSnapshot("cost must be a nonnegative integer")


def validate_allocations(s: Snapshot, allocs: Sequence[Allocation]) -> None:
    """Assert no negative or over-allocation, no forbidden routes and no invented quantities."""
    routes = {(r.warehouse_id, r.need_id) for r in s.routes}
    supply = {w.id: w.supply for w in s.warehouses}
    demand = {n.id: n.demand for n in s.needs}
    used: dict[str, int] = {}
    got: dict[str, int] = {}
    for a in allocs:
        if not isinstance(a.quantity, int) or a.quantity <= 0:
            raise AssertionError("allocation quantities must be positive integers")
        if (a.warehouse_id, a.need_id) not in routes:
            raise AssertionError(f"forbidden route {a.warehouse_id}->{a.need_id}")
        used[a.warehouse_id] = used.get(a.warehouse_id, 0) + a.quantity
        got[a.need_id] = got.get(a.need_id, 0) + a.quantity
    for w, u in used.items():
        if u > supply[w]:
            raise AssertionError(f"warehouse {w} over-allocated")
    for n, g in got.items():
        if g > demand[n]:
            raise AssertionError(f"need {n} over-allocated")


def objective_tuple(s: Snapshot, allocs: Sequence[Allocation]) -> tuple[int, ...]:
    """(critical units, high units, normal units, full lines, age·units, −cost); larger is better."""
    needs = {n.id: n for n in s.needs}
    cost = {(r.warehouse_id, r.need_id): r.cost for r in s.routes}
    q: dict[str, int] = {}
    total_cost = 0
    for a in allocs:
        q[a.need_id] = q.get(a.need_id, 0) + a.quantity
        total_cost += cost[(a.warehouse_id, a.need_id)] * a.quantity
    units = {p: 0 for p in PRIORITIES}
    full = 0
    age = 0
    for nid, qty in q.items():
        n = needs[nid]
        units[n.priority] += qty
        age += min(n.age_minutes, MAX_AGE_MINUTES) * qty
    for n in s.needs:
        if n.demand > 0 and q.get(n.id, 0) == n.demand:
            full += 1
    return (units["critical"], units["high"], units["normal"], full, age, -total_cost)


def _uncovered(s: Snapshot, allocs: Sequence[Allocation]) -> list[dict]:
    got: dict[str, int] = {}
    for a in allocs:
        got[a.need_id] = got.get(a.need_id, 0) + a.quantity
    supply = {w.id: w.supply for w in s.warehouses}
    out = []
    for n in s.needs:
        planned = got.get(n.id, 0)
        if planned >= n.demand:
            continue
        reach = [r for r in s.routes if r.need_id == n.id]
        if not reach:
            reason = "no_eligible_route"
        elif all(supply[r.warehouse_id] == 0 for r in reach):
            reason = "no_stock_in_reach"
        else:
            reason = "stock_used_by_higher_ranked_needs"
        out.append(
            {"need_id": n.id, "demand": n.demand, "planned": planned,
             "shortage": n.demand - planned, "reason": reason}
        )
    return out


def _candidate(s: Snapshot, allocs: list[Allocation]) -> Candidate:
    allocs = sorted(allocs, key=lambda a: (a.need_id, a.warehouse_id))
    validate_allocations(s, allocs)
    return Candidate(allocs, objective_tuple(s, allocs), _uncovered(s, allocs))


# --------------------------------------------------------------------------- baseline


def baseline_plan(s: Snapshot) -> Candidate:
    """Deterministic greedy: urgency, oldest first, stable ID; cheapest eligible warehouse first."""
    rank = {p: i for i, p in enumerate(PRIORITIES)}
    remaining = {w.id: w.supply for w in s.warehouses}
    allocs: list[Allocation] = []
    for n in sorted(s.needs, key=lambda n: (rank[n.priority], -n.age_minutes, n.id)):
        left = n.demand
        for r in sorted((r for r in s.routes if r.need_id == n.id), key=lambda r: (r.cost, r.warehouse_id)):
            if left <= 0:
                break
            take = min(left, remaining[r.warehouse_id])
            if take > 0:
                allocs.append(Allocation(n.id, r.warehouse_id, take))
                remaining[r.warehouse_id] -= take
                left -= take
    return _candidate(s, allocs)


# --------------------------------------------------------------------------- MILP


def plan(s: Snapshot) -> PlanResult:
    t0 = time.monotonic()
    _check_snapshot(s)
    base = baseline_plan(s)

    needs = [n for n in s.needs if n.demand > 0]
    wh = {w.id: w for w in s.warehouses if w.supply > 0}
    need_idx = {n.id: i for i, n in enumerate(needs)}
    edges = [r for r in s.routes if r.need_id in need_idx and r.warehouse_id in wh]

    def elapsed() -> int:
        return int((time.monotonic() - t0) * 1000)

    if not needs or not edges:
        empty = _candidate(s, [])
        return PlanResult("empty", "none", empty, base, elapsed())

    E, N = len(edges), len(needs)
    nv = E + N  # x[0..E) then y[0..N)
    wh_list = sorted(wh)
    A_rows: list[np.ndarray] = []
    lo: list[float] = []
    hi: list[float] = []

    # warehouse supply: sum_n x[w,n] <= S[w]
    for w in wh_list:
        row = np.zeros(nv)
        for e, r in enumerate(edges):
            if r.warehouse_id == w:
                row[e] = 1
        A_rows.append(row); lo.append(-np.inf); hi.append(wh[w].supply)
    # need linking: D*y <= q <= D - 1 + y  (implies 0 <= q <= D)
    for i, n in enumerate(needs):
        row = np.zeros(nv)
        for e, r in enumerate(edges):
            if r.need_id == n.id:
                row[e] = 1
        a = row.copy(); a[E + i] = -n.demand
        A_rows.append(a); lo.append(0); hi.append(np.inf)
        b = row.copy(); b[E + i] = -1
        A_rows.append(b); lo.append(-np.inf); hi.append(n.demand - 1)

    ub = np.array(
        [min(wh[r.warehouse_id].supply, needs[need_idx[r.need_id]].demand) for r in edges] + [1] * N,
        dtype=float,
    )
    bounds = Bounds(np.zeros(nv), ub)
    integrality = np.ones(nv)

    def units_coef(priority: str) -> np.ndarray:
        c = np.zeros(nv)
        for e, r in enumerate(edges):
            if needs[need_idx[r.need_id]].priority == priority:
                c[e] = 1
        return c

    full_coef = np.zeros(nv); full_coef[E:] = 1
    age_coef = np.zeros(nv)
    cost_coef = np.zeros(nv)
    for e, r in enumerate(edges):
        age_coef[e] = min(needs[need_idx[r.need_id]].age_minutes, MAX_AGE_MINUTES)
        cost_coef[e] = r.cost
    stages = [(f"{p}_units", units_coef(p), True) for p in PRIORITIES]
    stages += [("full_lines", full_coef, True), ("age", age_coef, True), ("cost", cost_coef, False)]

    stage_log: list[dict] = []
    all_optimal = True
    incumbent: np.ndarray | None = None
    for name, coef, maximize in stages:
        if not coef.any():
            stage_log.append({"stage": name, "status": "skipped_constant"})
            continue
        remaining = s.time_budget_s - (time.monotonic() - t0)
        if remaining <= 0.01:
            all_optimal = False
            stage_log.append({"stage": name, "status": "no_time"})
            break
        res = milp(
            c=-coef if maximize else coef,
            constraints=[LinearConstraint(np.vstack(A_rows), np.array(lo), np.array(hi))],
            integrality=integrality,
            bounds=bounds,
            options={"time_limit": remaining, "mip_rel_gap": 0, "disp": False},
        )
        stage_log.append({"stage": name, "status": int(res.status), "message": str(res.message)})
        if res.x is not None and _integral_and_feasible(res.x, A_rows, lo, hi, ub):
            incumbent = np.round(res.x)
        if res.status != 0 or res.x is None:
            all_optimal = False
            break
        value = float(np.round(coef @ np.round(res.x)))
        # Fix this stage's optimum (integers ⇒ a half-unit margin is exact and tolerance-safe).
        A_rows.append(coef.copy())
        if maximize:
            lo.append(value - 0.5); hi.append(np.inf)
        else:
            lo.append(-np.inf); hi.append(value + 0.5)

    if incumbent is None:
        return PlanResult("fallback" if base.allocations else "failed", "baseline", base, base,
                          elapsed(), stage_log)
    allocs = [
        Allocation(edges[e].need_id, edges[e].warehouse_id, int(incumbent[e]))
        for e in range(E)
        if int(incumbent[e]) > 0
    ]
    try:
        cand = _candidate(s, allocs)
    except AssertionError:
        return PlanResult("fallback", "baseline", base, base, elapsed(), stage_log)
    if all_optimal:
        return PlanResult("optimal", "solver", cand, base, elapsed(), stage_log)
    if cand.objective >= base.objective:
        return PlanResult("best_found", "solver", cand, base, elapsed(), stage_log)
    return PlanResult("fallback", "baseline", base, base, elapsed(), stage_log)


def _integral_and_feasible(x, A_rows, lo, hi, ub) -> bool:
    if np.any(np.abs(x - np.round(x)) > INT_TOL):
        return False
    xr = np.round(x)
    if np.any(xr < -INT_TOL) or np.any(xr > ub + INT_TOL):
        return False
    A = np.vstack(A_rows)
    ax = A @ xr
    return bool(np.all(ax >= np.array(lo) - 1e-6) and np.all(ax <= np.array(hi) + 1e-6))
