"""Independent integer arc verifier. No main-solver solutions or bounds are used."""

from __future__ import annotations

from math import floor, isfinite
from time import perf_counter
from typing import Any

from vrptw.core.schema import Instance, SolveResult, SolveStatus, StopReason, TracePoint
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .cp_arc import build_arcs, strengthen, verified_instance
from .cp_routing import apply_hint, routing_hint


def model_for(inst, customers, vehicles):
    """Build a full model on any subset, preserving the original node IDs."""

    def unrestricted():
        return None

    verified = verified_instance(inst, unrestricted)
    arc = build_arcs(verified, customers, vehicles, unrestricted)
    return None if arc is None else (arc.model, arc.x, arc.time, arc.load)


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


def _configuration(config, budget, n):
    for name in ("num_search_workers", "num_workers", "num_threads"):
        workers = config.get(name, 1)
        if type(workers) is not int or workers != 1:
            raise ValueError("Exact verification requires exactly one worker")
    if config.get("relative_gap_limit", 0) != 0 or config.get("absolute_gap_limit", 0) != 0:
        raise ValueError("Exact verification requires zero gap")
    enhanced = config.get("enhanced", True)
    if type(enhanced) is not bool:
        raise ValueError("enhanced must be a boolean")
    hint = config.get("routing_hint_seconds", min(0.05 * budget, max(0.02, 0.0005 * n * n)))
    # Native LP and presolve passes only check the clock periodically.
    margin = config.get("deadline_margin_sec", min(0.1 * budget, max(0.01, 0.000075 * n * n)))
    if any(not isfinite(v) or v < 0 for v in (budget, hint, margin)):
        raise ValueError("Time limits must be finite and nonnegative")
    return {
        "num_search_workers": 1,
        "relative_gap_limit": 0.0,
        "absolute_gap_limit": 0.0,
        "enhanced": enhanced,
        "linearization_level": 2 if enhanced else 1,
        "routing_hint_seconds": hint if enhanced else 0.0,
        "deadline_margin_sec": margin,
    }


class _Deadline(Exception):
    """Only the verifier clock can signal an expired budget."""


