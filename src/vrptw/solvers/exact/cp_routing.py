"""Private RoutingModel heuristic. Only complete, replayed solutions become hints."""

from __future__ import annotations

from weakref import proxy

from vrptw.core.schema import Instance

from .cp_arc import ArcModel


def routing_hint(inst: Instance, seed: int, run) -> None:
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2  # type: ignore[import-untyped]

    cutoff = min(run.search_until, run.elapsed() + run.config["routing_hint_seconds"])
    if run.elapsed() >= cutoff:
        return
    n = inst.num_customers
    vehicles = min(n, inst.max_vehicles)
    d, nodes = inst.distance_matrix_int, inst.nodes
    start = inst.depot.ready_time_int
    span = inst.depot.due_date_int - start
    manager = pywrapcp.RoutingIndexManager(n + 1, vehicles, 0)
    # Do not let the native model's solution callback keep the model alive.
    model = pywrapcp.RoutingModel(manager)
    routing = proxy(model)
    routing.solver().ReSeed(seed)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(list(d)))
    transit = [[v + node.service_time_int for v in row] for node, row in zip(nodes, d, strict=True)]
    # Shift the time axis so departures are fixed at the depot opening. Slack
    # is waiting, and the horizon also applies at every terminal depot copy.
    routing.AddDimension(routing.RegisterTransitMatrix(transit), span, span, True, "time")
    time = routing.GetDimensionOrDie("time")
    demands = routing.RegisterUnaryTransitVector([node.demand for node in nodes])
    routing.AddDimension(demands, 0, inst.vehicle_capacity, True, "load")
    # Permit repairs through incomplete tours *only* in this heuristic. Even
    # one dropped visit costs more than any complete set of routes.
    penalty = (n + vehicles) * max(map(max, d)) + 1
    for i, node in enumerate(nodes[1:], 1):
        a, b = max(0, node.ready_time_int - start), min(span, node.due_date_int - start)
        if a > b:
            return
        index = manager.NodeToIndex(i)
        time.CumulVar(index).SetRange(a, b)
        routing.AddDisjunction([index], penalty)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.fallback_to_cp_sat_size_threshold = 0
    params.sat_parameters.num_workers = 1
    params.sat_parameters.random_seed = seed
    params.solution_limit = 16 * n
    millis = int(1000 * (cutoff - run.elapsed()))
    if millis < 1:
        return
    params.time_limit.FromMilliseconds(millis)
    run.meta["routing_limit_ms"] = millis
    run.meta["routing_parameters"] = {
        "first_solution_strategy": routing_enums_pb2.FirstSolutionStrategy.Value.Name(
            params.first_solution_strategy
        ),
        "local_search_metaheuristic": routing_enums_pb2.LocalSearchMetaheuristic.Value.Name(
            params.local_search_metaheuristic
        ),
        "solution_limit": params.solution_limit,
        "omission_penalty": penalty,
        "num_workers": params.sat_parameters.num_workers,
        "seed": seed,
    }

    def offer(cost, value):
        if run.elapsed() >= run.budget:
            return
        if cost >= penalty or (run.value is not None and cost >= run.value):
            return
        routes = []
        for k in range(vehicles):
            index = routing.Start(k)
            route = []
            while not routing.IsEnd(index):
                index = value(routing.NextVar(index))
                if not routing.IsEnd(index):
                    route.append(manager.IndexToNode(index))
            if route:
                routes.append(route)
        run.offer(routes, cost, "routing")

    def on_solution():
        offer(routing.CostVar().Value(), lambda var: var.Value())
        if run.elapsed() >= cutoff:
            routing.solver().FinishCurrentSearch()

    model.AddAtSolutionCallback(on_solution)
    result = model.SolveWithParameters(params)
    run.meta["routing_status"] = routing_enums_pb2.RoutingSearchStatus.Value.Name(model.status())
    if result and run.elapsed() < run.budget:
        offer(result.ObjectiveValue(), result.Value)


def apply_hint(inst: Instance, arc: ArcModel, routes) -> None:
    """Give CP-SAT a complete hint without restricting the feasible region."""
    selected = set()
    for route in routes:
        previous = load = 0
        t = inst.depot.ready_time_int
        for i in route:
            node = inst.nodes[i]
            t = max(t + inst.distance_matrix_int[previous][i], node.ready_time_int)
            load += node.demand
            arc.model.add_hint(arc.time[i], t)
            arc.model.add_hint(arc.load[i], load)
            selected.add((previous, i))
            t += node.service_time_int
            previous = i
        selected.add((previous, 0))
    if not selected.issubset(arc.x):
        raise RuntimeError("A verified hint uses an arc missing from the CP model")
    for edge, literal in arc.x.items():
        arc.model.add_hint(literal, int(edge in selected))
