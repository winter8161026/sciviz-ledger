"""Statistical procedures with explicit estimands and effect-size conventions.

All location differences use the order supplied by the caller:
positive = first level minus second level (or first contrast minus reference).
"""
from __future__ import annotations

import math
import random
from typing import Any, Sequence

from . import numeric as nm


def _pval(p: float | None) -> float | None:
    if p is None or not math.isfinite(p):
        return None
    return nm.clamp(float(p), 0.0, 1.0)


def _tail_p(t: float, df: float, alternative: str) -> float:
    if alternative == "two-sided":
        return nm.t_two_sided_p(t, df)
    if alternative == "greater":
        return nm.t_sf(t, df)
    if alternative == "less":
        return nm.t_cdf(t, df)
    raise ValueError(f"unsupported alternative: {alternative}")


def _noncentral_t_ci(t_obs: float, df: int, neff: float, confidence: float = 0.95,
                    scale: float = 1.0) -> tuple[list[float] | None, str]:
    """CI for d from inversion of the non-central t distribution.

    t_obs = d_hat*sqrt(neff), and under a population d the statistic follows
    non-central t(df, ncp=d*sqrt(neff)). Returns CI on d*scale.
    """
    if nm._sstats is None or df < 1 or neff <= 0 or not math.isfinite(t_obs):
        d = t_obs / math.sqrt(neff) if neff > 0 else float("nan")
        se = math.sqrt(1.0 / neff + d * d / (2.0 * df)) if df > 0 else float("nan")
        if not math.isfinite(se) or se < 0:
            return None, "unavailable"
        z = nm.z_critical(confidence)
        return [(d - z * se) * scale, (d + z * se) * scale], "normal_approximation_fallback"
    cdf = nm._sstats.nct.cdf
    tail_hi = confidence  # target 1-alpha/2
    tail_lo = 1.0 - confidence

    def solve(target: float) -> float:
        lo, hi = t_obs - 1.0, t_obs + 1.0
        for _ in range(80):
            if cdf(t_obs, df, lo) >= target:
                break
            lo -= max(1.0, abs(lo) * 0.5)
        for _ in range(80):
            if cdf(t_obs, df, hi) <= target:
                break
            hi += max(1.0, abs(hi) * 0.5)
        for _ in range(100):
            mid = (lo + hi) / 2.0
            if cdf(t_obs, df, mid) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    try:
        nlo = solve(tail_hi)
        nhi = solve(tail_lo)
        lo = nlo / math.sqrt(neff) * scale
        hi = nhi / math.sqrt(neff) * scale
        return [min(lo, hi), max(lo, hi)], f"noncentral_t_inversion({confidence:.0%})"
    except Exception:
        d = t_obs / math.sqrt(neff)
        se = math.sqrt(1.0 / neff + d * d / (2.0 * df))
        z = nm.z_critical(confidence)
        return [(d - z * se) * scale, (d + z * se) * scale], "normal_approximation_fallback"


def _hedges_j(df: int) -> float:
    if df <= 0:
        return float("nan")
    try:
        return math.exp(math.lgamma(df / 2.0) - 0.5 * math.log(df / 2.0) - math.lgamma((df - 1.0) / 2.0))
    except (ValueError, OverflowError):
        return 1.0 - 3.0 / (4.0 * df - 1.0)


def _standardized_mean_difference(a: Sequence[float], b: Sequence[float],
                                   confidence: float = 0.95) -> dict[str, Any]:
    n1, n2 = len(a), len(b)
    df = n1 + n2 - 2
    if n1 < 2 or n2 < 2 or df < 1:
        return {"cohens_d": None, "hedges_g": None}
    v1, v2 = nm.variance(a), nm.variance(b)
    sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
    if sp2 <= 0:
        return {"cohens_d": None, "hedges_g": None, "note": "pooled variance is zero"}
    sp = math.sqrt(sp2)
    diff = nm.mean(a) - nm.mean(b)
    d = diff / sp
    j = _hedges_j(df)
    g = d * j
    neff = n1 * n2 / (n1 + n2)
    ci_d, method = _noncentral_t_ci(d * math.sqrt(neff), df, neff, confidence, scale=1.0)
    ci_g = [x * j for x in ci_d] if ci_d is not None else None
    return {
        "cohens_d": d,
        "hedges_g": g,
        "hedges_j": j,
        "pooled_sd": sp,
        "ci_cohens_d": ci_d,
        "ci_hedges_g": ci_g,
        "ci_method": method,
        "direction": "first minus second divided by pooled SD (positive means first group higher)",
    }


