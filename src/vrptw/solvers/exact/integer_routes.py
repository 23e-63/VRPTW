"""Exact integer route solver. LP prices and restricted MIPs are proposals only."""

from __future__ import annotations

from dataclasses import asdict
from math import isfinite
from time import perf_counter
from typing import Any

from vrptw.core.schema import Instance, SolveResult, SolveStatus, StopReason, TracePoint
from vrptw.solvers.base import TraceCallback
from vrptw.solvers.registry import register_solver

from .certificates import Certificate, compressed, departure_bound, fleet
from .master import Master, restricted_incumbent, walk_prices
from .oracle import Oracle, check_domain, cover_search, load_native, refine
from .primal import seed_columns

DEFAULTS = {
    "max_triples": 140,
    "pricing_fraction": 0.40,
    "enumeration_words": 8_000_000,
    "max_lp_columns": 25000,
    "memo_limit": 600000,
    "time_margin_sec": 0.2,
    "long_horizon": 300,
    "refine_short": 16000,
    "refine_long": 140000,
    "walk_fraction": 0.15,
}


def settings(config):
    if config.keys() - DEFAULTS.keys():
        raise ValueError("Unknown integer-route options")
    args = DEFAULTS | config
    for field, lo, hi in (
        ("max_triples", 0, 1000),
        ("enumeration_words", 1, 16_000_000),
        ("max_lp_columns", 1, 100_000),
        ("memo_limit", 600000, 600000),
        ("refine_short", 0, 1_000_000),
        ("refine_long", 0, 1_000_000),
        ("long_horizon", 0, 4096),
    ):
        if type(args[field]) is not int or not lo <= args[field] <= hi:
            raise ValueError(f"Invalid {field}")
    if not (
        0 <= args["walk_fraction"] < args["pricing_fraction"] < 1
        and 0 <= args["time_margin_sec"] <= 1
    ):
        raise ValueError("Invalid fractional time or safety margin")
    return args


class _Limit(Exception):
    pass


