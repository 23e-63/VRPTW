"""Common integer time and Euclidean distance policy."""

import math

from vrptw.core.schema import Customer, QuantizationSpec


def quantize_value(value: float, spec: QuantizationSpec) -> int:
    if value < 0 or spec.scale_factor <= 0:
        raise ValueError("Invalid value or scale")
    x = value * spec.scale_factor
    if spec.rounding_mode == "round_half_up":
        return math.floor(x + 0.5)
    if spec.rounding_mode in ("floor", "truncate"):
        return math.floor(x)
    if spec.rounding_mode == "round":
        return round(x)
    raise ValueError(spec.rounding_mode)


def dequantize_value(value_int: int, spec: QuantizationSpec) -> float:
    return value_int / spec.scale_factor


def compute_distance_matrix_int(
    nodes: tuple[Customer, ...], spec: QuantizationSpec
) -> tuple[tuple[int, ...], ...]:
    def distance(a: Customer, b: Customer) -> int:
        dx, dy = a.x - b.x, a.y - b.y
        if (
            spec.rounding_mode == "round_half_up"
            and float(dx).is_integer()
            and float(dy).is_integer()
        ):
            d2 = (int(dx) ** 2 + int(dy) ** 2) * spec.scale_factor**2
            return (math.isqrt(4 * d2) + 1) // 2
        return quantize_value(math.hypot(dx, dy), spec)

    return tuple(tuple(distance(i, j) for j in nodes) for i in nodes)
