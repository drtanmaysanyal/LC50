"""Probit analysis for LC50 (port of the JavaScript calculator).

Maximum-likelihood probit analysis of mortality vs log10 concentration
(iteratively reweighted least squares, Finney's approach), Abbott correction
for control mortality, chi-square goodness of fit, Fieller (fiducial) limits.
"""
import math
import re

import numpy as np
from scipy.stats import chi2, norm, t as tdist

LC_LEVELS = [10, 25, 50, 75, 90, 95, 99]
EXAMPLE = "0.5, 20, 1\n1, 20, 4\n2, 20, 9\n4, 20, 15\n8, 20, 19"


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
def parse_text(text):
    """Parse 'concentration, exposed, dead' lines.

    Returns (doses, errors, control). A line with concentration 0 is treated
    as the control group. Duplicate concentrations are merged.
    """
    merged, errs, ctrl = {}, [], None
    for i, line in enumerate((text or "").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        parts = [p for p in re.split(r"[\s,;]+", line) if p != ""]
        try:
            vals = [float(p) for p in parts]
        except ValueError:
            vals = []
        if len(vals) != 3 or any((not math.isfinite(v)) or v < 0 for v in vals):
            errs.append(f"Line {i} needs three numbers: concentration, exposed, dead")
            continue
        c, n, d = vals
        if n < 1 or d > n or n != int(n) or d != int(d):
            errs.append(f"Line {i}: exposed and dead must be whole numbers, dead cannot exceed exposed")
            continue
        n, d = int(n), int(d)
        if c == 0:
            ctrl = {"n": n, "d": d}
            continue
        o = merged.setdefault(c, {"conc": c, "n": 0, "d": 0})
        o["n"] += n
        o["d"] += d
    doses = sorted(merged.values(), key=lambda o: o["conc"])
    return doses, errs, ctrl


def df_to_text(df):
    """Convert a 3-column DataFrame (conc, exposed, dead) to parseable text."""
    lines = []
    for _, r in df.iterrows():
        vals = list(r.values[:3])
        if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals):
            if all(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals):
                continue  # fully empty row
        lines.append(", ".join(str(v) for v in vals))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------
