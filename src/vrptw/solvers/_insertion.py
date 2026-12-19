"""Shared insertion feasibility and incremental distance for constructive solvers."""

from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter

from vrptw.core.schema import Instance, Route

Insertion = tuple[int, int, int]  # distance increase, route index, insertion position


def check_deadline(deadline: float) -> None:
    if perf_counter() >= deadline:
        raise TimeoutError("Insertion/search budget exhausted")


@dataclass
class _Schedule:
    customers: tuple[int, ...]
    load: int
    distance: int
    departures: list[int | None]
    latest_starts: list[int | None]

    @classmethod
    def build(cls, instance: Instance, route: Sequence[int]) -> "_Schedule":
        nodes, distances = instance.nodes, instance.distance_matrix_int
        path = (0, *route, 0)
        distance = 0
        departures: list[int | None] = [instance.depot.ready_time_int]
        for before, after in zip(path, path[1:], strict=False):
            travel = distances[before][after]
            distance += travel
            departure = departures[-1]
            next_departure = None
            if departure is not None:
                node = nodes[after]
                start = departure + travel
                if after:
                    start = max(start, node.ready_time_int)
                if start <= node.due_date_int:
                    next_departure = start + node.service_time_int
            departures.append(next_departure)

        latest_starts: list[int | None] = [instance.depot.due_date_int]
        for before, after in zip(reversed(route), reversed(path[2:]), strict=True):
            latest = latest_starts[-1]
            node = nodes[before]
            latest_start = None
            if latest is not None:
                candidate = min(
                    node.due_date_int, latest - distances[before][after] - node.service_time_int
                )
                if candidate >= node.ready_time_int:
                    latest_start = candidate
            latest_starts.append(latest_start)
        latest_starts.reverse()
        return cls(
            tuple(route), sum(nodes[i].demand for i in route), distance, departures, latest_starts
        )


class InsertionPlan:
    """Cache earliest prefix departures and latest feasible suffix starts."""

    def __init__(self, instance: Instance, routes: Sequence[Sequence[int]] = ()) -> None:
        self.instance = instance
        self.schedules = [_Schedule.build(instance, route) for route in routes]
        self.empty = _Schedule.build(instance, ())

    def best_insertion(self, customer: int) -> tuple[int, Insertion | None]:
        instance = self.instance
        node = instance.nodes[customer]
        distances = instance.distance_matrix_int
        routes = self.schedules
        if len(routes) < instance.max_vehicles:
            routes = [*routes, self.empty]
        count = 0
        best = None
        for index, schedule in enumerate(routes):
            if schedule.load + node.demand > instance.vehicle_capacity:
                continue
            path = (0, *schedule.customers, 0)
            for position, (before, after) in enumerate(zip(path, path[1:], strict=False)):
                departure = schedule.departures[position]
                latest = schedule.latest_starts[position]
                if departure is None or latest is None:
                    continue
                start = max(node.ready_time_int, departure + distances[before][customer])
                if (
                    start > node.due_date_int
                    or start + node.service_time_int + distances[customer][after] > latest
                ):
                    continue
                count += 1
                extra = distances[before][customer] + distances[customer][after]
                choice = (extra - distances[before][after], index, position)
                if best is None or choice < best:
                    best = choice
        return count, best

    def insert(self, customer: int, choice: Insertion) -> None:
        _, index, position = choice
        if index == len(self.schedules):
            self.schedules.append(_Schedule.build(self.instance, (customer,)))
        else:
            route = self.schedules[index].customers
            updated = (*route[:position], customer, *route[position:])
            self.schedules[index] = _Schedule.build(self.instance, updated)

    def feasible(self) -> bool:
        return len(self.schedules) <= self.instance.max_vehicles and all(
            schedule.departures[-1] is not None and schedule.load <= self.instance.vehicle_capacity
            for schedule in self.schedules
        )

    def result(self) -> tuple[list[Route], int]:
        return (
            [list(schedule.customers) for schedule in self.schedules],
            sum(schedule.distance for schedule in self.schedules),
        )
