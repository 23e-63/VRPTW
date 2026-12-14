"""Feasibility custody only. A failed construction never proves infeasibility."""

import random

from vrptw.core.validator import validate_routes

from .generate import draw_seed
from .sources import require


def witness(inst):
    """Find a feasibility certificate without fixing start times. No objective value required."""
    if inst.scale <= 25:
        return [[i] for i in range(1, inst.scale + 1)], 1
    nodes = inst.nodes
    d = inst.distance_matrix_int

    def feasible(r):
        t = prev = load = 0
        for i in r:
            z = nodes[i]
            t = max(z.ready_time_int, t + d[prev][i])
            load += z.demand
            if t > z.due_date_int or load > inst.vehicle_capacity:
                return False
            t += z.service_time_int
            prev = i
        return t + d[prev][0] <= inst.depot.due_date_int

    ids = list(range(1, len(nodes)))
    for rep in range(24):
        if rep == 0:
            ids.sort(key=lambda i: (nodes[i].due_date_int, i))
        else:
            random.Random(int(draw_seed("CERT-v1", str(rep), "order"), 16)).shuffle(ids)
        routes = []
        for i in ids:
            best = None
            for j, r in enumerate(routes):
                for p in range(len(r) + 1):
                    a, b = r[p - 1] if p else 0, r[p] if p < len(r) else 0
                    key = (d[a][i] + d[i][b] - d[a][b], j, p)
                    if (best is None or key < best) and feasible(r[:p] + [i] + r[p:]):
                        best = key
            if best is None:
                routes.append([i])
                if len(routes) > 25:
                    break
            else:
                _, j, p = best
                routes[j].insert(p, i)
        if validate_routes(inst, routes).is_feasible:
            return routes, rep + 1
    return None, 24


def cover(inst):
    """Limited certificate search only. No inference from failure."""
    from ortools.sat.python import cp_model

    pool = {}
    nodes = inst.nodes
    d = inst.distance_matrix_int
    n = inst.scale

    def extend(r, when, load, mask):
        i = r[-1] if r else 0
        if len(pool) >= 60000:
            return
        if r and when + d[i][0] <= inst.depot.due_date_int:
            pool.setdefault(mask, r)
        if len(r) >= 6 or len(pool) >= 60000:
            return
        for j in range(1, n + 1):
            if mask & (1 << j):
                continue
            z = nodes[j]
            t = max(when + d[i][j], z.ready_time_int)
            if t <= z.due_date_int and load + z.demand <= inst.vehicle_capacity:
                extend(r + (j,), t + z.service_time_int, load + z.demand, mask | (1 << j))

    extend((), 0, 0, 0)
    m = cp_model.CpModel()
    cols = list(pool.values())
    x = [m.new_bool_var("") for _ in cols]
    by_node = [[] for i in range(n + 1)]
    for v, r in zip(x, cols, strict=True):
        for j in r:
            by_node[j].append(v)
    for line in by_node[1:]:
        m.add_exactly_one(line)
    m.add(sum(x) <= 25)
    s = cp_model.CpSolver()
    s.parameters.num_search_workers = 1
    s.parameters.random_seed = 81
    s.parameters.max_time_in_seconds = 5
    if s.solve(m) in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        routes = [list(r) for v, r in zip(x, cols, strict=True) if s.value(v)]
        require(validate_routes(inst, routes).is_feasible, "Invalid restricted cover")
        return routes
    return None


def certify(x):
    routes, attempts = witness(x)
    method = "singleton" if x.scale <= 25 else "insertion"
    if routes is None:
        method = "restricted_cover"
        routes = cover(x)
    if routes is None:
        from ortools.sat.python import cp_model

        from vrptw.solvers.exact.cp_sat import extract, model_for

        method = "satisfaction"
        model = model_for(x, list(range(1, x.scale + 1)), x.max_vehicles)
        require(model is not None, "No full graph. Independent verification required")
        m, arcs, _, _ = model
        m.clear_objective()
        cp = cp_model.CpSolver()
        cp.parameters.num_search_workers = 1
        cp.parameters.random_seed = 831
        cp.parameters.max_time_in_seconds = 300
        status = cp.solve(m)
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            raise ValueError(f"Hold {x.instance_id}: {status}. No automatic redraw.")
        routes = extract(arcs, cp)
    require(validate_routes(x, routes).is_feasible, "Invalid feasibility certificate")
    return dict(instance_id=x.instance_id, method=method, attempts=attempts, routes=routes)
