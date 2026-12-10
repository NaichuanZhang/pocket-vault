"""Money saved over 10 years by pocket-vault, by library size: one chart against iCloud+, one against Google One.

Writes docs/img/savings-vs-icloud.png and docs/img/savings-vs-google-one.png.

saved(size) = 10 years of the cheapest plan that fits `size`  -  10 years of pocket-vault at `size`
pocket-vault = S3 Deep Archive storage + index in S3 Standard + one-time upload + phone power.
All assumptions are the constants below and are printed on the charts. Run:  python3 docs/cost_10yr.py
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

YEARS = 10
YOU_GB = 45                      # marked on the chart: library today
MAX_GB = 600
# (largest library the plan holds in GB, $/month, plan name)
ICLOUD = [(5, 0, "free 5 GB"), (50, 0.99, "50 GB · $0.99/mo"), (200, 2.99, "200 GB · $2.99/mo"),
          (2000, 9.99, "2 TB · $9.99/mo")]
GOOGLE = [(15, 0, "free 15 GB"), (100, 1.99, "100 GB · $1.99/mo"), (200, 2.99, "200 GB · $2.99/mo"),
          (2000, 9.99, "2 TB · $9.99/mo")]
DA_GB_MO = 0.00099               # S3 Glacier Deep Archive
INDEX_GB, STD_GB_MO = 0.2, 0.023  # thumbnails + catalog in S3 Standard
UPLOAD_ONCE = 0.50               # first-upload PUT requests
PHONE_W, KWH = 2.5, 0.30         # phone on the charger 24/7
POWER_YR = PHONE_W * 24 * 365 / 1000 * KWH

SURF, TXT, TXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#2e2e2e"
BLUE, ORANGE = "#338ced", "#e76624"   # validated categorical slots 1 and 2 (dark, surface #191919)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img")


def plan_cost(tiers, gb):
    return next(p for cap, p, _ in tiers if gb <= cap) * 12 * YEARS


def vault_cost(gb):
    return (gb * DA_GB_MO + INDEX_GB * STD_GB_MO) * 12 * YEARS + UPLOAD_ONCE + POWER_YR * YEARS


def esc(t):  # matplotlib treats $ as math mode
    return t.replace("$", "\\$")


def chart(tiers, service, color, fname):
    x = np.linspace(0.5, MAX_GB, 2400)
    y = np.array([plan_cost(tiers, g) - vault_cost(g) for g in x])

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12})
    fig, ax = plt.subplots(figsize=(11, 6), dpi=150)
    fig.patch.set_facecolor(SURF)
    ax.set_facecolor(SURF)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.grid(axis="y", color=GRID, lw=1)
    ax.set_axisbelow(True)
    ax.tick_params(colors=TXT2, length=0)

    ax.axhline(0, color=TXT2, lw=1)
    ax.text(MAX_GB - 4, 22, "break-even", color=TXT2, fontsize=9.5, ha="right")
    ax.fill_between(x, 0, y, where=y > 0, step="post", color=color, alpha=0.12, lw=0)
    ax.plot(x, y, color=color, lw=2.5, drawstyle="steps-post", solid_joinstyle="miter")

    # one label per plan step: the plan you'd need on that step
    lo = 0
    for cap, _, name in tiers:
        hi = min(cap, MAX_GB)
        if hi <= lo:
            break
        if hi - lo >= 40:   # skip steps too narrow to hold a label
            mid = (lo + hi) / 2
            v = plan_cost(tiers, mid) - vault_cost(mid)
            if not (lo < YOU_GB <= cap):   # the step you're on is named in the callout instead
                ax.text(mid, v + 40, esc(name), color=TXT2, fontsize=9.5, ha="center")
        lo = cap

    # your library
    v = plan_cost(tiers, YOU_GB) - vault_cost(YOU_GB)
    ax.axvline(YOU_GB, color=TXT2, lw=1, ls=":")
    ax.plot([YOU_GB], [v], "o", ms=9, color=color, mec=SURF, mew=2, zorder=5)
    word = "saved" if v >= 0 else "extra cost"
    cur = next(n for cap, _, n in tiers if YOU_GB <= cap)
    ax.annotate(esc(f"you today (~{YOU_GB} GB):\n${abs(v):,.0f} {word}\nvs. {service}\n{cur}"), xy=(YOU_GB, v), xytext=(YOU_GB + 12, 640),
                color=TXT, fontsize=11, weight="bold", va="bottom", linespacing=1.3,
                arrowprops=dict(arrowstyle="-", color=TXT2, lw=1))

    top = 1300
    ax.set_xlim(0, MAX_GB)
    ax.set_ylim(-200, top)
    ax.set_xticks(range(0, MAX_GB + 1, 100))
    ax.set_xticklabels([f"{v} GB" for v in range(0, MAX_GB + 1, 100)], color=TXT2)
    ax.set_yticks(range(0, top + 1, 200))
    ax.set_yticklabels([esc(f"${v:,}") for v in range(0, top + 1, 200)], color=TXT2)
    ax.set_xlabel("size of your photo library", color=TXT2)
    ax.set_ylabel("money saved over 10 years (USD)", color=TXT2)

    fig.text(0.07, 0.94, f"Money saved over 10 years vs. {service}", color=TXT, fontsize=16, weight="bold")
    fig.text(0.07, 0.895, esc(f"10 years of the {service} plan your library needs, minus 10 years of pocket-vault "
                              "(phone + S3 Deep Archive)."), color=TXT2, fontsize=11)
    fig.text(0.07, 0.025, esc(
        f"US list prices, Dec 2026, monthly billing, held flat for 10 years. pocket-vault: S3 Deep Archive ${DA_GB_MO}/GB-mo, "
        f"0.2 GB index in S3 Standard, ${UPLOAD_ONCE:.2f} upload,\n"
        f"phone power {PHONE_W} W at ${KWH}/kWh (${POWER_YR * YEARS:.0f} over 10 years). Excludes the phone itself "
        "(already owned) and restore fees (a Bulk restore of 100 GB is about $9)."), color=TXT2, fontsize=8.5)
    plt.subplots_adjust(left=0.09, right=0.97, top=0.85, bottom=0.17)
    path = os.path.join(OUT, fname)
    fig.savefig(path, facecolor=SURF)
    plt.close(fig)
    print(f"{fname}: at {YOU_GB} GB {v:,.0f}; at 200 GB {plan_cost(tiers, 200) - vault_cost(200):,.0f}; "
          f"at {MAX_GB} GB {y[-1]:,.0f}")


chart(ICLOUD, "iCloud+", BLUE, "savings-vs-icloud.png")
chart(GOOGLE, "Google One", ORANGE, "savings-vs-google-one.png")
