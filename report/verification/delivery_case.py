"""Recompute the delivery example and solve the ten-customer instance exhaustively."""

import json
import math
from collections import Counter
from functools import lru_cache
from pathlib import Path


def case():
    src = json.loads(Path("data/processed/test/n10/R1G3TEST010013A01.json").read_text())
    nodes = src["nodes"]
    d = [
        [math.floor(math.hypot(p["x"] - q["x"], p["y"] - q["y"]) + 0.5) for q in nodes]
        for p in nodes
    ]
    assert d == src["distance_matrix_int"]
    cap = src["vehicle_capacity"]
    n = len(nodes) - 1
    full = (1 << n) - 1
    latest = nodes[0]["due_date_int"]
    best = {}
    count = Counter()

    def search(i, used, t, load, length):
        if used and t + d[i][0] <= latest:
            count[used.bit_count()] += 1
            cost = length + d[i][0]
            best[used] = min(best.get(used, cost), cost)
        for j in range(1, n + 1):
            bit = 1 << (j - 1)
            if used & bit:
                continue
            p = nodes[j]
            weight = load + p["demand"]
            start = max(t + d[i][j], p["ready_time_int"])
            if weight <= cap and start <= p["due_date_int"]:
                search(j, used | bit, start + p["service_time_int"], weight, length + d[i][j])

    search(0, 0, nodes[0]["ready_time_int"], 0, 0)
    assert count == {1: 10, 2: 52, 3: 96, 4: 51, 5: 1}
    union = max((a | b).bit_count() for a in best for b in best)
    print("第13例  总需求", sum(p["demand"] for p in nodes), "单车容量", cap)
    print("单车可行访问顺序数", sum(count.values()), "按客户数分组", dict(sorted(count.items())))
    print("两条路线最多覆盖的不同客户数", union)

    @lru_cache(None)
    def solve(left, k):
        if not left:
            return 0
        if not k:
            return math.inf
        pivot = left & -left
        return min(
            (
                cost + solve(left ^ s, k - 1)
                for s, cost in best.items()
                if s & pivot and (s & left) == s
            ),
            default=math.inf,
        )

    print(
        "至多两车、至多三车、给定车数上限下的最短距离",
        solve(full, 2),
        solve(full, 3),
        solve(full, src["max_vehicles"]),
    )
    assert solve(full, 2) == math.inf and solve(full, 3) == solve(full, src["max_vehicles"]) == 293
    for seq in ((0, 2, 3, 0), (0, 7, 1, 8, 10, 0), (0, 9, 6, 4, 5, 0), (0, 10, 8, 1, 7, 0)):
        t = 0
        legs = [d[i][j] for i, j in zip(seq[:-1], seq[1:], strict=True)]
        print(
            "路线",
            seq,
            "各段",
            legs,
            "距离",
            sum(legs),
            "需求",
            sum(nodes[j]["demand"] for j in seq),
        )
        for j, delta in zip(seq[1:], legs, strict=True):
            p = nodes[j]
            arrive = t + delta
            start = max(arrive, p["ready_time_int"])
            t = start + p["service_time_int"]
            print(
                f"  {j:2d}  到达 {arrive:3d}  开始 {start:3d}"
                f"  截止 {p['due_date_int']:3d}  离开 {t:3d}"
            )
            if start > p["due_date_int"]:
                print("  此处已超窗，停止验算。")
                break


if __name__ == "__main__":
    case()
