import numpy as np
import pytest

from vrptw.analysis.aco_ranking import cube, metrics, rank, select


def test_paired_selection():
    # Map 1: A wins and ties. Map 2: A wins and both fail.
    data = np.array([[[1, 2], [2, 2]], [[3, np.nan], [np.nan, np.nan]]])
    scores = metrics(data)["score"]
    assert np.allclose(scores, [[0.75, 0.25], [0.75, 0.25]])
    ranking = rank(data, ["a", "b"], "b", reps=100)
    assert ranking == rank(data, ["a", "b"], "b", reps=100)
    assert select(ranking, "b", 0.7)["selected"] == "a"
    ranking[0]["frequency"] = 0.69
    assert select(ranking, "b", 0.7)["selected"] == "b"
    ranking[0].update(frequency=0.9, feasibility=0)
    assert select(ranking, "b", 0.7)["selected"] == "b"
    assert rank(np.full_like(data, np.nan), ["a", "b"], "b")[0]["variant"] == "b"


def test_incomplete():
    row = dict(
        instance_id="M", variant="a", seed=1, status="UNKNOWN", routes=None, objective_int=None
    )
    for rows in [[], [row, row], [dict(row, status="ERROR")]]:
        with pytest.raises(ValueError):
            cube(rows, ["M"], ["a"], [1])
