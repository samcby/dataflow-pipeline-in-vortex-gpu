"""Plot the matched eight-tile measurements for both workloads."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm, LinearSegmentedColormap
from matplotlib.patches import Rectangle
import numpy as np


here = Path(__file__).resolve().parent
backends = ["simx", "rtlsim"]
projections = {}
with (here.parent / "four_mapping_projection/results/cycles.csv").open() as fp:
    for entry in csv.DictReader(fp):
        if entry["M"] == "256" and entry["seed"] == "1":
            key = entry["backend"], int(entry["K"]), entry["mapping"]
            projections[key] = int(entry["device_cycles"])
chains = {}
with (here / "comparison.csv").open() as fp:
    for entry in csv.DictReader(fp):
        if entry["tiles"] == "8" and entry["seed"] == "1":
            key = entry["backend"], int(entry["input_width"])
            chains[key] = [int(entry[f"Arch{i}"]) for i in range(1, 5)]

fig, axes = plt.subplots(1, 2, figsize=(12.6, 4.75))
fig.subplots_adjust(left=0.18, right=0.98, top=0.80, bottom=0.24, wspace=0.13)
colors = LinearSegmentedColormap.from_list("relative", ["#98D8C5", "#F7F9FA", "#EEA573"])
norm = TwoSlopeNorm(vmin=-0.5, vcenter=0, vmax=4)
labels = ["Two projections   K = 64", "Two projections   K = 256",
          "Two-layer MLP   D = 32", "Two-layer MLP   D = 192"]
for index, (ax, backend) in enumerate(zip(axes, backends)):
    values = [[projections[backend, k, mode] for mode in ("separate", "fused", "intra", "split")]
              for k in (64, 256)] + [chains[backend, d] for d in (32, 192)]
    values = np.asarray(values)
    ratios = values / values[:, 1:2]
    ax.imshow(np.log2(ratios), cmap=colors, norm=norm, aspect="auto")
    for row, cols in enumerate(ratios):
        best = int(np.argmin(cols))
        for col, ratio in enumerate(cols):
            ax.text(col, row, f"{ratio:.2f}×", ha="center", va="center", fontsize=13,
                    weight="bold" if col == best else "normal", color="#132F39")
        ax.add_patch(Rectangle((best-.48, row-.47), .96, .94, fill=False, lw=2, ec="#17795F"))
    ax.set_title(["Timing SimX", "Verilated RTL"][index], loc="left", fontsize=15,
                 fontweight="bold", color="#18323A", pad=11)
    ax.set_xticks(range(4), ["1 · Separate", "2 · Fusion", "3 · Intra-core", "4 · Cross-core"], fontsize=10)
    ax.set_yticks(range(4), labels if index == 0 else [""] * 4, fontsize=10.5)
    ax.set_xticks(np.arange(3) + .5, minor=True)
    ax.set_yticks(np.arange(3) + .5, minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.axhline(1.5, color="#596F76", linewidth=1.2)
    ax.tick_params(axis="both", which="both", length=0, pad=8)
    for spine in ax.spines.values():
        spine.set_visible(False)

fig.suptitle("Device cycles relative to conventional fusion", x=0.019, ha="left",
             fontsize=20, weight="bold", color="#132F39")
fig.text(.019, .105, "8 output tiles per run  ·  Fusion = 1.00× within each workload and backend"
         "  ·  Outline marks the fewest device cycles", fontsize=10.5, color="#304B55")
fig.text(.019, .05, "Timing sums each kernel's device interval, including drain. Arch 1 uses three or six"
         " launches; its between-launch gaps are tabulated in the report.", fontsize=9.5, color="#4A6068")
fig.savefig(here / "four_mapping_cycles.png", dpi=170, facecolor="white")
