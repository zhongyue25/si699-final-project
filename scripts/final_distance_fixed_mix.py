"""Final report: the e-bike rain advantage across five distance bands with trip type held fixed.

Instructor feedback on Checkpoint 3: go beyond two distance buckets, and control for trip type. This
script reruns the Checkpoint 3 design (cp3_purpose_distance.py) with the five distance bands of
build_hourly_distance.py (< 1, 1-2, 2-3, 3-5, >= 5 km straight-line) instead of short / long.

Model, fit separately per rider type (cells within a rider share no parameters with the other rider,
so this only drops cross-rider covariances, which no quantity here uses):
    cells = context (7; round trips have no A-to-B distance) x bike (2) x band (5) = 70 per rider
    log E[y] = b_cell Rain + g_cell Snow + d_cell Temp | cell x date + cell x hour x daytype x month
SEs clustered by date.

Trip type is controlled by reweighting: band-level effects average the context log effects with
    fixed  the same context weights in every band (the rider's dry-hour trips in that context, summed
           over bands), so bands differ only in distance, not in when / where the trips happen;
    own    each band's own context mix (what a pooled distance model measures).
Done for all purposes together and within each purpose group (commute / midday-night / leisure).
All quantities come from 20,000 draws of the joint rain coefficients.

Outputs: reports/tables/final/fm_estimates.csv, figures/final/fig_distance_fixed_mix.png.
"""

import sys
import warnings

import numpy as np
import pandas as pd

import config
import cp2_common as c2
import cp3_purpose_distance as p3
from cp2_finding4 import add_context

warnings.filterwarnings("ignore")
TAB_DIR = config.TABLES_DIR / "final"
FIG_DIR = config.FIGURES_DIR / "final"
BANDS = ["lt1", "1_2", "2_3", "3_5", "ge5"]
BAND_LABEL = ["< 1", "1-2", "2-3", "3-5", "≥ 5"]
CONTEXTS, PURPOSE, RIDERS = p3.CONTEXTS, p3.PURPOSE, p3.RIDERS
N_SIM = 20_000


def grid(casual, sample="main"):
    """date x hour x context x bike x band for one rider type, zeros filled where the context exists."""
    h = pd.read_parquet(p3.HOURLY_DIST)
    if sample == "main":
        h = h[h.main]
    h = h[(h.band != "round") & (h.casual == casual)].copy()
    cal = c2.load_calendar()[["date", "weekday", "holiday"]]
    h = h.merge(cal, on="date")
    h["weekend"] = ((h.weekday >= 5) | (h.holiday == 1)).astype(np.int8)
    h = add_context(h)
    trips = h.groupby(["date", "hour", "ebike", "band", "context"]).trips.sum()
    g = c2.hourly_grid(["casual", "ebike"], sample=sample).drop(columns="trips")
    g = g[g.casual == casual]
    g = g.merge(pd.DataFrame({"context": CONTEXTS}), how="cross").merge(
        pd.DataFrame({"band": BANDS}), how="cross")
    ok = (((g.context == "night") & (g.block == "night"))
          | (g.context.isin(["am_in", "wd_am"]) & (g.block == "wd_am"))
          | (g.context.isin(["pm_out", "wd_pm"]) & (g.block == "wd_pm"))
          | ((g.context == "wd_mid") & (g.block == "wd_mid"))
          | ((g.context == "we_day") & (g.block == "we_day")))
    g = g[ok].join(trips, on=["date", "hour", "ebike", "band", "context"])
    g["trips"] = g.trips.fillna(0).astype(np.int64)
    g["cell"] = [f"{casual}{b}_{d}_{c}" for b, c, d in zip(g.ebike, g.context, g.band)]
    return g


