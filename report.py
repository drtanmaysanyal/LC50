"""Charts (matplotlib) and PDF report (reportlab) for LC50 probit results."""
import io
import math
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)
from scipy.stats import norm

from lc50_core import LC_LEVELS, equation, f3, fc

ACCENT = "#1f6f8b"


def make_chart(res, unit="", mode="s", dpi=150):
    """Return PNG bytes. mode 's' = mortality % S-curve, 'p' = probit line."""
    probit = mode == "p"
    m = res["LC"][50]
    xs = [r["x"] for r in res["rows"]] + [math.log10(m["est"])]
    if math.isfinite(m["lo"]):
        xs += [math.log10(m["lo"]), math.log10(m["hi"])]
    x0, x1 = min(xs), max(xs)
    pad = (x1 - x0) * 0.08 or 0.3
    x0 -= pad; x1 += pad

    fig, ax = plt.subplots(figsize=(7, 3.9), dpi=dpi)
    xx = np.linspace(x0, x1, 200)
    z = res["a"] + res["b"] * xx
    yy = (5 + z) if probit else 100 * norm.cdf(z)
    ax.plot(10 ** xx, yy, color=ACCENT, lw=2.4, label="Fitted probit line" if probit else "Fitted curve")

    y50 = 5 if probit else 50
    if math.isfinite(m["lo"]):
        ax.plot([m["lo"], m["hi"]], [y50, y50], color="#e08a00", lw=5, solid_capstyle="butt", label="95% limits")
    ax.plot([10 ** x0, m["est"], m["est"]], [y50, y50, 2 if probit else 0],
            color="#8aa0a8", ls="--", lw=1)

    px = [r["conc"] for r in res["rows"]]
    if probit:
        pts = [(r["conc"], r["probit_obs"]) for r in res["rows"] if r["probit_obs"] is not None]
        if pts:
            ax.scatter(*zip(*pts), color="#16252b", zorder=5, label="Observed (empirical probit)")
        ax.set_ylim(2, 8); ax.set_ylabel("Probit")
    else:
        ax.scatter(px, [r["p"] * 100 for r in res["rows"]], color="#16252b", zorder=5, label="Observed")
        ax.set_ylim(0, 100); ax.set_ylabel("Mortality (%)")

    ax.set_xscale("log")
    ax.set_xlim(10 ** x0, 10 ** x1)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: fc(v)))
    ax.xaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
    ax.set_xlabel(f"Concentration ({unit}, log scale)")
    ax.grid(True, color="#d5dde0", lw=0.7)
    ax.set_title(f"LC50 = {fc(m['est'])} {unit}", loc="left", color=ACCENT, fontsize=11, fontweight="bold")
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def _tbl(data, col_widths=None, header=True, align_right_from=1):
    t = Table(data, colWidths=col_widths, repeatRows=1 if header else 0)
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d5dde0")),
        ("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ACCENT)),
                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    return t


def build_pdf(res, meta, author=None):
    """Build the PDF report and return bytes.

    meta: dict with label, exposure, unit (and optional notes).
    """
    unit = meta.get("unit", "")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"LC50 report - {meta.get('label', '')}", author=author or "LC50 Probit Calculator")
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("H1", parent=ss["Title"], fontSize=18, textColor=colors.HexColor(ACCENT), alignment=0, spaceAfter=2)
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12, textColor=colors.HexColor("#16252b"), spaceBefore=10, spaceAfter=4)
    N = ParagraphStyle("N", parent=ss["Normal"], fontSize=9, leading=12)
    SM = ParagraphStyle("SM", parent=N, fontSize=8, textColor=colors.HexColor("#5d6f76"), leading=10.5)
    WARN = ParagraphStyle("W", parent=N, textColor=colors.HexColor("#8a5a00"))

    m = res["LC"][50]
    story = [Paragraph("LC50 Probit Analysis Report", H1),
             Paragraph(f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}"
                       + (f" by {author}" if author else ""), SM),
             Spacer(1, 6)]

    info = [["Sample / toxicant", meta.get("label", "")],
            ["Exposure", meta.get("exposure", "")],
            ["Concentration unit", unit]]
    if meta.get("notes"):
        info.append(["Notes", meta["notes"]])
    story.append(_tbl([[Paragraph(str(c), N) for c in r] for r in info],
                      col_widths=[45 * mm, 129 * mm], header=False, align_right_from=9))

    story.append(Paragraph("Key results", H2))
    lim = f"{fc(m['lo'])} - {fc(m['hi'])} {unit}" if math.isfinite(m["lo"]) else "not available"
    key = [["LC50", f"{fc(m['est'])} {unit}"],
           ["95% limits (Fieller)", lim],
           ["Slope +/- SE (probit per log10 unit)", f"{f3(res['b'])} +/- {f3(res['se'])}"],
           ["Chi-square (df)", f"{f3(res['chi'])} ({res['df']})"],
           ["Goodness-of-fit P", f3(res["pchi"]) + (" (poor fit, heterogeneity factor used)" if res["hetero"] else "")]]
    story.append(_tbl([[Paragraph(str(c), N) for c in r] for r in key],
                      col_widths=[70 * mm, 104 * mm], header=False, align_right_from=9))

    story.append(Paragraph("Probit regression", H2))
    story.append(Paragraph(equation(res).replace("<", "&lt;"), N))
    story.append(Paragraph(f"Intercept (probit scale, 5 added): {5 + res['a']:.3f}; "
                           f"slope: {res['b']:.3f}; mean log10 concentration (weighted): {res['xbar']:.3f}.", SM))

    for w in res.get("warnings", []):
        story += [Spacer(1, 3), Paragraph("Note: " + w, WARN)]

    story.append(Paragraph("LC values with 95% limits", H2))
    lct = [["LC value", f"Estimate ({unit})", "Lower 95%", "Upper 95%"]]
    for p in LC_LEVELS:
        v = res["LC"][p]
        lct.append([f"LC{p}", fc(v["est"]), fc(v["lo"]), fc(v["hi"])])
    story.append(_tbl(lct, col_widths=[35 * mm, 46 * mm, 46 * mm, 46 * mm]))

    story.append(Paragraph("Observed and fitted data", H2))
    dt = [["Conc.", "log10", "Exposed", "Dead", "Observed %", "Empirical probit", "Fitted %"]]
    for r in res["rows"]:
        dt.append([fc(r["conc"]), f"{r['x']:.3f}", r["n"], r["dead"], f"{r['p'] * 100:.1f}",
                   f"{r['probit_obs']:.2f}" if r["probit_obs"] is not None else "-", f"{r['fit'] * 100:.1f}"])
    story.append(_tbl(dt))
    story.append(Paragraph("Observed % is corrected for control mortality when a control is given. "
                           "Empirical probit = 5 + z of the corrected proportion (undefined at 0% or 100%).", SM))

    for i, mode in enumerate(("s", "p")):
        img = Image(io.BytesIO(make_chart(res, unit, mode)), width=170 * mm, height=170 * mm * 3.9 / 7)
        block = [img, Spacer(1, 6)]
        if i == 0:
            block.insert(0, Paragraph("Charts", H2))
        story.append(KeepTogether(block))

    story.append(Paragraph("Method", H2))
    story.append(Paragraph(
        "Maximum-likelihood probit analysis of mortality against log10 concentration (iteratively reweighted "
        "least squares, Finney's approach). Control mortality is removed with Abbott's formula, "
        "p' = (p - c) / (1 - c), before fitting. Fit is checked with a chi-square test (df = concentrations - 2). "
        "If it is significant (P &lt; 0.05), the limits use a heterogeneity factor (chi-square / df) and a t value. "
        "The 95% limits are Fieller (fiducial) limits. Results are a statistical estimate; report your own "
        "experimental protocol with them.", SM))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#5d6f76"))
        canvas.drawString(18 * mm, 9 * mm, "LC50 Probit Calculator")
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
