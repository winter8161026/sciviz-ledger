"""Numerical primitives for SciViz Ledger (adapted from the author's StatLab).

This module deliberately keeps the core descriptive statistics and common
probability functions in pure Python.  SciPy is used when present for the
Shapiro-Wilk, exact rank-test and non-central-t paths; otherwise the documented
asymptotic fallbacks in this file are used and recorded in the result.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Iterable, Sequence

try:  # optional scientific dependency; every use is capability-checked
    import scipy as _scipy
    from scipy import stats as _sstats

    SCIPY_VERSION: str | None = getattr(_scipy, "__version__", "unknown")
except Exception:  # pragma: no cover - exercised on minimal installations
    _scipy = None
    _sstats = None
    SCIPY_VERSION = None


def finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def clean_values(values: Iterable[Any]) -> list[float]:
    return [float(x) for x in values if finite(x)]


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def mean(xs: Sequence[float]) -> float:
    return math.fsum(xs) / len(xs)


def variance(xs: Sequence[float], ddof: int = 1) -> float:
    n = len(xs)
    if n - ddof <= 0:
        return 0.0
    m = mean(xs)
    return math.fsum((x - m) ** 2 for x in xs) / (n - ddof)


def sd(xs: Sequence[float]) -> float:
    return math.sqrt(max(0.0, variance(xs)))


def quantile(xs: Sequence[float], q: float) -> float:
    """R type-7 quantile (the default of NumPy/R/pandas)."""
    if not xs:
        raise ValueError("quantile of empty sequence")
    a = sorted(xs)
    if len(a) == 1:
        return a[0]
    h = (len(a) - 1) * q
    lo = int(math.floor(h))
    hi = int(math.ceil(h))
    return a[lo] + (h - lo) * (a[hi] - a[lo])


def ranks(xs: Sequence[float]) -> tuple[list[float], list[int]]:
    """Average ranks (1-based) and tie-group sizes."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    ties: list[int] = []
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and xs[order[j]] == xs[order[i]]:
            j += 1
        avg = (i + 1 + j) / 2.0
        for k in range(i, j):
            r[order[k]] = avg
        if j - i > 1:
            ties.append(j - i)
        i = j
    return r, ties


def pearson(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    mx, my = mean(x), mean(y)
    sxx = math.fsum((a - mx) ** 2 for a in x)
    syy = math.fsum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return float("nan")
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
    return clamp(sxy / math.sqrt(sxx * syy), -1.0, 1.0)


def skewness(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    if _sstats is not None:
        try:
            return float(_sstats.skew(xs, bias=False))
        except Exception:
            pass
    m = mean(xs)
    m2 = math.fsum((x - m) ** 2 for x in xs) / n
    m3 = math.fsum((x - m) ** 3 for x in xs) / n
    if m2 <= 0:
        return 0.0
    g1 = m3 / (m2 ** 1.5)
    return math.sqrt(n * (n - 1)) / (n - 2) * g1


def excess_kurtosis(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 4:
        return float("nan")
    if _sstats is not None:
        try:
            return float(_sstats.kurtosis(xs, fisher=True, bias=False))
        except Exception:
            pass
    m = mean(xs)
    s2 = variance(xs, ddof=1)
    if s2 <= 0:
        return 0.0
    s = math.sqrt(s2)
    g2 = (math.fsum(((x - m) / s) ** 4 for x in xs) * n * (n + 1) / ((n - 1) * (n - 2) * (n - 3))
          - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)))
    return g2


# ---------------------------------------------------------------------------
# Probability functions (regularized incomplete beta/gamma)
# ---------------------------------------------------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    maxit = 400
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a,b)."""
    if not (math.isfinite(a) and math.isfinite(b) and a > 0 and b > 0):
        raise ValueError("invalid beta parameters")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    try:
        log_bt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log1p(-x))
        bt = math.exp(log_bt)
    except (ValueError, OverflowError):
        bt = 0.0
    if x < (a + 1.0) / (a + b + 2.0):
        val = bt * _betacf(a, b, x) / a
    else:
        val = 1.0 - bt * _betacf(b, a, 1.0 - x) / b
    return clamp(val, 0.0, 1.0)


def _gammainc_series(a: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    ap = a
    term = 1.0 / a
    total = term
    for _ in range(1000):
        ap += 1.0
        term *= x / ap
        total += term
        if abs(term) < abs(total) * 3.0e-15:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gammaincc_cf(a: float, x: float) -> float:
    fpmin = 1.0e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b if abs(b) > fpmin else 1.0 / fpmin
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3.0e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gammaincc(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a,x)."""
    if x <= 0.0:
        return 1.0
    if not math.isfinite(x):
        return 0.0
    if x < a + 1.0:
        return clamp(1.0 - _gammainc_series(a, x), 0.0, 1.0)
    return clamp(_gammaincc_cf(a, x), 0.0, 1.0)


def normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def normal_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def normal_ppf(q: float) -> float:
    if not 0.0 < q < 1.0:
        raise ValueError("normal quantile requires 0<q<1")
    return statistics.NormalDist().inv_cdf(q)


def normal_two_sided_p(z: float) -> float:
    return clamp(math.erfc(abs(z) / math.sqrt(2.0)), 0.0, 1.0)


def t_sf(t: float, df: float) -> float:
    if df <= 0:
        return float("nan")
    if not math.isfinite(t):
        return 0.0 if t > 0 else 1.0
    if t == 0:
        return 0.5
    x = df / (df + t * t)
    tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return tail if t > 0 else 1.0 - tail


def t_cdf(t: float, df: float) -> float:
    return 1.0 - t_sf(t, df)


def t_two_sided_p(t: float, df: float) -> float:
    if df <= 0 or not finite(t):
        return float("nan")
    return clamp(betainc(df / 2.0, 0.5, df / (df + t * t)), 0.0, 1.0)


def t_ppf(p: float, df: float) -> float:
    """Quantile of Student t for p in (0,1)."""
    if not 0.0 < p < 1.0 or df <= 0:
        raise ValueError("invalid t quantile arguments")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    target = 1.0 - p
    lo, hi = 0.0, 2.0
    while t_sf(hi, df) > target:
        hi *= 2.0
        if hi > 1e12:
            break
    for _ in range(90):
        mid = (lo + hi) / 2.0
        if t_sf(mid, df) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def f_sf(f: float, df1: float, df2: float) -> float:
    if f <= 0:
        return 1.0
    if not math.isfinite(f):
        return 0.0
    return betainc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


def chi2_sf(x: float, df: float) -> float:
    if x <= 0:
        return 1.0
    return gammaincc(df / 2.0, x / 2.0)


def z_critical(confidence: float = 0.95) -> float:
    return normal_ppf(0.5 + confidence / 2.0)


def significance_word(p: float | None, alpha: float = 0.05) -> str:
    if p is None or not finite(p):
        return "not_testable"
    return "statistically_significant" if p < alpha else "not_statistically_significant"


# ---------------------------------------------------------------------------
# Descriptives and diagnostics
# ---------------------------------------------------------------------------

def numeric_descriptives(xs: Sequence[float], confidence: float = 0.95) -> dict[str, Any]:
    n = len(xs)
    out: dict[str, Any] = {"n": n}
    if n == 0:
        return out
    m = mean(xs)
    s = sd(xs) if n > 1 else None
    out.update({
        "sum": math.fsum(xs),
        "mean": m,
        "sd": s,
        "se_mean": (s / math.sqrt(n)) if s is not None else None,
        "min": min(xs),
        "q1": quantile(xs, 0.25),
        "median": quantile(xs, 0.5),
        "q3": quantile(xs, 0.75),
        "max": max(xs),
    })
    out["iqr"] = out["q3"] - out["q1"]
    out["range"] = out["max"] - out["min"]
    out["cv"] = (s / m) if s is not None and m != 0 else None
    out["skewness"] = skewness(xs)
    out["excess_kurtosis"] = excess_kurtosis(xs)
    if n >= 2 and s is not None:
        tc = t_ppf(0.5 + confidence / 2.0, n - 1)
        out[f"mean_ci_{int(round(confidence * 100))}"] = [m - tc * out["se_mean"], m + tc * out["se_mean"]]
    else:
        out[f"mean_ci_{int(round(confidence * 100))}"] = None
    return out