def estimates(fit, g, casual, rain="exp_rain"):
    names = [f"{rain}__{casual}{b}_{d}_{c}" for b in (0, 1) for c in CONTEXTS for d in BANDS]
    idx = {n: i for i, n in enumerate(names)}
    beta = pd.Series(fit.coef())[names].to_numpy()
    V = pd.DataFrame(fit._vcov, index=fit._coefnames, columns=fit._coefnames).loc[names, names]
    rng = np.random.default_rng(699)
    S = np.vstack([beta, rng.multivariate_normal(beta, V.to_numpy(), size=N_SIM)])  # row 0 = point
    dry = g[g[rain] == 0].groupby(["band", "context"]).trips.sum().unstack("context")

    rows = []

    def put(kind, x, pct=True, **meta):
        f = np.expm1 if pct else (lambda v: v)
        lo, hi = np.quantile(x[1:], [0.025, 0.975])
        rows.append({"kind": kind, "rider": RIDERS[casual], **meta,
                     "est": 100 * f(x[0]) if pct else x[0], "lo": 100 * f(lo) if pct else lo,
                     "hi": 100 * f(hi) if pct else hi,
                     "p": 2 * min((x[1:] > 0).mean(), (x[1:] < 0).mean())})

    groups = {**PURPOSE, "all": CONTEXTS}
    for p, cs in groups.items():
        for mix in ("fixed", "own"):
            if mix == "own" and p != "all":
                continue
            L = {}
            for d in BANDS:
                base = dry[cs].sum() if mix == "fixed" else dry.loc[d, cs]
                w = base / base.sum()
                for b in (0, 1):
                    vec = np.zeros(len(names))
                    for c in cs:
                        vec[idx[f"{rain}__{casual}{b}_{d}_{c}"]] = w[c]
                    L[(b, d)] = S @ vec
            m = dict(purpose=p, mix=mix)
            for d in BANDS:
                put("ebike_adv", L[(1, d)] - L[(0, d)], band=d, **m)
                put("penalty_ratio", L[(1, d)] / L[(0, d)], pct=False, band=d, **m)
                for b in (0, 1):
                    put("rain_effect", L[(b, d)], band=d, bike=p3.BIKES[b], **m)
            adv = np.column_stack([L[(1, d)] - L[(0, d)] for d in BANDS])
            put("ebike_adv_ge5_minus_lt1", adv[:, -1] - adv[:, 0], **m)
            # Least-squares slope of the log advantage on band index (0..4): one number per draw.
            k = np.arange(len(BANDS)) - 2.0
            put("ebike_adv_slope_per_band", adv @ k / (k @ k), **m)
    return pd.DataFrame(rows)


def main():
    TAB_DIR.mkdir(parents=True, exist_ok=True)
    if "--figure-only" in sys.argv:
        figure()
        return
    out = []
    for casual in (0, 1):
        g = grid(casual)
        print(RIDERS[casual], "rows", len(g), "cells", g.cell.nunique(), flush=True)
        fit = p3.fit_model(g)
        out.append(estimates(fit, g, casual))
    est = pd.concat(out, ignore_index=True)
    est.to_csv(TAB_DIR / "fm_estimates.csv", index=False)
    pd.set_option("display.width", 220)
    k = est.kind.isin(["ebike_adv", "ebike_adv_ge5_minus_lt1", "ebike_adv_slope_per_band"])
    print(est[k][["kind", "rider", "purpose", "mix", "band", "est", "lo", "hi", "p"]].round(2)
          .to_string(index=False))
    figure()


def figure():
    """A: pooled over purposes, context mix fixed vs each band's own. B: members within purpose groups."""
    import matplotlib.pyplot as plt

    import plot_style as style

    style.apply()
    e = pd.read_csv(TAB_DIR / "fm_estimates.csv")
    e = e[e.kind == "ebike_adv"]
    x = np.arange(len(BANDS))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.6), gridspec_kw={"wspace": 0.22})

    def line(ax, q, color, label, ls="-", mfc=None, off=0.0, band=True):
        q = q.set_index("band").reindex(BANDS)
        if band:
            ax.fill_between(x + off, q.lo, q.hi, color=color, alpha=0.12, lw=0)
        ax.plot(x + off, q.est, ls, marker="o", color=color, ms=5, lw=1.7, label=label,
                mfc=mfc or color, mec=color)

    for r, color in (("Member", style.MEMBER), ("Casual", style.CASUAL)):
        q = e[(e.rider == r) & (e.purpose == "all")]
        line(a1, q[q.mix == "fixed"], color, f"{r}, trip type fixed")
        line(a1, q[q.mix == "own"], color, f"{r}, each band's own mix", ls="--", mfc=style.SURFACE,
             band=False)
    pcol = {"commute": "#2a78d6", "mixed": "#8a8983", "leisure": "#1baf7a"}
    plab = {"commute": "Commute-type", "mixed": "Midday / night", "leisure": "Leisure-type"}
    for i, p in enumerate(("commute", "mixed", "leisure")):
        q = e[(e.rider == "Member") & (e.purpose == p) & (e.mix == "fixed")]
        line(a2, q, pcol[p], plab[p], off=(i - 1) * 0.07)
    for ax, t in ((a1, "A. All purposes"), (a2, "B. Members, within each purpose group")):
        ax.axhline(0, color=style.TEXT_MUTED, lw=0.8)
        ax.set_xticks(x, BAND_LABEL)
        ax.set_xlabel("Straight-line trip distance (km)")
        ax.set_title(t, fontsize=10)
        ax.legend(fontsize=7.5, loc="best")
    a1.set_ylabel("E-bike advantage in rainy hours (%)")
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_DIR / "fig_distance_fixed_mix.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    sys.exit(main())
