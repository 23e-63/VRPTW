"""Single-route checks used during heuristic candidate evaluation."""

from vrptw.core.schema import Instance, Route


def route_cost(instance: Instance, route: Route) -> int:
    if not route:
        return 0
    distance = instance.distance_matrix_int
    return (
        distance[0][route[0]]
        + sum(distance[a][b] for a, b in zip(route, route[1:], strict=False))
        + distance[route[-1]][0]
    )


def route_is_feasible(instance: Instance, route: Route) -> bool:
    distance = instance.distance_matrix_int
    time = instance.depot.ready_time_int
    load = previous = 0
    for customer in route:
        node = instance.nodes[customer]
        load += node.demand
        time = max(time + distance[previous][customer], node.ready_time_int)
        if load > instance.vehicle_capacity or time > node.due_date_int:
            return False
        time += node.service_time_int
        previous = customer
    return time + distance[previous][0] <= instance.depot.due_date_int