def analyze(doses, ctrl=None):
    k = len(doses)
    if k < 3:
        return {"error": "Enter at least 3 concentrations."}
    c = ctrl["d"] / ctrl["n"] if ctrl and ctrl.get("n", 0) > 0 else 0.0
    if c >= 1:
        return {"error": "All control animals died. The test is not valid."}

    rows = []
    for o in doses:
        p0 = o["d"] / o["n"]
        p = max(0.0, (p0 - c) / (1 - c))
        rows.append({"conc": o["conc"], "x": math.log10(o["conc"]),
                     "n": o["n"], "dead": o["d"], "p": p})

    if sum(1 for r in rows if 1e-9 < r["p"] < 1 - 1e-9) < 2:
        return {"error": "At least 2 concentrations must kill some but not all animals "
                         "(between 0% and 100%). With fewer, the curve cannot be fitted."}

    # starting values: unweighted regression on empirical probits
    sw = sx = sy = sxx = sxy = 0.0
    for r in rows:
        pc = min(1 - 0.5 / r["n"], max(0.5 / r["n"], r["p"]))
        z = norm.ppf(pc)
        sw += 1; sx += r["x"]; sy += z; sxx += r["x"] ** 2; sxy += r["x"] * z
    b = (sxy - sx * sy / sw) / (sxx - sx * sx / sw)
    a = (sy - b * sx) / sw

    W = []
    for _ in range(300):
        sw = sx = sy = sxx = sxy = 0.0
        W = []
        for r in rows:
            eta = a + b * r["x"]
            P = min(1 - 1e-12, max(1e-12, norm.cdf(eta)))
            ph = math.exp(-eta * eta / 2) / math.sqrt(2 * math.pi)
            w = r["n"] * ph * ph / (P * (1 - P))
            y = eta + (r["p"] - P) / ph if ph >= 1e-14 else eta
            if ph < 1e-14:
                w = 0.0
            W.append(w)
            sw += w; sx += w * r["x"]; sy += w * y
            sxx += w * r["x"] ** 2; sxy += w * r["x"] * y
        denom = sxx - sx * sx / sw if sw else 0
        if not sw or not denom:
            return {"error": "The curve could not be fitted."}
        nb = (sxy - sx * sy / sw) / denom
        na = (sy - nb * sx) / sw
        dlt = abs(na - a) + abs(nb - b)
        a, b = na, nb
        if (not math.isfinite(a)) or (not math.isfinite(b)) or abs(b) > 1e4:
            return {"error": "The curve could not be fitted (the data jump from 0% to 100% too sharply)."}
        if dlt < 1e-11:
            break

    if not b > 0:
        return {"error": "Mortality does not increase with concentration, so an LC50 cannot be estimated."}

    xbar = sx / sw
    Sxx = sum(W[i] * (r["x"] - xbar) ** 2 for i, r in enumerate(rows))

    chi = 0.0
    for r in rows:
        P = min(1 - 1e-12, max(1e-12, norm.cdf(a + b * r["x"])))
        r["fit"] = P
        r["probit_obs"] = 5 + norm.ppf(r["p"]) if 1e-9 < r["p"] < 1 - 1e-9 else None
        chi += r["n"] * (r["p"] - P) ** 2 / (P * (1 - P))

    df = k - 2
    pchi = float(chi2.sf(chi, df))
    hetero = pchi < 0.05
    h = chi / df if hetero else 1.0
    tt = float(tdist.ppf(0.975, df)) * math.sqrt(h) if hetero else 1.96
    g = tt * tt / (b * b * Sxx)

    def lc(pc):
        xp = (norm.ppf(pc / 100) - a) / b
        est = 10 ** xp
        if g >= 1:
            return {"xp": xp, "est": est, "lo": float("nan"), "hi": float("nan")}
        d = xp - xbar
        ctr = xp + g / (1 - g) * d
        half = tt / (b * (1 - g)) * math.sqrt((1 - g) / sw + d * d / Sxx)
        return {"xp": xp, "est": est, "lo": 10 ** (ctr - half), "hi": 10 ** (ctr + half)}

    LC = {p: lc(p) for p in LC_LEVELS}

    warnings = []
    if c > 0.1:
        warnings.append(f"Control mortality is {c * 100:.0f}%. Tests with control mortality above 10% are usually considered invalid.")
    if hetero:
        warnings.append(f"The data fit the line poorly (chi-square P = {pchi:.3f}). Limits were widened with a heterogeneity factor.")
    if g >= 1:
        warnings.append("The slope is not significant, so 95% limits cannot be calculated.")
    if k < 4:
        warnings.append("Few concentrations were used. More concentrations give more reliable limits.")

    return {"rows": rows, "a": a, "b": b, "xbar": xbar, "Sxx": Sxx, "sw": sw,
            "se": math.sqrt(h / Sxx), "chi": chi, "df": df, "pchi": pchi,
            "hetero": hetero, "h": h, "tt": tt, "g": g, "LC": LC, "c": c,
            "warnings": warnings}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def fc(x):
    """Format a concentration-like number."""
    if x is None or not math.isfinite(x):
        return "-"
    if x >= 1e5 or x < 1e-3:
        return f"{x:.2e}"
    return f"{float(f'{x:.3g}'):g}"


def f3(x):
    return "-" if x is None or not math.isfinite(x) else f"{x:.3f}"


def equation(res):
    s = f"Probit Y = {5 + res['a']:.3f} + {res['b']:.3f} x log10(concentration)"
    if res["c"] > 0:
        s += f". Abbott correction applied (control mortality {res['c'] * 100:.1f}%)."
    return s


def summary_dict(res):
    """JSON-safe summary of an analysis (NaN -> None) for storing in Supabase."""
    def clean(v):
        v = float(v)
        return None if not math.isfinite(v) else v
    return {
        "lc": {str(p): {"est": clean(v["est"]), "lo": clean(v["lo"]), "hi": clean(v["hi"])}
               for p, v in res["LC"].items()},
        "a": float(res["a"]), "b": float(res["b"]), "se": float(res["se"]),
        "chi": float(res["chi"]), "df": int(res["df"]), "pchi": float(res["pchi"]),
        "hetero": bool(res["hetero"]), "control_mortality": float(res["c"]),
        "warnings": res["warnings"],
    }
