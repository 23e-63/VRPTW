"""第 6 章补充复算。以 VRPTW 仓库为当前目录，使用 Python 3.10+ 标准库。"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

DATA = Path("results/published")
LIMIT = {10: 30, 25: 60, 50: 120, 100: 300}
S3, S5 = range(42, 45), range(42, 47)
CASE = "R1G3TEST010013A01"
inputs = {
    p.stem: json.loads(p.read_text())
    for p in sorted(Path("data/processed/test").glob("n*/R1G3*.json"))
}
ids = {n: [i for i, d in inputs.items() if d["scale"] == n] for n in LIMIT}
assert len(inputs) == 80 and all(len(ii) == 20 for ii in ids.values())


def distance(i, routes):
    """由节点数据重算全程，任何载重、时间窗、回仓或客户覆盖违约均返回空值。"""
    data = inputs[i]
    nodes, d = data["nodes"], data["distance_matrix_int"]
    if len(routes) > data["max_vehicles"] or not all(routes):
        return None
    if sorted(j for route in routes for j in route) != list(range(1, data["scale"] + 1)):
        return None
    total = 0
    for route in routes:
        u, time, load = 0, nodes[0]["ready_time_int"], 0
        for j in [*route, 0]:
            p = nodes[j]
            load += p["demand"]
            time = max(time + d[u][j], p["ready_time_int"])
            if load > data["vehicle_capacity"] or time > p["due_date_int"]:
                return None
            time += p["service_time_int"]
            total += d[u][j]
            u = j
    return total


def records(pattern, seeds, variants, reason, rounds=None):
    """直接读取原始 JSONL，不用归档汇总表。主实验和消融分别核对。"""
    result = {v: {} for v in variants}
    for p in sorted(DATA.glob(pattern + "/runs.jsonl")):
        for line in p.read_text().splitlines():
            row = json.loads(line)
            i, s, v = row["instance_id"], row["seed"], row["variant"]
            assert row["scale"] == inputs[i]["scale"] and (i, s) not in result[v]
            assert row["stop_reason"] == reason
            assert distance(i, row["routes"]) == row["objective_int"]
            if rounds is None:
                assert row["budget_sec"] == LIMIT[row["scale"]]
                assert (row["solve_time_sec"] >= row["budget_sec"]) == (reason == "TIME_LIMIT")
            else:
                assert row["iterations"] == rounds
                if rounds == 200:
                    assert row["metadata"]["attempts"] == 2000
            result[v][i, s] = row
    for v in variants:
        assert set(result[v]) == {(i, s) for i in inputs for s in seeds}
    print(
        f"{pattern}  {len(variants) * len(inputs) * len(seeds)} 次  {reason}"
        + (f"  {rounds} 轮" if rounds else "")
    )
    return [result[v] for v in variants]


def paired(a, b, keys):
    """正负按距离变化定义，正数表示 A 更长。"""
    pairs = [(a[k]["objective_int"], b[k]["objective_int"]) for k in keys]
    return (
        wins([x - y for x, y in pairs]),
        mean(x - y for x, y in pairs),
        mean(100 * (x - y) / y for x, y in pairs),
    )


def wins(diffs):
    return "/".join(
        str(x)
        for x in (sum(v < 0 for v in diffs), sum(v == 0 for v in diffs), sum(v > 0 for v in diffs))
    )


(ls,) = records("heuristic/r1g3_independent_test", [42], ["insertion_plus_ls"], "LOCAL_OPTIMUM")
(lns,) = records("lns/test-shared-init", S3, ["alternating"], "TIME_LIMIT")
ib, mm = records("aco/batches/*", S3, ["ib", "mmas"], "TIME_LIMIT")
alt, rnd = records(
    "ablations/lns/destroy-shared-init",
    S5,
    ["alternating_destroy", "random_destroy"],
    "ITER_LIMIT",
    500,
)
ib2, mm2, fixed = records("ablations/aco/batches/*", S5, ["ib", "mmas", "fixed"], "ITER_LIMIT", 200)
with (DATA / "exact/test/runs.csv").open(encoding="utf-8-sig") as f:
    ir = {a["instance_id"]: a for a in csv.DictReader(f) if a["algorithm"] == "exact_dp"}
assert ir.keys() == inputs.keys()
for i, a in ir.items():
    assert (
        a["stop_reason"] == "PROVEN_OPTIMAL" and int(a["budget_sec"]) == LIMIT[inputs[i]["scale"]]
    )
    assert (
        int(a["objective_int"]) == int(a["best_bound_int"]) == distance(i, json.loads(a["routes"]))
    )

print(
    "含对照与消融共核对 2 880 次运行，主实验 640 次（IR、局部搜索、MMAS、LNS），"
    "IB 另计 240 次，消融 2 000 次。"
)
print("\n逐例比较取同一算例的种子均值。配对比较取同一算例、同一种子。")
print("三项计数均为前者较短/相同/较长。距离变化以后一项为分母，正值表示前者更长。")
for n, ii in ids.items():
    k3 = [(i, s) for i in ii for s in S3]
    k5 = [(i, s) for i in ii for s in S5]
    for i in ii:
        init = ls[i, 42]["stage_snapshots"]["initial"]
        assert distance(i, init["routes"]) == init["objective_int"]
    for table in (lns, alt, rnd):
        for (i, _seed), a in table.items():
            if i in ii:
                assert (
                    a["stage_snapshots"]["initial"]["routes"]
                    == ls[i, 42]["stage_snapshots"]["initial"]["routes"]
                )
                assert a["metadata"]["remove_count"] == max(1, n // 10)
    times = [ls[i, 42]["solve_time_sec"] for i in ii]
    print(
        f"\n{n} 客户，单次时限 {LIMIT[n]} s。"
        f"IR 中位 {median(float(ir[i]['solve_time_sec']) for i in ii):.4f} s，"
        f"局部搜索中位 {1000 * median(times):.2f} ms，超过 1 s 共 {sum(t > 1 for t in times)} 例。"
    )
    a = [3 * ls[i, 42]["objective_int"] for i in ii]
    b, c = [[sum(tab[i, s]["objective_int"] for s in S3) for i in ii] for tab in (lns, mm)]
    for title, data in (("LNS", b), ("MMAS", c)):
        diff = [x - y for x, y in zip(data, a, strict=True)]
        print(f"{title} 对局部搜索 {wins(diff)}，组平均距离差 {mean(diff) / 3:+.2f}")
    print(
        "逐例最短平均距离的配置（并列单列）",
        dict(
            Counter(
                "+".join(
                    t for t, x in zip(["LS", "LNS", "MMAS"], row, strict=True) if x == min(row)
                )
                for row in zip(a, b, c, strict=True)
            )
        ),
    )
    for method, runs in (("局部搜索", [ls[i, 42] for i in ii]), ("LNS", [lns[k] for k in k3])):
        pct = mean(
            100 * (1 - x["objective_int"] / x["stage_snapshots"]["initial"]["objective_int"])
            for x in runs
        )
        print(f"{method} 相对初解的平均降幅 {pct:.2f}%")
    print(
        f"LNS 首达该次最终距离的中位用时 "
        f"{median(lns[k]['metadata']['time_to_best_sec'] for k in k3):.4f} s"
    )
    count, delta, pct = paired(alt, rnd, k5)
    print(f"LNS 500 轮交替对随机 {count}，平均距离差 {delta:+.2f}，平均配对变化 {pct:+.2f}%")
    print(
        "限时平均构造尝试次数",
        *(
            f"{name} {mean(tab[k]['metadata']['attempts'] for k in k3):.2f}"
            for name, tab in (("MMAS", mm), ("IB", ib))
        ),
    )
    for mode, left, right, keys in (
        ("限时", mm, ib, k3),
        ("200 轮", mm2, ib2, k5),
        ("200 轮共同种子", mm2, ib2, k3),
    ):
        count, _, pct = paired(left, right, keys)
        print(f"MMAS 对 IB，{mode} {count}，平均配对变化 {pct:+.2f}%")

print()
for tag, table in (("IB", ib2), ("MMAS", mm2)):
    print(
        f"200 轮全部规模 {tag} 对固定信息素组的平均配对变化 "
        f"{paired(table, fixed, sorted(table))[2]:+.2f}%"
    )

print("\n100 客户组 200 轮消融。以每轮末为界从原始改进日志回放历史最短距离。")
history = defaultdict(list)
for p in sorted(DATA.glob("ablations/aco/batches/*/traces.jsonl")):
    for line in p.read_text().splitlines():
        row = json.loads(line)
        history[row["run_id"]].append((row["iteration"], row["objective_int"]))
curves = {}
for name, table in (("IB", ib2), ("MMAS", mm2)):
    traces = [history[table[i, s]["run_id"]] for i in ids[100] for s in S5]
    assert len(traces) == 100 and all(trace[0][0] == 1 for trace in traces)
    curves[name] = {
        k: mean(min(d for t, d in trace if t <= k) for trace in traces) for k in range(1, 201)
    }
    assert curves[name][200] == mean(table[i, s]["objective_int"] for i in ids[100] for s in S5)
for k in (10, 43, 44, 50, 100, 200):
    print(
        f"第 {k} 轮 IB {curves['IB'][k]:.2f}，MMAS {curves['MMAS'][k]:.2f}，"
        f"差值（MMAS 减 IB）{curves['MMAS'][k] - curves['IB'][k]:+.2f}"
    )
assert all(curves["IB"][k] < curves["MMAS"][k] for k in range(44, 201))
for name, values in curves.items():
    print(f"{name} 第 100 轮至 200 轮平均缩短 {values[100] - values[200]:.2f}")

print("\n10 客户组第 13 例。按各次归档路线核对终解，枚举移除一名客户后的全部重插位置。")
original = ls[CASE, 42]["stage_snapshots"]["initial"]["routes"]
opt = json.loads(ir[CASE]["routes"])
assert (
    ls[CASE, 42]["routes"] == original
    and distance(CASE, original) == 389
    and distance(CASE, opt) == 293
)
assert all(lns[CASE, s]["routes"] == original and mm[CASE, s]["routes"] == opt for s in S3)
print("插入、局部搜索与 LNS", original, "389。IR 与 MMAS", opt, "293。")
cnt = Counter()
for client in range(1, 11):
    rest = [[x for x in route if x != client] for route in original]
    rest = [route for route in rest if route]
    trials = [rest + [[client]]] if len(rest) < inputs[CASE]["max_vehicles"] else []
    for j, route in enumerate(rest):
        for pos in range(len(route) + 1):
            trials.append(rest[:j] + [route[:pos] + [client] + route[pos:]] + rest[j + 1 :])
    for candidate in trials:
        cost = distance(CASE, candidate)
        if cost is None:
            cnt["不可行"] += 1
        elif candidate == original:
            cnt["恢复原解"] += 1
        else:
            cnt["增加" if cost > 389 else "同距异解" if cost == 389 else "缩短"] += 1
assert cnt == {"不可行": 106, "恢复原解": 10, "增加": 14}
print(
    f"共 {sum(cnt.values())} 个位置，其中可行 {sum(cnt.values()) - cnt['不可行']} 个。", dict(cnt)
)
