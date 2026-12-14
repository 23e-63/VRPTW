"""Complete directed CP-SAT model and valid relaxations for the verifier."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from math import isqrt
from typing import Any

from vrptw.core.schema import Instance


def verified_instance(inst: Instance, check) -> Instance:
    """Rebuild every distance from exact coordinates, independently of core.distance."""
    spec = inst.quantization
    scale, mode = spec.scale_factor, spec.rounding_mode
    if not spec.travel_time_equals_distance or scale <= 0:
        raise ValueError("Expected positive scale and travel time equal to distance")
    if mode not in ("round_half_up", "round", "truncate", "floor"):
        raise ValueError(f"Unsupported rounding mode {mode}")
    if inst.vehicle_capacity <= 0 or any(
        node.demand < 0 or node.service_time_int < 0 for node in inst.nodes
    ):
        raise ValueError("Expected positive capacity and nonnegative deliveries and services")
    if inst.depot.demand or inst.depot.service_time_int:
        raise ValueError("Expected zero depot demand and service")

    def exact(x):
        return int(x) if int(x) == x else Fraction(x)

    points = [(exact(node.x) * scale, exact(node.y) * scale) for node in inst.nodes]
    matrix = [[0] * len(points) for _ in points]
    for i, (x, y) in enumerate(points):
        check()
        for j in range(i):
            u, v = points[j]
            square = (x - u) ** 2 + (y - v) ** 2
            lower = isqrt(int(square))
            if mode in ("round_half_up", "round"):
                threshold = (2 * lower + 1) ** 2
                if 4 * square > threshold or (
                    4 * square == threshold and (mode == "round_half_up" or lower % 2)
                ):
                    lower += 1
            matrix[i][j] = matrix[j][i] = lower
    distances = tuple(map(tuple, matrix))
    if distances != inst.distance_matrix_int:
        raise ValueError("Input distance matrix disagrees with independently rounded coordinates")
    # CP-SAT exposes its integer objective and bound as doubles. Keep all
    # possible route costs exactly representable, including in callbacks.
    if 2 * inst.num_customers * max(map(max, matrix)) >= 2**53:
        raise ValueError("Maximum route cost outside exact binary64 integer range")
    return replace(inst, distance_matrix_int=distances)


@dataclass
class ArcModel:
    model: Any
    x: dict
    time: dict
    load: dict
    count: Any
    cost: Any
    minimum: int
    maximum: int
    early: dict
    late: dict
    shortest: list[list[int]]


def build_arcs(inst: Instance, customers, vehicles: int, check) -> ArcModel | None:
    """None means proven infeasibility. A deadline always raises separately."""
    from ortools.sat.python import cp_model

    customers = list(customers)
    ids = [0, *customers]
    index = {i: k for k, i in enumerate(ids)}
    if len(index) != len(ids) or any(i <= 0 or i > inst.num_customers for i in customers):
        raise ValueError("Invalid customer subset")
    d, nodes = inst.distance_matrix_int, inst.nodes
    capacity = inst.vehicle_capacity
    q = [node.demand for node in nodes]
    service = [node.service_time_int for node in nodes]
    start, end = inst.depot.ready_time_int, inst.depot.due_date_int
    minimum = max(1, (sum(q[i] for i in customers) + capacity - 1) // capacity)
    maximum = min(vehicles, len(customers))
    if minimum > maximum or start > end or any(q[i] > capacity for i in customers):
        return None

    # Paths may be faster than a direct arc after rounding. Allow all possible
    # intermediate stops and ignore waiting to obtain safe temporal bounds.
    shortest = [
        [c + service[i] if i != j else 0 for j, c in enumerate(row)] for i, row in enumerate(d)
    ]
    for k in ids:
        check()
        via = shortest[k]
        for i in ids:
            row = shortest[i]
            first = row[k]
            for j in ids:
                if first + via[j] < row[j]:
                    row[j] = first + via[j]
    early = {i: max(nodes[i].ready_time_int, start + shortest[0][i]) for i in ids}
    late = {i: min(nodes[i].due_date_int, end - shortest[i][0]) for i in ids}
    if any(early[i] > late[i] for i in ids):
        return None

    m = cp_model.CpModel()
    t: dict[int, Any] = {i: m.new_int_var(early[i], late[i], f"t{i}") for i in customers}
    load: dict[int, Any] = {i: m.new_int_var(q[i], capacity, f"q{i}") for i in customers}
    t[0], load[0] = start, 0
    x = {}
    for i in ids:
        check()
        for j in ids:
            transit = service[i] + d[i][j]
            if i == j or early[i] + transit > late[j] or q[i] + q[j] > capacity:
                continue
            edge = m.new_bool_var(f"x{i}_{j}")
            x[i, j] = edge
            if j:
                m.add(t[j] >= t[i] + transit).only_enforce_if(edge)
                m.add(load[j] == load[i] + q[j]).only_enforce_if(edge)
            else:
                m.add(t[i] + transit <= end).only_enforce_if(edge)
    if {i for i, _ in x} != set(ids) or {j for _, j in x} != set(ids):
        return None
    # The depot is unique, all other nodes are mandatory. The circuit enforces
    # connectivity even on zero-cost arcs with zero service or zero demand.
    m.add_multiple_circuit([(index[i], index[j], edge) for (i, j), edge in x.items()])
    count = sum(edge for (i, _), edge in x.items() if i == 0)
    m.add(count >= minimum)
    m.add(count <= maximum)
    cost = sum(d[i][j] * edge for (i, j), edge in x.items())
    m.minimize(cost)
    return ArcModel(m, x, t, load, count, cost, minimum, maximum, early, late, shortest)


def assignment_bound(arc: ArcModel, minimum: int, weights: dict) -> int | None:
    """Relax to a cycle cover with K depot copies and at most K-minimum empty trips."""
    from ortools.graph.python import linear_sum_assignment  # type: ignore[import-untyped]

    problem = linear_sum_assignment.SimpleLinearSumAssignment()
    n = len(arc.time) - 1
    depots = range(n, n + arc.maximum)
    for (i, j), weight in weights.items():
        for left in depots if not i else (i - 1,):
            for right in depots if not j else (j - 1,):
                problem.add_arc_with_cost(left, right, weight)
    for left in depots[minimum:]:
        for right in depots:
            problem.add_arc_with_cost(left, right, 0)
    status = problem.solve()
    if status == problem.INFEASIBLE:
        return None
    if status != problem.OPTIMAL:
        raise ArithmeticError(f"Linear assignment failed: {status}")
    return int(problem.optimal_cost())


def projection_weights(inst: Instance, arc: ArcModel):
    """Generate integer assignment weights for two resource relaxations.

    Put p[i] = d[0,i]. For every selected arc into customer j we have
    R[j] >= R[i] + c[i,j] for start time and cumulative delivered load.
    Multiply by p[j] and sum. Unit customer degrees and p[0] = 0 imply
    sum((p[i] - p[j]) * R[i] - p[j] * c[i,j]) >= 0 over selected arcs.
    Maximizing each summand over a valid interval for R[i] gives A[i,j].
    Thus min_assignment(M*d - lambda*A) <= M*OPT for M>0 and lambda>=0.
    """
    d, nodes = inst.distance_matrix_int, inst.nodes
    p, capacity = d[0], inst.vehicle_capacity
    span = inst.depot.due_date_int - inst.depot.ready_time_int
    yield "distance", 1, {(i, j): d[i][j] for i, j in arc.x}
    load, time = {}, {}
    for i, j in arc.x:
        delta = p[i] - p[j]
        demand = nodes[j].demand
        transit = nodes[i].service_time_int + d[i][j]
        if delta > 0:
            # i is a customer since p[0] = 0. The return arc uses q[0] = 0
            # and the depot closing time, without resetting either resource.
            q = capacity - demand
            t = min(arc.late[i], arc.late[j] - transit)
        else:
            q, t = nodes[i].demand, arc.early[i]
        load[i, j] = delta * q - p[j] * demand
        time[i, j] = delta * t - p[j] * transit
    for name, scale, factors, terms in (
        ("load", 5 * capacity, (5, 8), load),
        ("time", max(1, span), (1, 2), time),
    ):
        for factor in factors:
            yield (
                f"{name}_{factor}",
                scale,
                {(i, j): scale * d[i][j] - factor * a for (i, j), a in terms.items()},
            )


def strengthen(inst: Instance, arc: ArcModel, run) -> bool:
    """Add only globally valid constraints. False certifies infeasibility."""
    m, x = arc.model, arc.x
    d, nodes = inst.distance_matrix_int, inst.nodes
    customers = range(1, len(nodes))
    capacity = inst.vehicle_capacity
    incompatible: dict[int, set[int]] = {i: set() for i in customers}
    for i in customers:
        run.check()
        for j in range(1, i):
            if nodes[i].demand + nodes[j].demand > capacity or (
                arc.early[i] + arc.shortest[i][j] > arc.late[j]
                and arc.early[j] + arc.shortest[j][i] > arc.late[i]
            ):
                incompatible[i].add(j)
                incompatible[j].add(i)

    def clique_bound(group):
        # Any clique suffices. It is safe to underestimate its maximum size.
        clique = set()
        for i in sorted(group, key=lambda j: (-len(incompatible[j]), j)):
            if clique <= incompatible[i]:
                clique.add(i)
        return len(clique)

    span = inst.depot.due_date_int - inst.depot.ready_time_int
    service = sum(node.service_time_int for node in nodes)
    # Each active route fits into one depot horizon, waiting included.
    m.add(arc.cost + service <= span * arc.count)
    lower = max(arc.minimum, clique_bound(customers))
    bounds: dict[str, int] = {}
    while lower <= arc.maximum:
        run.check()
        run.meta["vehicle_lower_bound"] = lower
        for name, scale, weights in projection_weights(inst, arc):
            run.check()
            value = assignment_bound(arc, lower, weights)
            if value is None:
                return False
            run.check(reserve=False)
            # Integer ceiling, including when the modified cost is negative.
            bounds[name] = (value + scale - 1) // scale
            run.record_bound(bounds[name], f"assignment_{name}")
            run.meta["assignment_bound"] = max(bounds.values())
            run.meta["assignment_bounds"] = bounds
        assignment = max(bounds.values())
        if not span:
            if assignment + service > 0:
                return False
            break
        required = (assignment + service + span - 1) // span
        if required <= lower:
            break
        lower = required
    if lower > arc.maximum:
        return False
    m.add(arc.count >= lower)
    m.add(arc.cost >= assignment)

    # Every route touching S contributes an outgoing arc. With unit outdegree
    # on customers, the complementary internal-arc form is substantially sparser.
    cuts = set()
    for i in customers:
        run.check()
        nearest = sorted(customers, key=lambda j: (d[i][j], j))
        weight = 0
        for length, j in enumerate(nearest[:16], 1):
            old = weight
            weight += nodes[j].demand
            if length >= 2 and (
                length in (3, 5, 8, 12, 16) or (weight - 1) // capacity > (old - 1) // capacity
            ):
                cuts.add(tuple(sorted(nearest[:length])))
    for group in sorted(cuts):
        run.check()
        required = max(
            (sum(nodes[i].demand for i in group) + capacity - 1) // capacity,
            clique_bound(group),
        )
        internal = [x[i, j] for i in group for j in group if (i, j) in x]
        if internal and required > 1:
            m.add(sum(internal) <= len(group) - required)
            run.meta["capacity_cuts"] += 1
    return True