def normality_test(xs: Sequence[float], alpha: float = 0.05) -> dict[str, Any]:
    """Shapiro-Wilk (3..5000), D'Agostino (larger), or JB fallback (>=20)."""
    x = clean_values(xs)
    n = len(x)
    out: dict[str, Any] = {"n": n, "alpha": alpha, "method": None, "statistic": None,
                           "p_value": None, "normal_at_alpha": None, "note": None}
    if n < 3:
        out["note"] = "n<3: distribution shape cannot be tested"
        return out
    if n > 3 and max(x) == min(x):
        out["note"] = "all values identical (zero variance); normal-theory test not appropriate"
        out["normal_at_alpha"] = False
        return out
    if _sstats is not None and n <= 5000:
        try:
            stat, p = _sstats.shapiro(x)
            out.update({"method": "Shapiro-Wilk", "statistic": float(stat), "p_value": clamp(float(p), 0.0, 1.0),
                        "backend": f"scipy {SCIPY_VERSION}"})
            out["normal_at_alpha"] = out["p_value"] >= alpha
            return out
        except Exception as exc:  # fall through to approximation
            out["note"] = f"Shapiro-Wilk unavailable: {type(exc).__name__}"
    if _sstats is not None and n > 5000:
        try:
            stat, p = _sstats.normaltest(x)
            out.update({"method": "D'Agostino-Pearson K2", "statistic": float(stat),
                        "p_value": clamp(float(p), 0.0, 1.0), "backend": f"scipy {SCIPY_VERSION}"})
            out["normal_at_alpha"] = out["p_value"] >= alpha
            return out
        except Exception as exc:
            out["note"] = f"D'Agostino unavailable: {type(exc).__name__}"
    if n >= 20:
        s = skewness(x)
        k = excess_kurtosis(x)
        jb = n / 6.0 * (s * s + k * k / 4.0)
        p = chi2_sf(jb, 2.0)
        out.update({"method": "Jarque-Bera (asymptotic fallback)", "statistic": jb,
                    "p_value": p, "normal_at_alpha": p >= alpha, "backend": "stdlib"})
        if out.get("note"):
            out["note"] += "; used Jarque-Bera fallback"
        return out
    out["note"] = (out.get("note") or "") + "; SciPy is not available for n<20: Shapiro-Wilk required; routed conservatively to rank-based analysis"
    return out


def levene_test(groups: Sequence[Sequence[float]], alpha: float = 0.05) -> dict[str, Any]:
    """Brown-Forsythe Levene test using absolute deviations from medians."""
    gs = [clean_values(g) for g in groups]
    out: dict[str, Any] = {"method": "Levene-Brown-Forsythe (center=median)", "alpha": alpha,
                           "statistic": None, "df1": None, "df2": None, "p_value": None,
                           "equal_variance_at_alpha": None}
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        out["note"] = "needs at least two groups with n>=2"
        return out
    if all(max(g) == min(g) for g in gs):
        out["statistic"] = 0.0
        out["p_value"] = 1.0
        out["equal_variance_at_alpha"] = True
        return out
    devs = [[abs(x - quantile(g, 0.5)) for x in g] for g in gs]
    n = sum(len(g) for g in gs)
    k = len(gs)
    grand = math.fsum(math.fsum(g) for g in devs) / n
    ssb = math.fsum(len(g) * (mean(g) - grand) ** 2 for g in devs)
    ssw = math.fsum(math.fsum((x - mean(g)) ** 2 for x in g) for g in devs)
    df1, df2 = k - 1, n - k
    out.update({"df1": df1, "df2": df2})
    if ssw <= 0:
        out["statistic"] = 0.0 if ssb <= 0 else float("inf")
        out["p_value"] = 1.0 if ssb <= 0 else 0.0
    else:
        f = (ssb / df1) / (ssw / df2)
        out.update({"statistic": f, "p_value": f_sf(f, df1, df2)})
    out["equal_variance_at_alpha"] = out["p_value"] >= alpha
    return out


def dunn_index(xs: Sequence[float]) -> float:
    """A deterministic internal index for tie diagnostics only."""
    return math.fsum(x * (i + 1) for i, x in enumerate(sorted(xs)))


