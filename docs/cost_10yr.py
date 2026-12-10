"""Money saved over 10 years by pocket-vault, by library size. Writes docs/img/cost-10yr.png.

saved(size) = 10 years of the cheapest cloud plan that fits `size`  -  10 years of pocket-vault at `size`
pocket-vault = S3 Deep Archive storage + index in S3 Standard + one-time upload + phone power.
All assumptions are the constants below and are printed on the chart. Run:  python3 docs/cost_10yr.py
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

YEARS = 10
YOU_GB = 45                      # marked on the chart: library today
ICLOUD = [(5, 0), (50, 0.99), (200, 2.99), (2000, 9.99), (6000, 29.99)]       # (GB, $/month)
GOOGLE = [(15, 0), (100, 1.99), (200, 2.99), (2000, 9.99), (5000, 24.99)]
DA_GB_MO = 0.00099               # S3 Glacier Deep Archive
INDEX_GB, STD_GB_MO = 0.2, 0.023  # thumbnails + catalog in S3 Standard
UPLOAD_ONCE = 0.50               # first-upload PUT requests
PHONE_W, KWH = 2.5, 0.30         # phone on the charger 24/7
POWER_YR = PHONE_W * 24 * 365 / 1000 * KWH


def plan(tiers, gb):
    return next(p for cap, p in tiers if gb <= cap) * 12 * YEARS


def vault(gb):
    return (gb * DA_GB_MO + INDEX_GB * STD_GB_MO) * 12 * YEARS + UPLOAD_ONCE + POWER_YR * YEARS


x = np.linspace(1, 600, 1200)
s_icloud = np.array([plan(ICLOUD, g) - vault(g) for g in x])
s_google = np.array([plan(GOOGLE, g) - vault(g) for g in x])
s_both = np.array([plan(ICLOUD, g) + plan(GOOGLE, g) - vault(g) for g in x])

SURF, TXT, TXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#2e2e2e"
# validated categorical order (dark, surface #191919): blue, orange, green
C = ["#338ced", "#e76624", "#00a888"]
series = [
    (s_both, "vs. paying for both (library in iCloud+ and Google One)"),
    (s_icloud, "vs. iCloud+ only"),
    (s_google, "vs. Google One only"),
]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12})
fig, ax = plt.subplots(figsize=(11, 6.4), dpi=150)
fig.patch.set_facecolor(SURF)
ax.set_facecolor(SURF)
for s in ax.spines.values():
    s.set_visible(False)
ax.grid(axis="y", color=GRID, lw=1)
ax.set_axisbelow(True)
ax.tick_params(colors=TXT2, length=0)

ax.axhline(0, color=TXT2, lw=1)
ax.text(598, 25, "break-even", color=TXT2, fontsize=9.5, ha="right")
for (y, _), c, lw, ls in zip(series, C, (2.5, 4, 2), ("-", "-", (0, (5, 3)))):
    ax.plot(x, y, color=c, lw=lw, ls=ls, drawstyle="steps-post", solid_joinstyle="miter")

# today's library: dots on the lines, values in one callout (keeps labels off the lines)
ax.axvline(YOU_GB, color=TXT2, lw=1, ls=":")
vals = [np.interp(YOU_GB, x, y) for y, _ in series]
for v, c in zip(vals, C):
    ax.plot([YOU_GB], [v], "o", ms=8, color=c, mec=SURF, mew=2, zorder=5)
CX, CY = 240, 1900
ax.text(CX, CY, f"At your ~{YOU_GB} GB, over 10 years you save:", color=TXT, fontsize=11, va="top")
for i, (v, c, name) in enumerate(zip(vals, C, ["vs. paying for both (today)", "vs. iCloud+ only", "vs. Google One only"])):
    yy = CY - 170 - i * 150
    ax.plot([CX + 6], [yy], "o", ms=8, color=c, mec=SURF, mew=2)
    ax.text(CX + 16, yy, f"\\${v:,.0f}", color=TXT, fontsize=12, weight="bold", va="center")
    ax.text(CX + 64, yy, name, color=TXT2, fontsize=10.5, va="center")

# direct labels at the right edge (iCloud+ and Google One cost the same above 200 GB)
ax.text(606, series[0][0][-1], "Both", color=TXT, fontsize=11, va="center")
ax.text(606, series[1][0][-1], "iCloud+ or\nGoogle One\n(same price)", color=TXT, fontsize=10, va="center")

ax.set_xlim(0, 600)
ax.set_ylim(-200, 2400)
ax.set_xticks(range(0, 601, 100))
ax.set_xticklabels([f"{v} GB" for v in range(0, 601, 100)], color=TXT2)
ax.set_yticks(range(0, 2401, 400))
ax.set_yticklabels([f"\\${v:,}" for v in range(0, 2401, 400)], color=TXT2)
ax.set_xlabel("size of your photo library", color=TXT2)
ax.set_ylabel("money saved over 10 years (USD)", color=TXT2)

fig.text(0.06, 0.95, "How much pocket-vault saves over 10 years, by library size", color=TXT, fontsize=16,
         weight="bold")
fig.text(0.06, 0.905, "Saved = 10 years of the cloud plan your library needs, minus 10 years of phone + S3 Deep "
         "Archive. Steps are plan limits.", color=TXT2, fontsize=11)
h = [Line2D([], [], color=c, lw=lw, ls=ls) for c, lw, ls in zip(C, (2.5, 4, 2), ("-", "-", (0, (5, 3))))]
ax.legend(h, [lab for _, lab in series], loc="lower left", bbox_to_anchor=(-0.01, 1.0), frameon=False,
          labelcolor=TXT, fontsize=10.5, ncol=3)
fig.text(0.06, 0.02,
         "US list prices, Dec 2026, monthly billing, held flat for 10 years. pocket-vault side: S3 Deep Archive \\$0.00099/GB-mo, "
         "0.2 GB index in S3 Standard,\n"
         f"\\${UPLOAD_ONCE:.2f} one-time upload, phone power {PHONE_W} W at \\${KWH}/kWh (\\${POWER_YR * YEARS:.0f} over 10 years). "
         "Assumes recent photos fit the free tiers (iCloud 5 GB, Google 15 GB).\n"
         "Excludes the phone itself (already owned) and restore fees (a Bulk restore of 100 GB is about \\$9).",
         color=TXT2, fontsize=8.5)
plt.subplots_adjust(left=0.09, right=0.88, top=0.8, bottom=0.18)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img", "cost-10yr.png")
fig.savefig(out, facecolor=SURF)
for (y, lab) in series:
    print(f"{lab}: at {YOU_GB} GB saves ${np.interp(YOU_GB, x, y):,.0f}; at 600 GB ${y[-1]:,.0f}")
