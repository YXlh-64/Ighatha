"""Solver regression set (README §9): compare against exhaustive enumeration of small integer
allocations using the same lexicographic objective tuple. Pure tests, no database needed."""
from __future__ import annotations

import itertools
import random

import pytest

from app.solver import (
    Allocation,
    NeedIn,
    RouteIn,
    Snapshot,
    WarehouseIn,
    objective_tuple,
    plan,
    validate_allocations,
)


@pytest.fixture(autouse=True)
def database():  # override the DB fixtures: solver tests are pure
    yield


@pytest.fixture(autouse=True)
def clean_db():
    yield


def exhaustive_best(s: Snapshot) -> tuple[int, ...]:
    supply = {w.id: w.supply for w in s.warehouses}
    demand = {n.id: n.demand for n in s.needs}
    ranges = [range(0, min(supply[r.warehouse_id], demand[r.need_id]) + 1) for r in s.routes]
    best = objective_tuple(s, [])
    for combo in itertools.product(*ranges):
        allocs = [Allocation(r.need_id, r.warehouse_id, q) for r, q in zip(s.routes, combo) if q > 0]
        try:
            validate_allocations(s, allocs)
        except AssertionError:
            continue
        best = max(best, objective_tuple(s, allocs))
    return best


def check(s: Snapshot):
    r = plan(s)
    validate_allocations(s, r.proposed.allocations)
    validate_allocations(s, r.baseline.allocations)
    assert r.proposed.objective == exhaustive_best(s)
    assert r.proposed.objective >= r.baseline.objective
    return r


def alloc_map(r) -> dict[tuple[str, str], int]:
    return {(a.warehouse_id, a.need_id): a.quantity for a in r.proposed.allocations}


def test_school_and_hall_joint_plan_beats_nearest_first():
    s = Snapshot(
        needs=[NeedIn("school", 1, "normal", 20), NeedIn("hall", 1, "normal", 10)],
        warehouses=[WarehouseIn("atlas", 1), WarehouseIn("amel", 1)],
        routes=[RouteIn("atlas", "school", 1), RouteIn("atlas", "hall", 2), RouteIn("amel", "school", 3)],
    )
    r = check(s)
    assert r.status == "optimal"
    assert alloc_map(r) == {("amel", "school"): 1, ("atlas", "hall"): 1}
    # Nearest-first baseline: Atlas → school, hall uncovered (1 of 2 vs 2 of 2).
    assert {(a.warehouse_id, a.need_id) for a in r.baseline.allocations} == {("atlas", "school")}
    assert [u["need_id"] for u in r.baseline.uncovered] == ["hall"]
    assert r.proposed.uncovered == []


def test_demand_10_stock_6():
    s = Snapshot([NeedIn("n", 10, "normal", 5)], [WarehouseIn("w", 6)], [RouteIn("w", "n", 1)])
    r = check(s)
    assert alloc_map(r) == {("w", "n"): 6}
    assert r.proposed.uncovered[0]["shortage"] == 4


def test_critical_line_wins_single_kit():
    s = Snapshot(
        [NeedIn("normal", 1, "normal", 100), NeedIn("crit", 2, "critical", 1)],
        [WarehouseIn("w", 1)],
        [RouteIn("w", "normal", 0), RouteIn("w", "crit", 5)],
    )
    r = check(s)
    assert alloc_map(r) == {("w", "crit"): 1}


def test_empty_stock_keeps_needs_visible():
    s = Snapshot([NeedIn("a", 2, "high", 1), NeedIn("b", 1, "normal", 1)], [WarehouseIn("w", 0)],
                 [RouteIn("w", "a", 1), RouteIn("w", "b", 1)])
    r = check(s)
    assert r.proposed.allocations == []
    assert {u["need_id"] for u in r.proposed.uncovered} == {"a", "b"}
    assert all(u["reason"] == "no_stock_in_reach" for u in r.proposed.uncovered)


def test_older_need_wins_even_if_newer_is_cheaper():
    s = Snapshot(
        [NeedIn("old", 1, "normal", 30), NeedIn("new", 1, "normal", 5)],
        [WarehouseIn("w", 1)],
        [RouteIn("w", "old", 9), RouteIn("w", "new", 1)],
    )
    r = check(s)
    assert alloc_map(r) == {("w", "old"): 1}


def test_route_unavailable_gives_access_reason():
    s = Snapshot([NeedIn("n", 1, "normal", 1)], [WarehouseIn("w", 5)], [])
    r = check(s)
    assert r.proposed.allocations == []
    assert r.proposed.uncovered[0]["reason"] == "no_eligible_route"


def test_full_coverage_tie_break():
    s = Snapshot(
        [NeedIn("three", 3, "normal", 10), NeedIn("two", 2, "normal", 10)],
        [WarehouseIn("w", 2)],
        [RouteIn("w", "three", 1), RouteIn("w", "two", 1)],
    )
    r = check(s)
    assert alloc_map(r) == {("w", "two"): 2}


def test_split_across_two_warehouses():
    s = Snapshot([NeedIn("n", 6, "normal", 1)], [WarehouseIn("a", 2), WarehouseIn("b", 3)],
                 [RouteIn("a", "n", 4), RouteIn("b", "n", 1)])
    r = check(s)
    assert alloc_map(r) == {("a", "n"): 2, ("b", "n"): 3}
    assert r.proposed.uncovered[0]["shortage"] == 1


def test_no_demand_returns_empty_plan():
    r = plan(Snapshot([], [WarehouseIn("w", 3)], []))
    assert r.status == "empty" and r.proposed.allocations == []


@pytest.mark.parametrize("seed", range(40))
def test_random_small_instances_match_enumeration(seed):
    rng = random.Random(seed)
    needs = [NeedIn(f"n{i}", rng.randint(0, 3), rng.choice(["critical", "high", "normal"]), rng.randint(0, 60))
             for i in range(rng.randint(1, 3))]
    whs = [WarehouseIn(f"w{j}", rng.randint(0, 3)) for j in range(rng.randint(1, 3))]
    routes = [RouteIn(w.id, n.id, rng.randint(0, 5)) for w in whs for n in needs if rng.random() < 0.7]
    check(Snapshot(needs, whs, routes))


def test_tiny_time_budget_still_returns_a_valid_plan():
    rng = random.Random(7)
    needs = [NeedIn(f"n{i}", rng.randint(1, 20), rng.choice(["critical", "high", "normal"]), rng.randint(0, 600))
             for i in range(60)]
    whs = [WarehouseIn(f"w{j}", rng.randint(0, 40)) for j in range(12)]
    routes = [RouteIn(w.id, n.id, rng.randint(0, 50)) for w in whs for n in needs if rng.random() < 0.5]
    s = Snapshot(needs, whs, routes, time_budget_s=0.02)
    r = plan(s)
    validate_allocations(s, r.proposed.allocations)
    assert r.status in ("optimal", "best_found", "fallback")
    assert r.proposed.objective >= r.baseline.objective or r.chosen == "baseline"