def student_t_two_sample(a: Sequence[float], b: Sequence[float], confidence: float = 0.95,
                         alpha: float = 0.05, alternative: str = "two-sided") -> dict[str, Any]:
    n1, n2 = len(a), len(b)
    out: dict[str, Any] = {"method": "Student pooled-variance two-sample t-test", "alternative": alternative,
                           "confidence_level": confidence, "alpha": alpha, "n1": n1, "n2": n2}
    if n1 < 2 or n2 < 2:
        out.update({"p_value": None, "note": "each group needs n>=2"})
        return out
    m1, m2 = nm.mean(a), nm.mean(b)
    v1, v2 = nm.variance(a), nm.variance(b)
    df = n1 + n2 - 2
    sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
    se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
    diff = m1 - m2
    tc = nm.t_ppf(0.5 + confidence / 2.0, df)
    out.update({"mean_1": m1, "mean_2": m2, "sd_1": math.sqrt(v1), "sd_2": math.sqrt(v2),
                "mean_difference": diff, "standard_error": se, "df": df,
                "ci_mean_difference": [diff - tc * se, diff + tc * se] if se > 0 else None})
    if se <= 0:
        out.update({"t": None, "p_value": None, "testable": False,
                    "note": "zero standard error (both groups constant); t-test undefined"})
    else:
        t = diff / se
        out.update({"t": t, "p_value": _pval(_tail_p(t, df, alternative)), "testable": True})
    out["effect_size"] = _standardized_mean_difference(a, b, confidence)
    out["variance_ratio"] = (v1 / v2) if v2 > 0 else None
    out["significant_at_alpha"] = bool(out.get("p_value") is not None and out["p_value"] < alpha)
    return out


def welch_t_two_sample(a: Sequence[float], b: Sequence[float], confidence: float = 0.95,
                       alpha: float = 0.05, alternative: str = "two-sided") -> dict[str, Any]:
    n1, n2 = len(a), len(b)
    out: dict[str, Any] = {"method": "Welch unequal-variance two-sample t-test", "alternative": alternative,
                           "confidence_level": confidence, "alpha": alpha, "n1": n1, "n2": n2}
    if n1 < 2 or n2 < 2:
        out.update({"p_value": None, "note": "each group needs n>=2"})
        return out
    m1, m2 = nm.mean(a), nm.mean(b)
    v1, v2 = nm.variance(a), nm.variance(b)
    s1, s2 = v1 / n1, v2 / n2
    se = math.sqrt(s1 + s2)
    diff = m1 - m2
    if s1 + s2 <= 0:
        out.update({"mean_difference": diff, "standard_error": 0.0, "p_value": None, "testable": False,
                    "note": "zero standard error (both groups constant); Welch test undefined",
                    "ci_mean_difference": None})
        return out
    df = (s1 + s2) ** 2 / ((s1 * s1) / (n1 - 1) + (s2 * s2) / (n2 - 1))
    t = diff / se
    tc = nm.t_ppf(0.5 + confidence / 2.0, df)
    out.update({"mean_1": m1, "mean_2": m2, "sd_1": math.sqrt(v1), "sd_2": math.sqrt(v2),
                "mean_difference": diff, "standard_error": se, "df": df, "t": t,
                "p_value": _pval(_tail_p(t, df, alternative)),
                "ci_mean_difference": [diff - tc * se, diff + tc * se],
                "variance_ratio": (v1 / v2) if v2 > 0 else None,
                "testable": True})
    out["effect_size"] = _standardized_mean_difference(a, b, confidence)
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def one_sample_t(xs: Sequence[float], mu: float = 0.0, confidence: float = 0.95,
                  alpha: float = 0.05, alternative: str = "two-sided") -> dict[str, Any]:
    n = len(xs)
    out: dict[str, Any] = {"method": "One-sample t-test", "alternative": alternative,
                           "confidence_level": confidence, "alpha": alpha, "n": n, "null_mean": mu}
    if n < 2:
        out.update({"p_value": None, "note": "n>=2 required"})
        return out
    m, s = nm.mean(xs), nm.sd(xs)
    se = s / math.sqrt(n)
    df = n - 1
    tc = nm.t_ppf(0.5 + confidence / 2.0, df)
    out.update({"mean": m, "sd": s, "standard_error": se, "mean_difference": m - mu, "df": df,
                "ci_mean": [m - tc * se, m + tc * se] if se > 0 else None})
    if se <= 0:
        out.update({"t": None, "p_value": None, "testable": False, "note": "zero sample SD"})
        return out
    t = (m - mu) / se
    out.update({"t": t, "p_value": _pval(_tail_p(t, df, alternative)), "testable": True})
    d = (m - mu) / s
    ci_d, method = _noncentral_t_ci(d * math.sqrt(n), df, n, confidence)
    out["effect_size"] = {"cohens_dz": d, "ci_cohens_dz": ci_d, "ci_method": method,
                          "direction": "(mean - null_mean) / sample SD"}
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def paired_t(diffs: Sequence[float], confidence: float = 0.95, alpha: float = 0.05,
             alternative: str = "two-sided") -> dict[str, Any]:
    n = len(diffs)
    out: dict[str, Any] = {"method": "Paired t-test on within-pair differences", "alternative": alternative,
                           "confidence_level": confidence, "alpha": alpha, "n_pairs": n}
    if n < 2:
        out.update({"p_value": None, "note": "n>=2 pairs required"})
        return out
    m, s = nm.mean(diffs), nm.sd(diffs)
    se = s / math.sqrt(n)
    df = n - 1
    tc = nm.t_ppf(0.5 + confidence / 2.0, df)
    out.update({"mean_difference": m, "sd_difference": s, "standard_error": se, "df": df,
                "ci_mean_difference": [m - tc * se, m + tc * se] if se > 0 else None})
    if se <= 0:
        out.update({"t": None, "p_value": None, "testable": False, "note": "zero SD of paired differences"})
        return out
    t = m / se
    out.update({"t": t, "p_value": _pval(_tail_p(t, df, alternative)), "testable": True})
    dz = m / s
    ci_dz, method = _noncentral_t_ci(dz * math.sqrt(n), df, n, confidence)
    out["effect_size"] = {"cohens_dz": dz, "ci_cohens_dz": ci_dz, "ci_method": method,
                          "direction": "mean paired difference / SD of paired differences"}
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def _perfect_direction(r: float, alternative: str) -> bool:
    if alternative == "two-sided":
        return abs(r) == 1.0
    if alternative == "greater":
        return r == 1.0
    return r == -1.0


