"""Independent CP-SAT arc verifier. No DP results, bounds or hints are consumed."""

from __future__ import annotations

from math import ceil
from time import perf_counter
from typing import Any

from vrptw.core.schema import Instance, SolveResult, SolveStatus, StopReason
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .common import Incumbent, clusters


def model_for(inst, customers, vehicles):
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    d = inst.distance_matrix_int
    nodes = inst.nodes
    Q = inst.vehicle_capacity
    a, b, s, q = zip(
        *[(c.ready_time_int, c.due_date_int, c.service_time_int, c.demand) for c in nodes],
        strict=True,
    )
    t = {j: m.new_int_var(a[j], b[j], f"t{j}") for j in customers}
    load = {j: m.new_int_var(q[j], Q, f"q{j}") for j in customers}
    t[0] = a[0]
    load[0] = 0
    x = {}
    # Remap subset indices to a dense graph for the single-route warm starts.
    ids = [0, *customers]
    index = {i: k for k, i in enumerate(ids)}
    for i in ids:
        for j in ids:
            service = s[i] if i else 0
            if i == j or a[i] + service + d[i][j] > b[j] or q[i] + q[j] > Q:
                continue
            arc = m.new_bool_var(f"x{i}_{j}")
            x[i, j] = arc
            if j:
                m.add(t[j] >= t[i] + service + d[i][j]).only_enforce_if(arc)
                m.add(load[j] == load[i] + q[j]).only_enforce_if(arc)
            else:
                m.add(t[i] + service + d[i][0] <= b[0]).only_enforce_if(arc)
    if {i for i, j in x} != set(ids) or {j for i, j in x} != set(ids):
        return None
    m.add_multiple_circuit([(index[i], index[j], v) for (i, j), v in x.items()])
    count = sum(v for (i, j), v in x.items() if not i)
    m.add(count >= ceil(sum(q[i] for i in customers) / Q))
    m.add(count <= vehicles)
    m.minimize(sum(d[i][j] * v for (i, j), v in x.items()))
    return m, x, t, load


def extract(x, solution):
    selected = [(i, j) for (i, j), v in x.items() if solution.value(v)]
    succ = {i: j for i, j in selected if i}
    routes = []
    for i, j in selected:
        if i:
            continue
        route = []
        while j:
            route.append(j)
            j = succ.pop(j)
        routes.append(route)
    if succ:
        raise RuntimeError("Disconnected circuit")
    return routes


def warm_start(inst, groups, deadline, seed):
    from ortools.sat.python import cp_model

    if len(groups) > inst.max_vehicles:
        return None
    routes = []
    for group in groups:
        if sum(inst.nodes[i].demand for i in group) > inst.vehicle_capacity:
            return None
        built = model_for(inst, group, 1)
        if built is None or perf_counter() >= deadline:
            return None
        m, x, _, _ = built
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = seed
        solver.parameters.max_time_in_seconds = min(0.5, max(0, deadline - perf_counter()))
        if solver.solve(m) not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            return None
        routes.extend(extract(x, solver))
    return improve(inst, routes, deadline)


def improve(inst, routes, deadline):
    d = inst.distance_matrix_int
    Q = inst.vehicle_capacity
    H = inst.depot.due_date_int
    req = [(c.ready_time_int, c.due_date_int, c.service_time_int, c.demand) for c in inst.nodes]

    def cost(route):
        if not route:
            return float("inf")
        last = dist = q = 0
        t = inst.depot.ready_time_int
        for i in route:
            a, b, s, w = req[i]
            q += w
            dist += d[last][i]
            t = max(t + d[last][i], a)
            if t > b or q > Q:
                return float("inf")
            t += s
            last = i
        if t + d[last][0] > H:
            return float("inf")
        return dist + d[last][0]

    costs = list(map(cost, routes))

    while perf_counter() < deadline:
        best = 0
        change = None
        for i, route in enumerate(routes):
            for u, node in enumerate(route):
                shorter = route[:u] + route[u + 1 :]
                for v in range(len(route)):
                    r = shorter[:v] + [node] + shorter[v:]
                    delta = cost(r) - costs[i]
                    if delta < best:
                        best, change = delta, {i: r}
                # Moving one customer can make a shorter 2-opt ordering feasible.
                if perf_counter() >= deadline:
                    return sum(costs), routes
                c = cost(shorter)
                if shorter:
                    for left in range(len(shorter)):
                        for right in range(left + 2, len(shorter) + 1):
                            alt = shorter[:left] + shorter[left:right][::-1] + shorter[right:]
                            score = cost(alt)
                            if score < c:
                                c, shorter = score, alt
                if c == float("inf"):
                    continue
                for j, other in enumerate(routes):
                    if i == j:
                        continue
                    for v in range(len(other) + 1):
                        r = other[:v] + [node] + other[v:]
                        delta = c + cost(r) - costs[i] - costs[j]
                        if delta < best:
                            best, change = delta, {i: shorter, j: r}
        if not change:
            break
        for j, r in change.items():
            routes[j] = r
            costs[j] = cost(r)
    return sum(costs), routes


def hint(inst, m, x, t, load, solution):
    seed, routes = solution
    d = inst.distance_matrix_int
    req = [(c.ready_time_int, c.due_date_int, c.service_time_int, c.demand) for c in inst.nodes]
    selected = set()
    for route in routes:
        prev = load_now = 0
        tm = inst.depot.ready_time_int
        for i in route:
            a, b, s, w = req[i]
            tm = max(tm + d[prev][i], a)
            load_now += w
            m.add_hint(t[i], tm)
            m.add_hint(load[i], load_now)
            selected.add((prev, i))
            tm += s
            prev = i
        selected.add((prev, 0))
    if not selected.issubset(x):
        raise ValueError("Warm start uses a forbidden arc")
    for edge, v in x.items():
        m.add_hint(v, int(edge in selected))
    m.add(sum(d[i][j] * v for (i, j), v in x.items()) <= seed)
    return seed


