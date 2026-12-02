"""Final report figure: e-bike advantage by distance band (five bands) in rain, heat and cold.

Reads the Checkpoint 2 estimates (cp2_distance.py, reports/tables/checkpoint2/dist_c_*.csv): daily
model, e-bike and classic trips of the same distance band compared on the same days (band x date FE).
Each band keeps its own trip mix here; final_distance_fixed_mix.py holds the mix fixed.

Output: figures/final/fig_distance_bands.png
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import config
import plot_style as style

SRC = config.TABLES_DIR / "checkpoint2" / "dist_c_ebike_advantage_by_band.csv"
OUT = config.FIGURES_DIR / "final" / "fig_distance_bands.png"
BANDS = ["lt1", "1_2", "2_3", "3_5", "ge5"]
BAND_LABEL = ["< 1", "1-2", "2-3", "3-5", "≥ 5"]
PANELS = [("rain", "A. Rain day"), ("T_ge32", "B. Hot day (≥ 32 °C / 89.6 °F)"),
          ("T_00_02", "C. Cold day (0-2 °C / 32-35.6 °F)")]


def main():
    style.apply()
    d = pd.read_csv(SRC)
    d = d[(d.spec == "main") & d.band.isin(BANDS)]
    n = pd.read_csv(config.TABLES_DIR / "checkpoint2" / "dist_b_rain_levels.csv").groupby("band").trips.sum()
    share = (n / n.sum()).reindex(BANDS)
    ticks = [f"{b}\n{s:.0%}" for b, s in zip(BAND_LABEL, share)]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), gridspec_kw={"wspace": 0.28})
    x = np.arange(len(BANDS))
    for ax, (w, title) in zip(axes, PANELS):
        for c, color, label, off in ((0, style.MEMBER, "Member", -0.06), (1, style.CASUAL, "Casual", 0.06)):
            q = d[(d.weather == w) & (d.casual == c)].set_index("band").reindex(BANDS)
            ax.fill_between(x + off, q.pct_lo, q.pct_hi, color=color, alpha=0.12, lw=0)
            ax.plot(x + off, q.pct, "-o", color=color, ms=5, lw=1.8, label=label,
                    mec=style.SURFACE, mew=1)
        ax.axhline(0, color=style.TEXT_MUTED, lw=0.8)
        ax.axvline(1.5, color=style.NEUTRAL, lw=0.9, ls="--")
        ax.set_xticks(x, ticks, fontsize=8.5)
        ax.set_xlabel("Straight-line distance (km) and share of trips")
        ax.set_title(title, fontsize=10)
    axes[0].set_ylabel("E-bike advantage (%)")
    axes[0].legend(loc="upper right", fontsize=8.5)
    axes[0].annotate("2 km cut", (1.5, axes[0].get_ylim()[0]), xytext=(4, 4), textcoords="offset points",
                     fontsize=7.5, color=style.TEXT_MUTED)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