def correlation(xs: Sequence[float], ys: Sequence[float], method: str = "pearson",
                confidence: float = 0.95, alpha: float = 0.05, alternative: str = "two-sided",
                bootstrap_seed: int = 20261219, bootstrap_B: int = 999) -> dict[str, Any]:
    n = len(xs)
    out: dict[str, Any] = {"method": method, "n": n, "confidence_level": confidence, "alpha": alpha,
                           "alternative": alternative}
    if n < 3:
        out.update({"p_value": None, "note": "n>=3 required"})
        return out
    if method == "kendall":
        c = d = tx = ty = 0
        for i in range(n):
            for j in range(i + 1, n):
                dx = xs[i] - xs[j]
                dy = ys[i] - ys[j]
                if dx == 0 and dy == 0:
                    continue
                if dx == 0:
                    tx += 1
                elif dy == 0:
                    ty += 1
                elif dx * dy > 0:
                    c += 1
                else:
                    d += 1
        denom = math.sqrt((c + d + tx) * (c + d + ty))
        r = (c - d) / denom if denom > 0 else float("nan")
        var = 2.0 * (2.0 * n + 5.0) / (9.0 * n * (n - 1.0))
        z = r / math.sqrt(var) if var > 0 else float("nan")
        out.update({"statistic": r, "statistic_name": "Kendall tau-b", "tau_b": r,
                    "concordant": c, "discordant": d, "p_value": _pval(nm.normal_two_sided_p(z)),
                    "test_variant": "normal_approximation_tau_b", "ci": None})
        out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
        return out
    if method == "spearman":
        rx, _ = nm.ranks(xs)
        ry, _ = nm.ranks(ys)
        r = nm.pearson(rx, ry)
        stat_name = "Spearman rho"
    elif method == "pearson":
        r = nm.pearson(xs, ys)
        stat_name = "Pearson r"
    else:
        raise ValueError("correlation method must be pearson, spearman or kendall")
    if not math.isfinite(r):
        out.update({"statistic": None, "statistic_name": stat_name, "p_value": None,
                    "note": "zero variance in one variable", "testable": False})
        return out
    r = nm.clamp(r, -1.0, 1.0)
    out.update({"statistic": r, "statistic_name": stat_name, "r_squared": r * r})
    if abs(r) >= 1.0:
        out.update({"t": None, "df": n - 2, "p_value": 0.0 if _perfect_direction(r, alternative) else 1.0,
                    "ci": None, "test_variant": "perfect_rank_or_linear_association"})
        out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
        return out
    df = n - 2
    t = r * math.sqrt(df / max(1e-300, 1.0 - r * r))
    p = _tail_p(t, df, alternative)
    out.update({"t": t, "df": df, "p_value": _pval(p), "testable": True})
    if method == "pearson":
        if n > 3:
            z = math.atanh(r)
            se = 1.0 / math.sqrt(n - 3.0)
            zc = nm.z_critical(confidence)
            out.update({"ci": [math.tanh(z - zc * se), math.tanh(z + zc * se)],
                        "ci_method": "Fisher_z", "ci_level": confidence})
        else:
            out.update({"ci": None, "ci_method": "not_available_n_equals_3"})
    else:
        rng = random.Random(bootstrap_seed)
        boot: list[float] = []
        for _ in range(bootstrap_B):
            idx = [rng.randrange(n) for _ in range(n)]
            bx = [xs[i] for i in idx]
            by = [ys[i] for i in idx]
            brx, _ = nm.ranks(bx)
            bry, _ = nm.ranks(by)
            val = nm.pearson(brx, bry)
            if math.isfinite(val):
                boot.append(val)
        if boot:
            lo_q = (1.0 - confidence) / 2.0
            out.update({"ci": [nm.quantile(boot, lo_q), nm.quantile(boot, 1.0 - lo_q)],
                        "ci_method": "percentile_bootstrap_pairs", "bootstrap_resamples": bootstrap_B,
                        "seed": bootstrap_seed, "ci_level": confidence})
        else:
            out.update({"ci": None, "ci_method": "bootstrap_failed"})
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def contingency(row_labels: Sequence[Any], col_labels: Sequence[Any], row_order: Sequence[Any] | None = None,
                col_order: Sequence[Any] | None = None, confidence: float = 0.95, alpha: float = 0.05,
                bootstrap_seed: int = 20261219, bootstrap_B: int = 999) -> dict[str, Any]:
    row_order = list(row_order) if row_order else sorted(set(row_labels), key=lambda x: (str(type(x)), str(x)))
    col_order = list(col_order) if col_order else sorted(set(col_labels), key=lambda x: (str(type(x)), str(x)))
    ri = {v: i for i, v in enumerate(row_order)}
    ci = {v: i for i, v in enumerate(col_order)}
    table = [[0 for _ in col_order] for _ in row_order]
    for rv, cv in zip(row_labels, col_labels):
        if rv in ri and cv in ci:
            table[ri[rv]][ci[cv]] += 1
    n = sum(sum(row) for row in table)
    nr, nc = len(row_order), len(col_order)
    out: dict[str, Any] = {"row_variable_levels": row_order, "column_variable_levels": col_order,
                           "observed_counts": table, "n": n, "alpha": alpha, "confidence_level": confidence}
    if n == 0 or nr < 2 or nc < 2:
        out.update({"p_value": None, "note": "need a nonempty table with at least two rows and columns"})
        return out
    row_tot = [sum(row) for row in table]
    col_tot = [sum(table[i][j] for i in range(nr)) for j in range(nc)]
    expected = [[row_tot[i] * col_tot[j] / n for j in range(nc)] for i in range(nr)]
    chi2 = math.fsum((table[i][j] - expected[i][j]) ** 2 / expected[i][j]
                     for i in range(nr) for j in range(nc) if expected[i][j] > 0)
    df = (nr - 1) * (nc - 1)
    min_expected = min(min(row) for row in expected)
    frac_lt5 = sum(1 for i in range(nr) for j in range(nc) if expected[i][j] < 5) / (nr * nc)
    assumptions_ok = min_expected >= 1 and frac_lt5 <= 0.2
    out.update({"expected_counts": expected, "min_expected_count": min_expected,
                "fraction_expected_lt5": frac_lt5, "df": df, "pearson_chi_square": chi2,
                "chi_square_assumptions_satisfied": assumptions_ok})
    if nr == 2 and nc == 2:
        a, b, c, d = table[0][0], table[0][1], table[1][0], table[1][1]
        p1, p2 = a / row_tot[0], c / row_tot[1]
        out.update({"probability_row1": p1, "probability_row2": p2, "risk_difference": p1 - p2})
        zero = min(a, b, c, d) == 0
        aa, bb, cc, dd = (x + 0.5 for x in (a, b, c, d)) if zero else (a, b, c, d)
        or_value = (aa * dd) / (bb * cc)
        log_or = math.log(or_value)
        se_log = math.sqrt(1 / aa + 1 / bb + 1 / cc + 1 / dd)
        zc = nm.z_critical(confidence)
        out["odds_ratio"] = {"estimate": or_value, "ci": [math.exp(log_or - zc * se_log), math.exp(log_or + zc * se_log)],
                             "ci_method": "Woolf_normal_log_OR", "haldane_anscombe_0.5_correction": zero,
                             "direction": "odds(row1,col1)/odds(row2,col1); >1 means higher odds of column1 in row1"}
        if min_expected < 5:
            p = nm.fisher_exact_2x2(table, "two-sided")
            out.update({"method": "Fisher exact test (2x2)", "p_value": _pval(p),
                        "alternative": "two-sided", "test_variant": "fisher_exact"})
        else:
            chi2_yates = math.fsum((max(0.0, abs(table[i][j] - expected[i][j]) - 0.5) ** 2) / expected[i][j]
                                   for i in range(2) for j in range(2) if expected[i][j] > 0)
            p = nm.chi2_sf(chi2_yates, 1)
            out.update({"method": "Pearson chi-square with Yates continuity correction (2x2)",
                        "p_value": _pval(p), "yates_chi_square": chi2_yates,
                        "uncorrected_chi_square_p_value": nm.chi2_sf(chi2, 1),
                        "test_variant": "pearson_chi_square_yates"})
        out["effect_size_type"] = "Cramer's V and odds ratio (2x2)"
    else:
        if assumptions_ok:
            out.update({"method": "Pearson chi-square test of independence", "p_value": _pval(nm.chi2_sf(chi2, df)),
                        "test_variant": "pearson_chi_square_asymptotic"})
        else:
            mc_B = max(4999, bootstrap_B)
            rng = random.Random(bootstrap_seed)
            pooled_cols = list(col_labels)
            count_ge = 0
            valid_draws = 0
            for _ in range(mc_B):
                rng.shuffle(pooled_cols)
                tab = [[0] * nc for _ in range(nr)]
                for rv, cv in zip(row_labels, pooled_cols):
                    tab[ri[rv]][ci[cv]] += 1
                stat = math.fsum((tab[i][j] - expected[i][j]) ** 2 / expected[i][j]
                                 for i in range(nr) for j in range(nc) if expected[i][j] > 0)
                if stat >= chi2 - 1e-12:
                    count_ge += 1
                valid_draws += 1
            p_mc = (count_ge + 1) / (valid_draws + 1)
            out.update({"method": "Monte-Carlo permutation chi-square (small expected counts)",
                        "p_value": _pval(p_mc), "test_variant": "monte_carlo_permutation",
                        "resamples": valid_draws, "seed": bootstrap_seed,
                        "note": "asymptotic chi-square assumption not met; permutation p reported"})
        out["effect_size_type"] = "Cramer's V"
    denom = n * (min(nr, nc) - 1)
    v = math.sqrt(max(0.0, chi2) / denom) if denom > 0 else None
    out.update({"cramers_v": v})
    if v is not None and bootstrap_B > 0:
        rng = random.Random(bootstrap_seed + 7)
        totals = [(i, j, table[i][j]) for i in range(nr) for j in range(nc) if table[i][j] > 0]
        boot: list[float] = []
        for _ in range(bootstrap_B):
            counts = [0] * len(totals)
            for _ in range(n):
                pick = rng.randrange(n)
                acc = 0
                which = 0
                for k, (_, _, cnt) in enumerate(totals):
                    acc += cnt
                    if pick < acc:
                        which = k
                        break
                counts[which] += 1
            bt = [[0] * nc for _ in range(nr)]
            for (i, j, _), cnt in zip(totals, counts):
                bt[i][j] = cnt
            rt = [sum(row) for row in bt]
            ct = [sum(bt[i][j] for i in range(nr)) for j in range(nc)]
            stat = 0.0
            for i in range(nr):
                for j in range(nc):
                    e = rt[i] * ct[j] / n
                    if e > 0:
                        stat += (bt[i][j] - e) ** 2 / e
            boot.append(math.sqrt(stat / denom))
        if boot:
            lo_q = (1.0 - confidence) / 2.0
            out["cramers_v_ci"] = [nm.quantile(boot, lo_q), nm.quantile(boot, 1.0 - lo_q)]
            out["cramers_v_ci_method"] = "multinomial_percentile_bootstrap"
            out["cramers_v_bootstrap_resamples"] = bootstrap_B
            out["cramers_v_bootstrap_seed"] = bootstrap_seed + 7
    out["significant_at_alpha"] = bool(out["p_value"] is not None and out["p_value"] < alpha)
    return out