class _Run:
    """One monotonic time origin for construction, both searches and callbacks."""

    def __init__(self, inst, start, budget, config, callback):
        self.inst = inst
        self.start = start
        self.budget = budget
        self.config = config
        self.search_until = budget - config["deadline_margin_sec"]
        self.callback = callback
        self.value = self.routes = self.bound = None
        self.last_mark = 0.0
        self.meta = {
            "config": config,
            "timings": {},
            "routing_status": "NOT_RUN",
            "hint_distance": None,
            "capacity_cuts": 0,
            "assignment_bound": None,
            "native_status": "NOT_RUN",
            "native_in_time": False,
            "native_response_stats": None,
            "native_parameters": None,
            "bound_source": None,
            "bound_elapsed_sec": None,
            "first_feasible_sec": None,
            "improvements": 0,
        }

    def elapsed(self):
        return perf_counter() - self.start

    def mark(self, name):
        now = self.elapsed()
        self.meta["timings"][name] = now - self.last_mark
        self.last_mark = now

    def check(self, *, reserve=True):
        if self.elapsed() >= (self.search_until if reserve else self.budget):
            raise _Deadline

    def record_bound(self, bound, source):
        when = self.elapsed()
        if when >= self.budget:
            return
        if not isfinite(bound):
            raise ArithmeticError("Nonfinite CP lower bound")
        # A nonintegral bound on an integer minimization objective is rounded
        # conservatively. Never promote a floating bound to a proof by rounding.
        lower = floor(bound)
        if self.value is not None and lower > self.value:
            raise RuntimeError("Verifier lower bound exceeds a replayed solution")
        if (
            self.bound is None
            or lower > self.bound
            or (lower == self.bound and source == "cp_sat_optimal")
        ):
            self.bound = lower
            self.meta["bound_source"] = source
            self.meta["bound_elapsed_sec"] = when

    def offer(self, routes, reported, source):
        """Replay routes before accepting a solution, including heuristic callbacks."""
        if self.elapsed() >= self.budget or (self.value is not None and reported >= self.value):
            return
        inst = self.inst
        visited = set()
        cost = 0
        if not routes or len(routes) > inst.max_vehicles:
            raise RuntimeError("Invalid verifier fleet")
        for route in routes:
            if not route:
                raise RuntimeError("Empty route")
            previous = load = 0
            t = inst.depot.ready_time_int
            for i in route:
                if not 1 <= i <= inst.num_customers or i in visited:
                    raise RuntimeError("Invalid or repeated customer")
                visited.add(i)
                node = inst.nodes[i]
                load += node.demand
                d = inst.distance_matrix_int[previous][i]
                t = max(t + d, node.ready_time_int)
                if t > node.due_date_int or load > inst.vehicle_capacity:
                    raise RuntimeError("Infeasible verifier visit")
                cost += d
                t += node.service_time_int
                previous = i
            back = inst.distance_matrix_int[previous][0]
            if t + back > inst.depot.due_date_int:
                raise RuntimeError("Late depot return")
            cost += back
        if len(visited) != inst.num_customers or cost != reported:
            raise RuntimeError("Inconsistent verifier coverage or objective")
        if self.bound is not None and cost < self.bound:
            raise RuntimeError("Replayed solution beats a recorded lower bound")
        when = self.elapsed()
        if when >= self.budget:
            return
        if self.value is None:
            self.meta["first_feasible_sec"] = when
            self.meta["first_source"] = source
            event = "first_feasible"
        else:
            self.meta["improvements"] += 1
            event = "improvement"
        self.meta["best_source"] = source
        self.routes, self.value = routes, cost
        if self.callback:
            self.callback(
                TracePoint(
                    when,
                    self.meta["improvements"] + 1,
                    cost,
                    cost / inst.quantization.scale_factor,
                    len(routes),
                    tuple(map(tuple, routes)),
                    event,
                )
            )

    def finish(self, proof=None) -> SolveResult:
        elapsed = self.elapsed()
        self.meta["overrun_sec"] = max(0.0, elapsed - self.budget)
        if elapsed >= self.budget:
            proof = None
        if proof == SolveStatus.INFEASIBLE:
            if self.routes:
                raise RuntimeError("Infeasibility contradicts a replayed solution")
            self.bound = None
            self.meta["bound_source"] = None
            self.meta["bound_elapsed_sec"] = None
            reason = StopReason.PROVEN_INFEASIBLE
        elif proof == SolveStatus.OPTIMAL:
            if self.value is None or self.bound != self.value:
                raise RuntimeError("Inconsistent optimality certificate")
            reason = StopReason.PROVEN_OPTIMAL
        else:
            reason = StopReason.TIME_LIMIT
        factor = self.inst.quantization.scale_factor
        return SolveResult(
            "exact_cpsat",
            "verification",
            proof or (SolveStatus.FEASIBLE if self.routes else SolveStatus.UNKNOWN),
            reason,
            self.routes,
            self.value,
            self.value / factor if self.value is not None else None,
            len(self.routes) if self.routes else None,
            elapsed,
            self.bound,
            self.bound / factor if self.bound is not None else None,
            metadata=self.meta,
        )


