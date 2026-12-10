"""10-year cumulative cost of keeping a photo library, three ways. Writes docs/img/cost-10yr.png.

Assumptions are the constants below and are printed on the chart. Change them for your own library:
    python3 docs/cost_10yr.py
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

START_GB = 45          # library today (iCloud + Google, before dedupe)
GROWTH_GB_YR = 10      # new photos/videos per year
YEARS = 10
GOOGLE_ONE_YR = 1.99 * 12               # 100 GB plan, kept as-is
ICLOUD_TIERS = [(5, 0), (50, 0.99 * 12), (200, 2.99 * 12), (2000, 9.99 * 12)]
DA_GB_MO = 0.00099                      # S3 Glacier Deep Archive, us-west-2
INDEX_YR = 0.2 * 0.023 * 12             # 0.2 GB index in S3 Standard
UPLOAD_ONCE = 0.50                      # first-upload PUT requests
PHONE_W, KWH = 2.5, 0.30                # phone on the charger 24/7, $/kWh
POWER_YR = PHONE_W * 24 * 365 / 1000 * KWH

# monthly simulation so plan jumps land where the library crosses a limit
months = np.arange(0, YEARS * 12 + 1)
gb = START_GB + GROWTH_GB_YR * months / 12


def icloud_mo(g):
    return next(p for cap, p in ICLOUD_TIERS if g <= cap) / 12


both = np.concatenate([[0], np.cumsum([icloud_mo(g) + GOOGLE_ONE_YR / 12 for g in gb[1:]])])
icloud_only = np.concatenate([[0], np.cumsum([icloud_mo(g) for g in gb[1:]])])
vault = np.concatenate([[0], UPLOAD_ONCE + np.cumsum([g * DA_GB_MO + (INDEX_YR + POWER_YR) / 12 for g in gb[1:]])])
yrs = months / 12

SURF, TXT, TXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#2e2e2e"
# validated categorical order (dark, surface #191919): blue, orange, green
C = ["#338ced", "#e76624", "#00a888"]
series = [
    (both, "Keep both (iCloud+ and Google One)", "-"),
    (icloud_only, "iCloud+ only", "-"),
    (vault, "pocket-vault (phone + S3 Deep Archive)", (0, (6, 3))),
]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12})
fig, ax = plt.subplots(figsize=(11, 6.2), dpi=150)
fig.patch.set_facecolor(SURF)
ax.set_facecolor(SURF)
for s in ax.spines.values():
    s.set_visible(False)
ax.grid(axis="y", color=GRID, lw=1)
ax.set_axisbelow(True)
ax.tick_params(colors=TXT2, length=0)

for (y, _, ls), c in zip(series, C):
    ax.plot(yrs, y, color=c, lw=2.5, ls=ls, solid_joinstyle="round")
    ax.plot([YEARS], [y[-1]], "o", ms=9, color=c, mec=SURF, mew=2, zorder=5)
    ax.text(YEARS + 0.15, y[-1], f"\\${y[-1]:,.0f}", color=TXT, fontsize=13, weight="bold", va="center")

# year markers 1, 5 for the two subscription lines and the vault line
for yr in (1, 5):
    i = yr * 12
    for (y, _, _), c in zip(series, C):
        ax.plot([yr], [y[i]], "o", ms=6, color=c, mec=SURF, mew=1.5, zorder=4)
ax.text(5, both[60] + 22, f"\\${both[60]:,.0f}", color=TXT2, fontsize=10, ha="center")
ax.text(5, icloud_only[60] + 22, f"\\${icloud_only[60]:,.0f}", color=TXT2, fontsize=10, ha="center")
ax.text(5, vault[60] + 22, f"\\${vault[60]:,.0f}", color=TXT2, fontsize=10, ha="center")

save = both[-1] - vault[-1]
ax.annotate("", xy=(YEARS - 0.35, vault[-1] + 8), xytext=(YEARS - 0.35, both[-1] - 8),
            arrowprops=dict(arrowstyle="<->", color=TXT2, lw=1))
ax.text(YEARS - 0.5, (icloud_only[-1] + vault[-1]) / 2 - 20, f"saves \\${save:,.0f}\nover 10 years", color=TXT, fontsize=11,
        ha="right", va="center")

ax.set_xlim(0, YEARS + 1.1)
top = np.ceil(both[-1] / 100) * 100 + 50
ax.set_ylim(0, top)
ax.set_xticks(range(0, YEARS + 1))
ax.set_xticklabels(["now"] + [f"yr {i}" for i in range(1, YEARS + 1)], color=TXT2)
ax.set_yticks(range(0, int(top) + 1, 100))
ax.set_yticklabels([f"\\${v}" for v in range(0, int(top) + 1, 100)], color=TXT2)
ax.set_ylabel("total spent (USD, cumulative)", color=TXT2)

fig.text(0.06, 0.95, "What 10 years of photo storage costs", color=TXT, fontsize=16, weight="bold")
fig.text(0.06, 0.905, f"Library starts at {START_GB} GB and grows {GROWTH_GB_YR} GB a year. iCloud jumps from the 50 GB to the "
         f"200 GB plan as soon as it no longer fits.", color=TXT2, fontsize=11)
h = [Line2D([], [], color=c, lw=2.5, ls=ls) for (_, _, ls), c in zip(series, C)]
ax.legend(h, [lab for _, lab, _ in series], loc="lower left", bbox_to_anchor=(-0.01, 1.0), frameon=False,
          labelcolor=TXT, fontsize=10.5, ncol=3)
fig.text(0.06, 0.02,
         f"US list prices, Dec 2026, held flat (no price rises modelled). pocket-vault line includes S3 storage (\\${DA_GB_MO}/GB-mo), "
         f"a 0.2 GB index in S3 Standard,\n"
         f"\\${UPLOAD_ONCE:.2f} one-time upload and phone power ({PHONE_W} W at \\${KWH}/kWh = \\${POWER_YR:.2f}/yr); it assumes recent photos fit iCloud's free 5 GB.\n"
         "Excludes the phone itself (already owned) and restore fees (Bulk restore of 100 GB ≈ \\$9.25).",
         color=TXT2, fontsize=8.5)
plt.subplots_adjust(left=0.08, right=0.9, top=0.8, bottom=0.16)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img", "cost-10yr.png")
fig.savefig(out, facecolor=SURF)
print(out, f"both={both[-1]:.0f} icloud={icloud_only[-1]:.0f} vault={vault[-1]:.0f}")