def _mat_inverse(a: Sequence[Sequence[float]]) -> list[list[float]] | None:
    n = len(a)
    m = [list(map(float, row)) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            m[col], m[pivot] = m[pivot], m[col]
        pv = m[col][col]
        m[col] = [v / pv for v in m[col]]
        for r in range(n):
            if r == col:
                continue
            f = m[r][col]
            if f != 0:
                m[r] = [vr - f * vc for vr, vc in zip(m[r], m[col])]
    return [row[n:] for row in m]


def _ols_core(y: Sequence[float], X: Sequence[Sequence[float]]) -> dict[str, Any]:
    n, p = len(y), len(X[0])
    xtx = [[math.fsum(X[i][j] * X[i][k] for i in range(n)) for k in range(p)] for j in range(p)]
    xty = [math.fsum(X[i][j] * y[i] for i in range(n)) for j in range(p)]
    inv = _mat_inverse(xtx)
    if inv is None:
        raise ValueError("design matrix is singular (constant predictor or exact collinearity)")
    beta = [math.fsum(inv[j][k] * xty[k] for k in range(p)) for j in range(p)]
    fitted = [math.fsum(X[i][j] * beta[j] for j in range(p)) for i in range(n)]
    resid = [y[i] - fitted[i] for i in range(n)]
    sse = math.fsum(e * e for e in resid)
    ybar = nm.mean(y)
    sst = math.fsum((v - ybar) ** 2 for v in y)
    ssr = sst - sse
    df_res = n - p
    mse = sse / df_res if df_res > 0 else float("nan")
    se = [math.sqrt(max(0.0, mse * inv[j][j])) if df_res > 0 and mse >= 0 else float("nan") for j in range(p)]
    return {"n": n, "p": p, "beta": beta, "se": se, "fitted": fitted, "resid": resid,
            "sse": sse, "sst": sst, "ssr": ssr, "df_res": df_res, "mse": mse, "xtx_inv": inv}


def linear_regression(y: Sequence[float], predictors: dict[str, Sequence[float]],
                      confidence: float = 0.95, alpha: float = 0.05, seed: int = 20261219,
                      bootstrap_B: int = 999) -> dict[str, Any]:
    names = list(predictors)
    n = len(y)
    k = len(names)
    out: dict[str, Any] = {"method": "Ordinary least squares linear regression with intercept",
                           "n": n, "predictors": names, "alpha": alpha, "confidence_level": confidence}
    if k == 0 or n <= k + 1:
        out.update({"testable": False, "note": "need at least one predictor and n>k+1"})
        return out
    X = [[1.0] + [predictors[name][i] for name in names] for i in range(n)]
    try:
        fit = _ols_core(y, X)
    except ValueError as exc:
        out.update({"testable": False, "note": str(exc)})
        return out
    p = fit["p"]
    df_res = fit["df_res"]
    tc = nm.t_ppf(0.5 + confidence / 2.0, df_res)
    coefs: list[dict[str, Any]] = []
    for j, name in enumerate(["intercept"] + names):
        b, s = fit["beta"][j], fit["se"][j]
        if s > 0 and math.isfinite(s):
            t = b / s
            pv = nm.t_two_sided_p(t, df_res)
            ci = [b - tc * s, b + tc * s]
        else:
            t, pv, ci = None, None, None
        coefs.append({"term": name, "coefficient": b, "std_error": s, "t": t, "p_value": _pval(pv),
                      "df": df_res, "ci": ci, "significant_at_alpha": bool(pv is not None and pv < alpha)})
        if j > 0:
            sd_x = nm.sd(predictors[name])
            sd_y = nm.sd(y)
            coefs[-1]["standardized_beta"] = b * sd_x / sd_y if sd_y > 0 and sd_x > 0 else None
    out["coefficients"] = coefs
    r2 = fit["ssr"] / fit["sst"] if fit["sst"] > 0 else 0.0
    adj = 1.0 - (1.0 - r2) * (n - 1) / df_res if df_res > 0 else None
    out.update({"r_squared": r2, "adjusted_r_squared": adj,
                "f_squared": r2 / (1.0 - r2) if r2 < 1 else None,
                "rmse": math.sqrt(fit["mse"]) if fit["mse"] >= 0 else None,
                "residual_df": df_res, "ss_residual": fit["sse"], "ss_total": fit["sst"],
                "ss_regression": fit["ssr"]})
    if fit["mse"] > 0 and k > 0:
        fstat = (fit["ssr"] / k) / fit["mse"]
        out.update({"f_statistic": fstat, "df_model": k, "df_residual": df_res,
                    "f_p_value": _pval(nm.f_sf(fstat, k, df_res))})
    else:
        out.update({"f_statistic": None, "f_p_value": None})
    out["testable"] = True
    try:
        nt = nm.normality_test(fit["resid"], alpha)
    except Exception:
        nt = {"normal_at_alpha": None, "note": "residual normality unavailable"}
    out["residual_normality"] = nt
    e2 = [e * e for e in fit["resid"]]
    try:
        aux = _ols_core(e2, X)
        r2aux = aux["ssr"] / aux["sst"] if aux["sst"] > 0 else 0.0
        lm = n * r2aux
        bp_p = nm.chi2_sf(lm, k)
        out["breusch_pagan"] = {"LM": lm, "df": k, "p_value": _pval(bp_p),
                                  "heteroscedasticity_at_alpha": bool(bp_p < alpha) if math.isfinite(bp_p) else None}
    except Exception:
        out["breusch_pagan"] = None
    vifs: dict[str, float | None] = {}
    for i, name in enumerate(names):
        if k == 1:
            vifs[name] = 1.0
            continue
        others = [[1.0] + [predictors[o][r] for o in names if o != name] for r in range(n)]
        try:
            aux = _ols_core(predictors[name], others)
            rj2 = aux["ssr"] / aux["sst"] if aux["sst"] > 0 else 0.0
            vifs[name] = 1.0 / (1.0 - rj2) if rj2 < 1.0 - 1e-12 else None
        except Exception:
            vifs[name] = None
    out["vif"] = vifs
    h = [math.fsum(X[i][a] * math.fsum(fit["xtx_inv"][a][b] * X[i][b] for b in range(p)) for a in range(p))
         for i in range(n)]
    if fit["mse"] > 0:
        cooks = [None if h[i] >= 1.0 else fit["resid"][i] ** 2 / (p * fit["mse"]) * h[i] / ((1.0 - h[i]) ** 2)
                 for i in range(n)]
    else:
        cooks = [None] * n
    out["influence_diagnostics"] = {
        "cooks_distance_threshold_4_over_n": 4.0 / n,
        "high_leverage_rule": "2p/n",
        "cooks_distance_gt_threshold_row_ids": [i + 1 for i, c in enumerate(cooks) if c is not None and c > 4.0 / n],
        "leverage_gt_2p_over_n_row_ids": [i + 1 for i, hi in enumerate(h) if hi > 2.0 * p / n],
        "note": "screening diagnostics only; no observation was removed"
    }
    out["significant_at_alpha"] = bool(out.get("f_p_value") is not None and out["f_p_value"] < alpha)
    return out


def adjust_family(p_values: Sequence[float | None]) -> dict[str, Any]:
    """Holm step-down adjusted p-values and Benjamini-Hochberg q-values."""
    m = sum(p is not None for p in p_values)
    indexed = [(i, p) for i, p in enumerate(p_values) if p is not None]
    ordered = sorted(indexed, key=lambda t: (t[1], t[0]))
    holm: list[float | None] = [None] * len(p_values)
    bh: list[float | None] = [None] * len(p_values)
    running = 0.0
    for rank, (i, p) in enumerate(ordered, start=1):
        val = min(1.0, (m - rank + 1) * p)
        running = max(running, val)
        holm[i] = running
    running = 1.0
    for rank in range(m, 0, -1):
        i, p = ordered[rank - 1]
        val = min(1.0, p * m / rank)
        running = min(running, val)
        bh[i] = running
    return {"m": m, "holm": holm, "bh": bh, "method": "Holm step-down and Benjamini-Hochberg"}
