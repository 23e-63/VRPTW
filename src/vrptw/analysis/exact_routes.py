"""Route maps for independently validated solutions."""

import math

from vrptw.core.validator import validate_routes

# Stable vehicle order follows the solution record (not the order of client IDs).
COLORS = (
    "#0072B2",
    "#C25800",
    "#008059",
    "#C22D3C",
    "#8051AD",
    "#74523E",
    "#B33981",
    "#52616D",
    "#857400",
    "#007F89",
)
DEPOT = "#E31A1C"


def _vehicles(instance, row):
    routes = row["routes"]
    report = validate_routes(instance, routes, row["objective_int"])
    if not (
        report.is_feasible
        and report.objective_matches_reported
        and report.num_vehicles == row["num_vehicles"]
    ):
        raise ValueError(f"Invalid solution at n={instance.scale}")
    vehicles = []
    for i, route in enumerate(routes, 1):
        path = [0, *route, 0]
        load = sum(instance.nodes[j].demand for j in route)
        distance = sum(
            instance.distance_matrix_int[a][b] for a, b in zip(path[:-1], path[1:], strict=True)
        )
        vehicles.append((i, path, load, distance))
    return vehicles


def _labels(ax, coords, vehicles, fontsize):
    """Place labels in physical points and return annotations keyed by customer ID."""
    ax.figure.canvas.draw()
    scale = 72 / ax.figure.dpi
    points = [(float(x) * scale, float(y) * scale) for x, y in ax.transData.transform(coords)]
    edges = []
    for _, path, _, _ in vehicles:
        for i, j in zip(path[:-1], path[1:], strict=True):
            x, y = points[i]
            u, v = points[j]
            edges.append((x, y, u - x, v - y))
    used = []
    h = fontsize * 0.48

    def cost(cx, cy, w):
        def gap(x, y):
            return math.hypot(max(0, abs(x - cx) - w), max(0, abs(y - cy) - h))

        penalty = sum(
            1000 * max(0, (8 if j == 0 else 4.2) - gap(x, y)) for j, (x, y) in enumerate(points)
        )
        penalty += sum(
            2000 * max(0, min(w + sw + 1.5 - abs(cx - x), 2 * h + 1.5 - abs(cy - y)))
            for x, y, sw in used
        )
        for x, y, dx, dy in edges:
            t = max(0, min(1, ((cx - x) * dx + (cy - y) * dy) / max(1, dx * dx + dy * dy)))
            penalty += 35 * max(0, 2.1 - gap(x + t * dx, y + t * dy))
        return penalty

    labels = {}
    for i, (x, y) in enumerate(points[1:], 1):
        w = fontsize * 0.32 * len(str(i))
        candidates = [
            (sx * (w + d), sy * (h + d))
            for d in (4.5, 7, 10)
            for sx, sy in [(1, 1), (1, -1), (-1, 1), (-1, -1), (0, 1), (0, -1), (1, 0), (-1, 0)]
        ]
        _, dx, dy = min(
            (cost(x + u, y + v, w) + math.hypot(u, v) * 0.22 - (u + v) * 0.025, u, v)
            for u, v in candidates
        )
        used.append((x + dx, y + dy, w))
        labels[i] = ax.annotate(
            str(i),
            coords[i],
            xytext=(dx, dy),
            textcoords="offset points",
            ha="center",
            va="center",
            fontsize=fontsize,
            bbox=dict(facecolor="white", edgecolor="none", pad=0.1, alpha=0.88),
            color="black",
            zorder=6,
        )
    return labels


def _map(ax, instance, vehicles, *, detail):
    from matplotlib.lines import Line2D
    from matplotlib.ticker import MaxNLocator

    coords = [(p.x, p.y) for p in instance.nodes]
    n = instance.scale
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_axisbelow(True)
    ax.grid(color="#DCE1E5", lw=0.8 if detail else 0.5)
    ax.set_xlabel("x 坐标", labelpad=2, fontsize=13 if detail else 10)
    ax.set_ylabel("y 坐标", labelpad=2, fontsize=13 if detail else 10)
    ax.tick_params(labelsize=12 if detail else 10, length=3)
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_color("#282828" if detail else "#828B95")
        spine.set_linewidth(1 if detail else 0.55)
    handles = []
    for i, path, load, distance in vehicles:
        x, y = zip(*(coords[j] for j in path), strict=True)
        color = COLORS[(i - 1) % len(COLORS)]
        ax.plot(x, y, color=color, lw=2.0 if detail else 1.25, solid_joinstyle="round")
        if detail:
            handles.append(
                Line2D(
                    [],
                    [],
                    marker="o",
                    ms=5,
                    color=color,
                    lw=2,
                    label=f"车辆 {i}：载重 {load}，距离 {distance}",
                )
            )
        else:
            dx, dy = x[1] - x[0], y[1] - y[0]
            angle = math.degrees(math.atan2(dy, dx)) - 90
            ax.plot(
                x[0] + 0.6 * dx,
                y[0] + 0.6 * dy,
                marker=(3, 0, angle),
                ms=6.5,
                mec="white",
                mew=0.35,
                color=color,
                zorder=3,
            )
    ax.scatter(
        *zip(*coords[1:], strict=True),
        color="black",
        s=30 if detail else 12,
        ec="white" if not detail else "none",
        lw=0.3,
        zorder=4,
    )
    depot = ax.scatter(
        *coords[0],
        s=160 if detail else 46,
        marker="s",
        color=DEPOT,
        ec="black",
        lw=1.1 if detail else 0.8,
        zorder=5,
        label="车场",
    )
    ax.margins(0.095 if detail else 0.08)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=7 if detail else 5, integer=True))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=7 if detail else 5, integer=True))
    ax.apply_aspect()
    lo, hi = ax.get_xlim()
    ax.set_xticks([v for v in ax.get_xticks() if max(0, lo) <= v <= hi])
    if detail:
        ax.legend(
            handles=[*handles, depot],
            loc="upper center",
            bbox_to_anchor=(0.5, -0.081),
            ncol=2 if n < 100 else 3,
            frameon=True,
            fontsize=12,
            handlelength=2,
            columnspacing=1.6,
            handletextpad=0.55,
        )
        _labels(ax, coords, vehicles, 10 if n == 100 else 11)
