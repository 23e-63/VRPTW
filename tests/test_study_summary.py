"""Cases for censored solutions, paired statistics and reproducible sampling."""

from math import log, sqrt

import pytest

from vrptw.analysis.study_summary import (
    bootstrap,
    clock_check,
    clock_sensitivity,
    equal_means,
    excess,
    paired,
    percentile,
    tables,
)


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (None, None, (0.5, None, None)),
        (3, None, (1.0, None, None)),
        (None, 3, (0.0, None, None)),
        (1, 2, (1.0, -1, -0.5)),
        (5, 4, (0.0, 1, 0.25)),
        (2, 2, (0.5, 0, 0)),
        (0, 0, (0.5, 0, None)),
    ],
)
def test_feasibility_precedes_distance(a, b, expected):
    assert paired(a, b) == expected


def observation(a, b):
    score, delta, ratio = paired(a, b)
    return {"routes_score": score, "distance_delta": delta, "relative_delta": ratio}


def test_errors_and_quantiles():
    assert excess(18, 16) == 0.125
    assert excess(11, None) is None and excess(None, 10) is None and excess(1, 0) is None
    assert percentile([1.0, 2.0, 7.0, 8.0], 0.50) == 4.5
    assert percentile([1.0, 2.0, 7.0, 8.0], 0.025) == pytest.approx(1.075)
    assert percentile([1.0, 2.0, 7.0, 8.0], 0.975) == pytest.approx(7.925)


def test_paired_resampling_and_missing_layers():
    a = [observation(6, 5), observation(1, None)]
    b = [observation(3, 10), observation(4, 10)]
    assert equal_means([a, b], "distance_delta") == -2.75
    first = bootstrap([a, b], 80401, 200)
    assert first == bootstrap([a, b], 80401, 200)
    p, delta, ratio = first
    assert p["estimate"] == 0.75 and p["defined_replicates"] == 200
    assert 0 < delta["defined_replicates"] == ratio["defined_replicates"] < 200
    assert delta["pct025"] is None and ratio["pct975"] is None
    failed = bootstrap([a, [observation(None, None)]], 80401, 30)
    assert failed[1]["estimate"] is None and failed[1]["defined_replicates"] == 0
    assert failed[0]["estimate"] == 0.5


def test_all_tie_has_non_degenerate_concentration_interval():
    strata = [[observation(2, 2)] * 20 for _ in range(4)]
    score, *_ = bootstrap(strata, 80401, 120)
    assert score["estimate"] == score["pct025"] == score["pct975"] == 0.5
    assert score["hoeffding_lower"] == pytest.approx(0.5 - sqrt(log(40) / 160))
    assert score["hoeffding_upper"] == pytest.approx(0.5 + sqrt(log(40) / 160))
    with pytest.raises(ValueError, match="split"):
        tables([], {})


def test_clock_sensitivity_is_supplementary_and_keeps_pairing():
    run = dict(
        started_utc="2026-12-14T00:00:01.000000+00:00",
        finished_utc="2026-12-14T00:00:14.500000+00:00",
        solve_time_sec=10.0,
    )
    assert clock_check(run) == (13.5, 3.5)

    def item(flag: bool, opt: int | None) -> dict:
        return dict(routes_objective_int=4, cp_objective_int=8, cp_clock_alert=flag, optimum=opt)

    group = [[item(False, None)], [item(True, 4), item(False, 4)]]
    actual, hypothetical = clock_sensitivity(group)
    assert actual["maps"] == 3 and actual["cp_clock_alerts"] == 1
    assert actual["routes_score"] == 1
    assert hypothetical["routes_score"] == 0.875
    assert hypothetical["distance_delta"] == -3 and hypothetical["relative_delta"] == -0.375
    assert group[1][0]["cp_objective_int"] == 8
    group[1][0]["optimum"] = None
    assert clock_sensitivity(group)[1]["routes_score"] is None
