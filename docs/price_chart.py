import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SURF, TXT, TXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#2e2e2e"
C = {"icloud": "#338ced", "google": "#e76624", "s3da": "#00a888", "s3ir": "#d28e05"}
x = np.linspace(0, 600, 1201)

def tier(x, tiers):  # tiers: [(max_gb, $/yr)], cheapest tier that fits
    out = np.empty_like(x)
    for i, g in enumerate(x):
        out[i] = next(p for cap, p in tiers if g <= cap)
    return out

icloud = tier(x, [(5, 0), (50, 0.99*12), (200, 2.99*12), (2000, 9.99*12)])
google = tier(x, [(15, 0), (100, 1.99*12), (200, 2.99*12), (400, 4.99*12), (2000, 9.99*12)])
s3da = x * 0.00099 * 12
s3ir = x * 0.004 * 12

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12})
fig, ax = plt.subplots(figsize=(11, 6.2), dpi=150)
fig.patch.set_facecolor(SURF); ax.set_facecolor(SURF)
for s in ax.spines.values(): s.set_visible(False)
ax.grid(axis="y", color=GRID, lw=1); ax.set_axisbelow(True)
ax.tick_params(colors=TXT2, length=0)

ax.plot(x, icloud, color=C["icloud"], lw=4, drawstyle="steps-post", solid_joinstyle="miter")
ax.plot(x, google, color=C["google"], lw=2, drawstyle="steps-post")
ax.plot(x, s3ir, color=C["s3ir"], lw=2, ls=(0, (6, 3)))
ax.plot(x, s3da, color=C["s3da"], lw=2, ls=(0, (6, 3)))

# today's library
NOW = 34
ax.axvline(NOW, color=TXT2, lw=1, ls=":")
ax.text(NOW + 5, 127, "you today: ~34 GB", color=TXT2, fontsize=10.5, va="top")
pts = [("icloud", 11.88), ("google", 0 if NOW <= 15 else 23.88), ("s3ir", NOW*0.048), ("s3da", NOW*0.01188)]
for k, v in [("icloud", 11.88), ("google", 23.88), ("s3ir", NOW*0.048), ("s3da", NOW*0.01188)]:
    ax.plot([NOW], [v], "o", ms=8, color=C[k], mec=SURF, mew=2, zorder=5)
ax.text(NOW + 6, 11.88 + 2.2, "\\$11.88/yr", color=TXT, fontsize=10)
ax.text(NOW + 6, 23.88 + 2.2, "\\$23.88/yr", color=TXT, fontsize=10)
ax.text(NOW + 6, 3.2, "S3: \\$1.63 / \\$0.40 per yr", color=TXT, fontsize=10, bbox=dict(fc=SURF, ec="none", pad=1.5))

# direct labels at right edge
def lab(y, text, k, dy=0):
    ax.text(606, y + dy, text, color=TXT, fontsize=11, va="center")
    ax.plot([598], [y], "o", ms=0)
lab(icloud[-1], "iCloud+", "icloud", 3)
lab(google[-1], "Google One", "google", -3)
lab(s3ir[-1], "S3 Glacier Instant", "s3ir")
lab(s3da[-1], "S3 Deep Archive", "s3da")

ax.set_xlim(0, 600); ax.set_ylim(0, 130)
ax.set_xticks(range(0, 601, 100)); ax.set_xticklabels([f"{v} GB" for v in range(0, 601, 100)], color=TXT2)
ax.set_yticks(range(0, 121, 20)); ax.set_yticklabels([f"${v}" for v in range(0, 121, 20)], color=TXT2)
ax.set_ylabel("cost per year (USD)", color=TXT2)

fig.text(0.06, 0.95, "Yearly cost to store your photos & videos, by library size", color=TXT, fontsize=16, weight="bold")
fig.text(0.06, 0.905, "iCloud & Google jump at plan limits (steps); S3 is pay-per-GB (dashed). "
         "At 34 GB: Deep Archive ≈ 30× cheaper than iCloud 50 GB.", color=TXT2, fontsize=11)
from matplotlib.lines import Line2D
h = [Line2D([], [], color=C["icloud"], lw=2), Line2D([], [], color=C["google"], lw=2),
     Line2D([], [], color=C["s3ir"], lw=2, ls=(0, (6, 3))), Line2D([], [], color=C["s3da"], lw=2, ls=(0, (6, 3)))]
leg = ax.legend(h, ["iCloud+", "Google One", "S3 Glacier Instant Retrieval", "S3 Glacier Deep Archive"],
                loc="lower left", bbox_to_anchor=(-0.01, 1.0), frameon=False, labelcolor=TXT, fontsize=10.5, ncol=4)
fig.text(0.06, 0.02, "US list prices, monthly × 12 (Google annual billing ~16% less). Free tiers: iCloud 5 GB, Google 15 GB (shared with Gmail/Drive). "
         "\nS3: storage only; excludes one-off upload (~\\$0.35) and restore fees. Where iCloud and Google cost the same, the lines overlap.", color=TXT2, fontsize=8.5)
plt.subplots_adjust(left=0.08, right=0.84, top=0.78, bottom=0.14)
fig.savefig(__import__("os").path.join(__import__("os").path.dirname(__file__), "img", "photo-storage-cost.png"), facecolor=SURF)
