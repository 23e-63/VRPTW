from dataclasses import replace

from vrptw.core.schema import Customer, Instance, QuantizationSpec
from vrptw.core.validator import validate_routes

DEPOT = Customer(0, 0, 0, 0, 0, 0, 10, 0)
CLIENT = Customer(1, 1, 3, 0, 1, 5, 5, 2)
INSTANCE = Instance("edge", 1, 1, 1, QuantizationSpec(), (DEPOT, CLIENT), ((0, 3), (3, 0)))


def test_validator_rejects_violations():
    for routes in [[], None, [[0]], [[2]], [[1, 1]], [[1], []], [[1], [1]]]:
        assert not validate_routes(INSTANCE, routes).is_feasible
    for i in (
        replace(INSTANCE, vehicle_capacity=0),
        replace(INSTANCE, nodes=(replace(DEPOT, due_date_int=9), CLIENT)),
        replace(INSTANCE, nodes=(DEPOT, replace(CLIENT, ready_time_int=0, due_date_int=2))),
    ):
        assert not validate_routes(i, [[1]]).is_feasible
    assert not validate_routes(INSTANCE, [[1]], 7).objective_matches_reported


def test_validator_accepts_tight_boundary_route():
    v = validate_routes(INSTANCE, ((1,),), 6)
    assert v.is_feasible and v.objective_matches_reported