def _rank_test_stats(x: Sequence[float], y: Sequence[float]) -> tuple[float, float, float, float, float]:
    n1, n2 = len(x), len(y)
    n = n1 + n2
    r, ties = ranks(list(x) + list(y))
    r1 = math.fsum(r[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    mean_u = n1 * n2 / 2.0
    tie_term = math.fsum(t ** 3 - t for t in ties)
    var_u = n1 * n2 / 12.0 * ((n + 1.0) - tie_term / (n * (n - 1.0))) if n > 1 else 0.0
    return u1, mean_u, var_u, (2.0 * u1 / (n1 * n2) - 1.0), math.fsum(t ** 3 - t for t in ties)


def mann_whitney_test(x: Sequence[float], y: Sequence[float], alternative: str = "two-sided",
                      alpha: float = 0.05) -> dict[str, Any]:
    """Two-sample Mann-Whitney / Wilcoxon rank-sum with direction x minus y."""
    a, b = clean_values(x), clean_values(y)
    n1, n2 = len(a), len(b)
    out: dict[str, Any] = {"method": "Mann-Whitney U (Wilcoxon rank-sum)", "alternative": alternative,
                           "n1": n1, "n2": n2, "alpha": alpha}
    if n1 < 1 or n2 < 1:
        out.update({"p_value": None, "note": "empty group"})
        return out
    u1, mu, var, rrb, tie_term = _rank_test_stats(a, b)
    out.update({"U1": u1, "U2": n1 * n2 - u1, "U": min(u1, n1 * n2 - u1),
                "rank_biserial": rrb, "probability_superiority": (rrb + 1.0) / 2.0,
                "ties_present": bool(tie_term > 0)})
    exact_ok = (n1 <= 20 and n2 <= 20 and tie_term == 0)
    if _sstats is not None:
        try:
            # Older/newer SciPy accept method; two-sided symmetric.
            res = _sstats.mannwhitneyu(a, b, alternative=alternative, method="auto", use_continuity=True)
            out.update({"p_value": clamp(float(res.pvalue), 0.0, 1.0), "statistic": float(res.statistic),
                        "test_variant": "scipy_auto" + ("_exact" if exact_ok else "_asymptotic"),
                        "backend": f"scipy {SCIPY_VERSION}"})
            p = out["p_value"]
            out["significant_at_alpha"] = p < alpha
            return out
        except Exception as exc:
            out["fallback_reason"] = f"scipy MW failed: {type(exc).__name__}"
    if exact_ok:
        # Dynamic programme over counts of U; no ties => exact conditional null.
        dp: list[list[list[int]]] = [[[0] * (n1 * n2 + 1) for _ in range(n2 + 1)] for _ in range(n1 + 1)]
        for i in range(n1 + 1):
            for j in range(n2 + 1):
                if i == 0 or j == 0:
                    dp[i][j][0] = 1
                else:
                    for u in range(n1 * n2 + 1):
                        v = dp[i - 1][j][u - j] if u >= j else 0
                        v += dp[i][j - 1][u]
                        dp[i][j][u] = v
        counts = dp[n1][n2]
        total = math.comb(n1 + n2, n1)
        obs = int(round(u1))
        if alternative == "two-sided":
            left = sum(counts[:obs + 1]) / total
            right = sum(counts[obs:]) / total
            p = min(1.0, 2.0 * min(left, right))
        elif alternative == "greater":
            p = sum(counts[obs:]) / total
        else:
            p = sum(counts[:obs + 1]) / total
        out.update({"p_value": clamp(p, 0.0, 1.0), "test_variant": "exact_dp", "backend": "stdlib"})
    else:
        if var <= 0:
            p = 1.0
            out["test_variant"] = "degenerate_all_tied"
        else:
            z = (u1 - mu) / math.sqrt(var)
            # Continuity correction towards the null; for two-sided it affects |z|.
            z_cc = max(0.0, abs(z) - 0.5 / math.sqrt(var)) * (1 if z >= 0 else -1)
            if alternative == "two-sided":
                p = normal_two_sided_p(z_cc)
            elif alternative == "greater":
                p = normal_sf(z_cc)
            else:
                p = 1.0 - normal_sf(z_cc)
            out.update({"z": z, "test_variant": "asymptotic_normal_with_tie_and_continuity_correction",
                        "backend": "stdlib"})
        out["p_value"] = clamp(p, 0.0, 1.0)
    out["significant_at_alpha"] = out["p_value"] < alpha
    return out


def wilcoxon_signed_rank(diffs: Sequence[float], alternative: str = "two-sided",
                         alpha: float = 0.05) -> dict[str, Any]:
    """Wilcoxon signed-rank test on paired differences, dropping exact zeros."""
    d = clean_values(diffs)
    zeros = sum(1 for x in d if x == 0)
    nz = [x for x in d if x != 0]
    n = len(nz)
    out: dict[str, Any] = {"method": "Wilcoxon signed-rank", "alternative": alternative, "alpha": alpha,
                           "n_pairs": len(d), "n_nonzero": n, "n_zero_differences": zeros}
    if n == 0:
        out.update({"p_value": None, "note": "all paired differences are zero; test not informative"})
        return out
    # Effect size and signed rank sums are defined independently of the backend
    # used for the p-value, so compute them on both paths.
    r_abs, ties = ranks([abs(x) for x in nz])
    w_pos = math.fsum(rr for rr, x in zip(r_abs, nz) if x > 0)
    w_neg = math.fsum(rr for rr, x in zip(r_abs, nz) if x < 0)
    mean_w = n * (n + 1) / 4.0
    var_w = n * (n + 1) * (2 * n + 1) / 24.0 - math.fsum(t * (t + 1) * (2 * t + 1) for t in ties) / 48.0
    out.update({"W_plus": w_pos, "W_minus": w_neg,
                "rank_biserial_matched": (w_pos - w_neg) / (w_pos + w_neg) if (w_pos + w_neg) > 0 else 0.0})
    if _sstats is not None:
        try:
            res = _sstats.wilcoxon(nz, alternative=alternative, zero_method="wilcox", correction=False)
            p = float(res.pvalue)
            out.update({"p_value": clamp(p, 0.0, 1.0), "statistic": float(res.statistic),
                        "backend": f"scipy {SCIPY_VERSION}", "test_variant": "scipy_auto"})
            out["significant_at_alpha"] = p < alpha
            return out
        except Exception as exc:
            out["fallback_reason"] = f"scipy signed-rank failed: {type(exc).__name__}"
    if var_w <= 0:
        p = 1.0
    else:
        z = (w_pos - mean_w) / math.sqrt(var_w)
        if alternative == "two-sided":
            p = normal_two_sided_p(z)
        elif alternative == "greater":
            p = normal_sf(z)
        else:
            p = 1.0 - normal_sf(z)
    out.update({"p_value": clamp(p, 0.0, 1.0), "test_variant": "asymptotic_normal_fallback",
                "backend": "stdlib"})
    out["significant_at_alpha"] = out["p_value"] < alpha
    return out


def one_way_anova(groups: Sequence[Sequence[float]], alpha: float = 0.05) -> dict[str, Any]:
    gs = [clean_values(g) for g in groups]
    k = len(gs)
    ns = [len(g) for g in gs]
    n = sum(ns)
    out: dict[str, Any] = {"method": "One-way ANOVA", "k": k, "n": n, "alpha": alpha}
    if k < 2 or n <= k:
        out["note"] = "need >=2 groups and n>k"
        return out
    grand = math.fsum(math.fsum(g) for g in gs) / n
    means = [mean(g) for g in gs]
    ssb = math.fsum(ni * (mi - grand) ** 2 for ni, mi in zip(ns, means))
    ssw = math.fsum(math.fsum((x - mi) ** 2 for x in g) for g, mi in zip(gs, means))
    df1, df2 = k - 1, n - k
    msb, msw = ssb / df1, ssw / df2
    sst = ssb + ssw
    out.update({"df1": df1, "df2": df2, "ss_between": ssb, "ss_within": ssw, "ss_total": sst,
                "ms_between": msb, "ms_within": msw})
    if msw <= 0:
        out.update({"F": (float("inf") if ssb > 0 else 0.0), "p_value": (0.0 if ssb > 0 else 1.0),
                    "parametric_test_valid": False, "note": "zero within-group variance"})
    else:
        f = msb / msw
        out.update({"F": f, "p_value": f_sf(f, df1, df2), "parametric_test_valid": True})
    eta2 = ssb / sst if sst > 0 else 0.0
    omega2 = (ssb - df1 * msw) / (sst + msw) if (sst + msw) > 0 else 0.0
    out.update({"eta_squared": eta2, "omega_squared": clamp(omega2, -1.0, 1.0),
                "epsilon_squared": max(0.0, (ssb - df1 * msw) / sst) if sst > 0 else 0.0})
    out["significant_at_alpha"] = out["p_value"] < alpha
    return out


def welch_anova(groups: Sequence[Sequence[float]], alpha: float = 0.05) -> dict[str, Any]:
    gs = [clean_values(g) for g in groups]
    k = len(gs)
    ns = [len(g) for g in gs]
    n = sum(ns)
    means = [mean(g) for g in gs]
    vs = [variance(g) for g in gs]
    out: dict[str, Any] = {"method": "Welch heteroscedastic one-way ANOVA", "k": k, "n": n, "alpha": alpha}
    if k < 2 or any(ni < 2 for ni in ns) or any(v <= 0 for v in vs):
        out["note"] = "each group needs n>=2 and positive variance"
        return out
    w = [ni / vi for ni, vi in zip(ns, vs)]
    wsum = math.fsum(w)
    xw = math.fsum(wi * mi for wi, mi in zip(w, means)) / wsum
    lam = math.fsum((1 - wi / wsum) ** 2 / (ni - 1) for wi, ni in zip(w, ns))
    a = (k - 1) * (1 + 2 * (k - 2) / (k * k - 1) * lam)
    numerator = math.fsum(wi * (mi - xw) ** 2 for wi, mi in zip(w, means)) / (k - 1)
    f = numerator / (1 + 2 * (k - 2) / (k * k - 1) * lam)
    df1 = k - 1
    df2 = (k * k - 1) / (3 * lam) if lam > 0 else 0.0
    out.update({"F": f, "df1": df1, "df2": df2, "p_value": f_sf(f, df1, df2) if df2 > 0 else None,
                "weights": w, "weighted_grand_mean": xw})
    grand = math.fsum(math.fsum(g) for g in gs) / n
    sst = math.fsum((x - grand) ** 2 for g in gs for x in g)
    ssb = math.fsum(ni * (mi - grand) ** 2 for ni, mi in zip(ns, means))
    out["eta_squared_effect"] = ssb / sst if sst > 0 else 0.0
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def kruskal_wallis(groups: Sequence[Sequence[float]], alpha: float = 0.05) -> dict[str, Any]:
    gs = [clean_values(g) for g in groups]
    ns = [len(g) for g in gs]
    k = len(gs)
    n = sum(ns)
    out: dict[str, Any] = {"method": "Kruskal-Wallis H", "k": k, "n": n, "alpha": alpha}
    if k < 2 or any(ni < 1 for ni in ns):
        out["note"] = "need >=2 nonempty groups"
        return out
    allv = [x for g in gs for x in g]
    r, ties = ranks(allv)
    pos = 0
    sums = []
    for ni in ns:
        sums.append(math.fsum(r[pos:pos + ni]))
        pos += ni
    h = 12.0 / (n * (n + 1.0)) * math.fsum(s * s / ni for s, ni in zip(sums, ns)) - 3.0 * (n + 1.0)
    tie_term = math.fsum(t ** 3 - t for t in ties)
    if tie_term > 0 and n > 1:
        h /= (1.0 - tie_term / (n ** 3 - n))
    h = max(0.0, h)
    eps2 = max(0.0, (h - k + 1.0) / (n - k)) if n > k else None
    out.update({"H": h, "df": k - 1, "p_value": chi2_sf(h, k - 1), "epsilon_squared": eps2,
                "ties_present": bool(tie_term > 0),
                "group_mean_ranks": {str(i): s / ni for i, (s, ni) in enumerate(zip(sums, ns))}})
    if _sstats is not None:
        try:
            res = _sstats.kruskal(*gs)
            out["scipy_H"] = float(res.statistic)
            out["scipy_p_value"] = clamp(float(res.pvalue) if math.isfinite(float(res.pvalue)) else 0.0, 0.0, 1.0)
        except Exception:
            pass
    out["significant_at_alpha"] = out["p_value"] < alpha
    return out


def fisher_exact_2x2(table: Sequence[Sequence[int]], alternative: str = "two-sided") -> float:
    a, b = int(table[0][0]), int(table[0][1])
    c, d = int(table[1][0]), int(table[1][1])
    row1, row2 = a + b, c + d
    col1 = a + c
    n = row1 + row2
    lo, hi = max(0, col1 - row2), min(row1, col1)
    denom = math.comb(n, col1)

    def prob(x: int) -> float:
        return math.comb(row1, x) * math.comb(row2, col1 - x) / denom

    p_obs = prob(a)
    probs = [prob(x) for x in range(lo, hi + 1)]
    if alternative == "two-sided":
        return clamp(sum(p for p in probs if p <= p_obs * (1.0 + 1e-12)), 0.0, 1.0)
    if alternative == "greater":
        return clamp(sum(prob(x) for x in range(a, hi + 1)), 0.0, 1.0)
    return clamp(sum(prob(x) for x in range(lo, a + 1)), 0.0, 1.0)


def wilson_interval(k: int, n: int, confidence: float = 0.95) -> list[float] | None:
    if n <= 0:
        return None
    z = z_critical(confidence)
    p = k / n
    den = 1 + z * z / n
    ctr = (p + z * z / (2 * n)) / den
    rad = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [clamp(ctr - rad, 0.0, 1.0), clamp(ctr + rad, 0.0, 1.0)]