def capacity_cuts(inst, m, x, groups):
    n = inst.num_customers
    d = inst.distance_matrix_int
    Q = inst.vehicle_capacity
    subsets = set()
    for k in range(1, 1 << len(groups)) if len(groups) <= 10 else ():
        if k.bit_count() <= 3 or k.bit_count() >= 8:
            subsets.add(frozenset(i for j, g in enumerate(groups) if k >> j & 1 for i in g))
    customers = range(1, n + 1)
    for i in customers:
        near = sorted(customers, key=lambda j: d[i][j])
        weight = 0
        for length, node in enumerate(near, 1):
            w = inst.nodes[node].demand
            weight += w
            if length in (3, 5, 7, 9, 11, 13) or (
                length <= 48 and (weight - 1) // Q > (weight - w - 1) // Q and length > 1
            ):
                subsets.add(frozenset(near[:length]))
    for g in groups:
        for i in g:
            subsets.add(frozenset(g) - {i})
        for i in customers:
            if i not in g and min(d[i][j] for j in g) <= 15:
                subsets.add(frozenset(g) | {i})
    subsets.discard(frozenset())
    outgoing = [[] for _ in range(n + 1)]
    for (i, j), v in x.items():
        outgoing[i].append((j, v))
    for sub in sorted(subsets, key=lambda g: (len(g), sorted(g))):
        m.add(
            sum(v for i in sub for j, v in outgoing[i] if j not in sub)
            >= ceil(sum(inst.nodes[i].demand for i in sub) / Q)
        )
    return len(subsets)


@register_solver("exact_cpsat")
class CPSATSolver:
    algorithm_name = "exact_cpsat"

    def prepare(self, inst: Instance) -> None:
        from ortools.sat.python import cp_model

        _ = cp_model.CpSolver

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        from ortools.sat.python import cp_model

        start = perf_counter() if start_time is None else start_time
        deadline = start + budget_sec
        inc = Incumbent(instance, start, trace_callback)
        meta: dict[str, Any] = {}
        n = instance.num_customers
        if config.get("num_search_workers", 1) < 1:
            raise ValueError("Expected a positive worker count")
        if not n:
            raise ValueError("Empty instance")
        if config.get("relative_gap_limit", 0) or config.get("absolute_gap_limit", 0):
            raise ValueError("Exact verification requires zero gap")

        def result(
            status: SolveStatus, reason: StopReason, bound: int | None = None
        ) -> SolveResult:
            return SolveResult(
                self.algorithm_name,
                "verification",
                status,
                reason,
                inc.routes,
                inc.value,
                inc.value / inc.factor if inc.value is not None else None,
                len(inc.routes) if inc.routes else None,
                perf_counter() - start,
                bound,
                bound / inc.factor if bound is not None else None,
                metadata=meta,
            )

        if perf_counter() >= deadline:
            return result(SolveStatus.UNKNOWN, StopReason.TIME_LIMIT)
        if instance.max_vehicles <= 0 or any(
            c.demand > instance.vehicle_capacity for c in instance.nodes
        ):
            return result(SolveStatus.INFEASIBLE, StopReason.PROVEN_INFEASIBLE)
        built = model_for(instance, list(range(1, n + 1)), instance.max_vehicles)
        if built is None:
            return result(SolveStatus.INFEASIBLE, StopReason.PROVEN_INFEASIBLE)
        m, x, t, load = built
        enhanced = config.get("enhanced", True) and n >= 50
        if enhanced:
            groups = clusters(instance)
            warm = warm_start(instance, groups, deadline, seed)
            if warm:
                # A relocation changes the customer sets. Re-optimize their order
                # once before giving the full, unrestricted model its hint.
                if {frozenset(g) for g in warm[1]} != {frozenset(g) for g in groups}:
                    refined = warm_start(instance, warm[1], deadline, seed)
                    if refined and refined[0] < warm[0]:
                        warm = refined
                meta["hint_distance"] = hint(instance, m, x, t, load, warm)
                inc.update(*warm)
            if perf_counter() < deadline:
                meta["capacity_cuts"] = capacity_cuts(instance, m, x, groups)
        err = m.validate()
        if err:
            raise ValueError(err)
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = int(config.get("num_search_workers", 1))
        solver.parameters.random_seed = seed
        if enhanced:
            solver.parameters.linearization_level = 2
        solver.parameters.relative_gap_limit = 0
        solver.parameters.absolute_gap_limit = 0

        class Events(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                inc.update(round(self.objective_value), extract(x, self))

        solver.parameters.max_time_in_seconds = max(0, deadline - perf_counter())
        status = solver.solve(m, Events())
        if status == cp_model.INFEASIBLE:
            if inc.routes:
                raise RuntimeError("Inconsistent CP-SAT infeasibility")
            return result(SolveStatus.INFEASIBLE, StopReason.PROVEN_INFEASIBLE)
        if status == cp_model.MODEL_INVALID:
            raise ValueError("Invalid CP model")
        if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            inc.update(round(solver.objective_value), extract(x, solver))
        bound = round(solver.best_objective_bound)
        if status == cp_model.OPTIMAL and inc.value == bound:
            return result(SolveStatus.OPTIMAL, StopReason.PROVEN_OPTIMAL, bound)
        return result(
            SolveStatus.FEASIBLE if inc.routes else SolveStatus.UNKNOWN,
            StopReason.TIME_LIMIT,
            bound,
        )
