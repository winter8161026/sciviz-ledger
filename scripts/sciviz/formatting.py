"""Small, shared number/text formatting helpers for captions and annotations."""
from __future__ import annotations

import math
from typing import Any


def fmt_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "NA"
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(x):
        return "NA"
    if x == 0:
        return "0"
    ax = abs(x)
    if ax >= 1e6 or ax < 1e-4:
        return f"{x:.3e}"
    if ax >= 1000:
        return f"{x:.1f}"
    if ax >= 100:
        return f"{x:.2f}".rstrip("0").rstrip(".")
    return f"{x:.{digits}g}"


def fmt_p(p: Any) -> str:
    if p is None:
        return "NA"
    try:
        v = float(p)
    except (TypeError, ValueError):
        return "NA"
    if not math.isfinite(v):
        return "NA"
    if v < 0.001:
        return "< 0.001"
    return f"{v:.3f}"


def fmt_p_phrase(p: Any) -> str:
    """A grammatical inline p-value phrase: avoids the awkward 'p = < 0.001'."""
    if p is None:
        return "p = NA"
    try:
        v = float(p)
    except (TypeError, ValueError):
        return "p = NA"
    if not math.isfinite(v):
        return "p = NA"
    if v < 0.001:
        return "p < 0.001"
    return f"p = {v:.3f}"


def fmt_p_exact(p: Any) -> str:
    if p is None:
        return "NA"
    try:
        v = float(p)
    except (TypeError, ValueError):
        return "NA"
    if not math.isfinite(v):
        return "NA"
    if v == 0:
        return "< 1e-300"
    return f"{v:.6g}"


def safe_label(value: Any) -> str:
    if value is None:
        return "NA"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def metric_rows(items: list[dict[str, Any]], keys: list[str]) -> list[list[str]]:
    return [[safe_label(row.get(k)) for k in keys] for row in items]