def _solve_native(run: _Run, arc, seed) -> SolveResult:
    from ortools.sat.python import cp_model

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.linearization_level = run.config["linearization_level"]
    solver.parameters.relative_gap_limit = 0.0
    solver.parameters.absolute_gap_limit = 0.0

    class Solutions(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            if run.elapsed() >= run.budget:
                self.stop_search()
                return
            if run.value is None or self.objective_value < run.value:
                run.offer(extract(arc.x, self), self.objective_value, "cp_sat_callback")
            if run.elapsed() >= run.budget:
                self.stop_search()

    def on_bound(value):
        run.record_bound(value, "cp_sat_callback")

    solver.best_bound_callback = on_bound
    remaining = run.search_until - run.elapsed()
    if remaining <= 0:
        raise _Deadline
    solver.parameters.max_time_in_seconds = remaining
    status = solver.solve(arc.model, Solutions())
    returned = run.elapsed()
    run.meta.update(
        native_status=status.name,
        native_in_time=returned < run.budget,
        native_return_sec=returned,
        native_response_stats=solver.response_stats(),
        native_parameters=str(solver.parameters),
    )
    run.mark("cp_sat")
    if status == cp_model.MODEL_INVALID:
        raise ValueError(f"Invalid CP model: {solver.solution_info()}")
    # Keep a late response for diagnostics only. Do not extract a late route,
    # use its final bound, or turn a timed-out run into an optimality proof.
    if run.elapsed() >= run.budget:
        return run.finish()
    if status == cp_model.INFEASIBLE:
        run.meta["infeasibility_source"] = "cp_sat_response"
        return run.finish(SolveStatus.INFEASIBLE)
    if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        run.offer(extract(arc.x, solver), solver.objective_value, "cp_sat_response")
    if run.elapsed() >= run.budget:
        return run.finish()
    bound = solver.best_objective_bound
    if status == cp_model.OPTIMAL:
        if run.value is None or bound != solver.objective_value or bound != run.value:
            raise RuntimeError("CP-SAT optimal status without matching exact primal and dual")
        run.record_bound(bound, "cp_sat_optimal")
        return run.finish(SolveStatus.OPTIMAL)
    run.record_bound(bound, "cp_sat_response")
    return run.finish()


@register_solver("exact_cpsat")
class CPSATSolver:
    algorithm_name = "exact_cpsat"

    def prepare(self, inst: Instance) -> None:
        # Imports only. All instance-specific work belongs to solve().
        from ortools.constraint_solver import pywrapcp  # type: ignore[import-untyped]
        from ortools.graph.python import linear_sum_assignment  # type: ignore[import-untyped]
        from ortools.sat.python import cp_model

        _ = cp_model, pywrapcp, linear_sum_assignment

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        start = perf_counter() if start_time is None else start_time
        n = instance.num_customers
        if n <= 0:
            raise ValueError("Empty instance")
        settings = _configuration(config, budget_sec, n)
        run = _Run(instance, start, budget_sec, settings, trace_callback)
        run.meta["seed"] = seed
        try:
            run.check()
            inst = verified_instance(instance, run.check)
            run.inst = inst
            run.mark("distance_check")
            run.check()
            run.record_bound(0, "nonnegative_distance")
            if (
                inst.max_vehicles <= 0
                or inst.depot.ready_time_int > inst.depot.due_date_int
                or any(c.demand > inst.vehicle_capacity for c in inst.nodes)
                or sum(c.demand for c in inst.nodes) > inst.vehicle_capacity * inst.max_vehicles
            ):
                run.meta["infeasibility_source"] = "input"
                return run.finish(SolveStatus.INFEASIBLE)
            if settings["routing_hint_seconds"]:
                routing_hint(inst, seed, run)
                run.meta["hint_distance"] = run.value
            run.mark("routing")
            run.check()
            arc = build_arcs(inst, range(1, n + 1), inst.max_vehicles, run.check)
            run.mark("arc_model")
            if arc is None:
                run.meta["infeasibility_source"] = "arc_model"
                return run.finish(SolveStatus.INFEASIBLE)
            run.meta["arc_count"] = len(arc.x)
            if settings["enhanced"] and not strengthen(inst, arc, run):
                run.meta["infeasibility_source"] = "assignment_or_fleet"
                return run.finish(SolveStatus.INFEASIBLE)
            if run.routes:
                apply_hint(inst, arc, run.routes)
            run.check()
            error = arc.model.validate()
            if error:
                raise ValueError(error)
            run.mark("strengthen_and_validate")
            return _solve_native(run, arc, seed)
        except _Deadline:
            run.mark("interrupted_stage")
            return run.finish()