class _Run:
    def __init__(self, x, budget, seed, config, callback, start):
        self.x = x
        self.n = x.num_customers
        self.seed = seed
        self.config = settings(config)
        self.callback = callback
        self.start = start
        self.budget = budget
        self.stop = start + budget
        self.deadline = self.stop - min(0.01 * budget, self.config["time_margin_sec"])
        self.upper = None
        self.routes = None
        self.lower = None
        self.certificate = None
        self.infeasible = False
        self.calls = self.steps = 0
        self.stats = {
            "config": self.config,
            "stages": [],
            "lower_history": [],
            "first_feasible_sec": None,
            "priced_states": 0,
            "first_source": None,
        }
        self.stage = "construction"

    def check(self):
        if perf_counter() >= self.stop:
            raise TimeoutError

    def improve(self, value, routes):
        if self.upper is not None and value >= self.upper:
            return
        if self.lower is not None and value < self.lower:
            raise ArithmeticError("Primal proposal below a proven lower bound")
        self.check()
        when = perf_counter() - self.start
        if when >= self.budget:
            raise TimeoutError
        self.upper = value
        self.routes = [list(r) for r in routes]
        self.steps += 1
        if self.steps == 1:
            self.stats["first_feasible_sec"] = when
            self.stats["first_source"] = self.stage
        if self.callback:
            self.callback(
                TracePoint(
                    when,
                    self.steps,
                    value,
                    value / self.x.quantization.scale_factor,
                    len(routes),
                    tuple(map(tuple, routes)),
                    "first_feasible" if self.steps == 1 else "improvement",
                )
            )

    def prove(self, value, certificate):
        self.check()
        if self.upper is not None and value > self.upper:
            raise ArithmeticError("Inconsistent proof")
        if self.lower is None or value > self.lower:
            self.certificate = certificate
            self.lower = value
            self.stats["lower_history"].append((perf_counter() - self.start, value, self.stage))

    def closed(self):
        return self.infeasible or self.upper is not None and self.upper == self.lower

    def price(self, oracle, master, end):
        """Iteratively separate integer-priced routes and violated triples."""
        self.stage = "pricing"
        per_first = 500
        best = self.certificate
        while perf_counter() < end and not self.closed():
            if len(master.columns) >= self.config["max_lp_columns"]:
                self.stats["price_end"] = "column_limit"
                break
            try:
                proposal = master.proposal(end)
                if not proposal:
                    self.stats["price_end"] = "restricted_lp"
                    break
                p, solution = proposal
                if solution:
                    self.improve(*solution)
                answer = oracle.search(p, end, per_first=per_first)
            except TimeoutError:
                self.stats["price_end"] = "phase_time"
                break
            self.calls += 1
            self.stats["priced_states"] += answer.expanded
            trial = Certificate.make(self.x, p, answer.corrections)
            if trial.base > best.base:
                best = trial
                self.prove(trial.lower, trial)
            if master.add(answer.routes):
                continue
            if not answer.complete:
                per_first = 0 if per_first > 1_000_000 else per_first * 5
                continue
            if master.separate(self.config["max_triples"]) == 0:
                self.stats["price_end"] = "separated"
                break
            per_first = 500
        self.stats.setdefault("price_end", "phase_time" if perf_counter() >= end else "closed")
        self.stats.update(
            lp_columns=len(master.columns),
            triple_cuts=len(master.cuts),
            price_sec=perf_counter() - self.start,
        )
        return best

    def primal(self, cols, seconds):
        if seconds <= 0:
            return
        self.stage = "restricted_primal"
        end = min(self.deadline, perf_counter() + seconds)
        trial = restricted_incumbent(self.x, cols, end, self.seed, self.routes)
        if trial:
            self.improve(*trial)

    def refine_upper(self, oracle, cols, long):
        if self.routes is None or self.n < 50:
            return
        self.stage = "refinement"
        d = self.x.distance_matrix_int

        def offer(value, paths):
            self.improve(value, paths)
            for r in paths:
                cols.append((sum(d[i][j] for i, j in zip((0, *r), (*r, 0), strict=True)), tuple(r)))

        steps = self.config["refine_long" if long else "refine_short"]
        until = min(self.deadline, self.start + 0.12 * self.budget)
        self.stats["refinement_iterations"] = refine(
            oracle, self.routes, self.x.max_vehicles, self.seed, steps, until, offer
        )

    def relaxed_bound(self, oracle, cols, least):
        self.stage = "walk_relaxation"
        stop = min(self.deadline, perf_counter() + self.config["walk_fraction"] * self.budget)
        iterations = 0
        try:
            for trial in walk_prices(self.x, oracle, cols, least, self.seed, stop):
                iterations += 1
                self.prove(trial.lower, trial)
                if self.closed():
                    break
        except TimeoutError:
            self.check()
        self.stats.update(walk_iterations=iterations, walk_lower=self.lower)

    def threshold(self, oracle, cert, target, full_cost):
        """No claim made on an incomplete column universe or interrupted tree."""
        self.stage = "enumeration"
        used = perf_counter()
        data = oracle.search(
            cert.prices,
            self.deadline,
            limits=cert.limits(target),
            words=self.config["enumeration_words"],
            compact=True,
        )
        self.check()
        info = dict(
            target=target,
            emitted_columns=len(data.routes),
            enumeration_complete=data.complete,
            expanded=data.expanded,
        )
        self.stats["stages"].append(info)
        if not data.complete:
            if perf_counter() >= self.deadline:
                raise TimeoutError
            raise _Limit("route_buffer")
        pool = compressed(data.routes, self.deadline)
        info["columns"] = len(pool)
        self.stage = "integer_cover"
        result = cover_search(
            self.x, cert.prices, cert.corrections, pool, target, self.deadline, self.improve
        )
        info.update(result, elapsed_sec=perf_counter() - used)
        if not result["complete"]:
            raise TimeoutError
        bound = result["bound"]
        self.check()
        if target >= full_cost and bound > target:
            if self.upper is not None:
                raise ArithmeticError("Infeasibility conflicts with incumbent")
            self.infeasible = True
        else:
            self.prove(bound, cert)

    def run(self):
        self.check()
        x = self.x
        check_domain(x)
        least, most = fleet(x)
        if least > most or any(c.demand > x.vehicle_capacity for c in x.nodes):
            self.infeasible = True
            self.stats["reason"] = "capacity"
            return
        start_bound = departure_bound(x)
        self.prove(start_bound.lower, start_bound)
        oracle = Oracle(x)
        full_cost = max(map(max, x.distance_matrix_int)) * (self.n + most)
        cols = seed_columns(
            x, self.seed, min(self.deadline, self.start + 0.10 * self.budget), self.improve
        )
        if self.closed():
            return
        if self.n <= 10:
            target = full_cost if self.upper is None else self.upper - 1
            self.threshold(oracle, self.certificate, target, full_cost)
            return
        long = x.depot.due_date_int > self.config["long_horizon"]
        self.refine_upper(oracle, cols, long)
        if long and oracle.walk_limit:
            self.relaxed_bound(oracle, cols, least)
        if self.closed():
            return
        master = Master(x, least, self.seed, self.upper is not None)
        master.add(cols)
        end = min(self.deadline, self.start + self.budget * self.config["pricing_fraction"])
        best = self.price(oracle, master, end)
        if self.closed():
            return
        if self.upper is None or self.upper - self.lower > 20:
            seconds = min(self.budget * 0.035, 5.0 if long else 1.5)
            self.primal(master.columns, seconds)
        self.stats["root_lb"] = best.lower
        self.stats["pre_search_ub"] = self.upper
        # Small consecutive intervals prevent a weak incumbent from exploding the pool.
        while not self.closed():
            self.check()
            step = 1 if long else (2 if self.n >= 50 else 5)
            target = min(full_cost if self.upper is None else self.upper - 1, self.lower + step)
            self.threshold(oracle, best, target, full_cost)

    def solve(self) -> SolveResult:
        reason = StopReason.TIME_LIMIT
        try:
            self.run()
        except TimeoutError:
            self.stats["limit_at"] = self.stage
        except _Limit as why:
            self.stats["limit_at"] = str(why)
            reason = StopReason.RESOURCE_LIMIT
        if self.infeasible:
            status, reason = SolveStatus.INFEASIBLE, StopReason.PROVEN_INFEASIBLE
            self.lower = None
        elif self.closed():
            status, reason = SolveStatus.OPTIMAL, StopReason.PROVEN_OPTIMAL
        else:
            status = SolveStatus.FEASIBLE if self.routes else SolveStatus.UNKNOWN
        if self.certificate is not None and self.lower is not None:
            self.stats["proof_data"] = asdict(self.certificate)
        self.stats.update(pricing_calls=self.calls, improvements=max(0, self.steps - 1))
        scale = self.x.quantization.scale_factor
        return SolveResult(
            "exact_dp",
            "integer_routes",
            status,
            reason,
            self.routes,
            self.upper,
            self.upper / scale if self.upper is not None else None,
            len(self.routes) if self.routes else None,
            perf_counter() - self.start,
            self.lower,
            self.lower / scale if self.lower is not None else None,
            iterations=self.calls,
            metadata=self.stats,
        )


@register_solver("exact_dp")
class IntegerRouteSolver:
    """Public algorithm identifier retained to keep CLI and analysis compatibility."""

    algorithm_name = "exact_dp"

    def prepare(self, inst: Instance) -> None:
        load_native()

    def solve(
        self,
        instance: Instance,
        budget_sec: float,
        seed: int,
        config: dict[str, Any],
        trace_callback: TraceCallback | None = None,
        start_time: float | None = None,
    ) -> SolveResult:
        if not instance.num_customers:
            raise ValueError("Empty instance")
        if not isfinite(budget_sec) or budget_sec < 0:
            raise ValueError("Invalid time budget")
        start = perf_counter() if start_time is None else start_time
        return _Run(instance, budget_sec, seed, config, trace_callback, start).solve()
