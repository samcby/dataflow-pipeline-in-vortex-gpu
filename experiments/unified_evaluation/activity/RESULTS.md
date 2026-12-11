# Measuring simultaneous DXA and TCU activity

Dual-core configuration using a unified baseline, device binary, matrix M=256, N=128, and two seeds. Each core is responsible for 8 output tiles. Both implementations perform double-buffer prefetching for A/B operations. The conventional fusion is initiated by one of the computation warps and completed within registers using ReLU operations. The core's pipeline also includes a loader warp and a ReLU warp, which communicate through a shared memory slot to complete the output.

## Per-cycle Overlap

Each core performs independent classification within each device cycle. A core is counted as having active TCU activity once it emits at least one non-setup WGMMA computational microoperation during that cycle. Overlapping activities between cores require that the core's DXA worker be simultaneously in the left-open-to-right-closed interval from task receipt to completion. Additionally, the cycles when the DXA successfully submits a global read request or issues a local write request are recorded, and these are intersected with the TCU issue cycles. Each of the two cores contributes once, totaling two core cycles.

| K | Mapping | Device cycles | TCU-issue core-cycles | Same-core overlap cycles | Fraction of TCU-issue core-cycles | Core-cycles with both a DXA request and TCU issue |
|---:|---|---:|---:|---:|---:|---:|
| 64 | Conventional fusion | 55,216 | 2,774 | 836 | 30.14% | 92 |
| 64 | intra-core Pipeline | 70,522 | 4,486 | 1,508 | 33.62% | 159 |
| 256 | Conventional fusion | 168,908 | 12,538 | 3,945 | 31.46% | 823 |
| 256 | intra-core Pipeline | 136,185 | 19,161 | 7,578 | 39.55% | 1,829 |

When K is fixed, the number of computational microoperations for both mapping issues is the same. The difference in issue core cycles arises from the fact that multiple TCU blocks within the same core can execute issues during the same cycle. The DXA occupancy includes memory access delays; the recording of TCU only covers the valid issue cycles. The request for issues observes the interfaces at both ends of the DXA, and read requests may hit L2.

It can also be seen that the two cores execute with an offset within the device range. For K=64, conventional fusion results in DXA and TCU activities occurring simultaneously in 1,747 device cycles, of which 979 cycles have overlapping cores. The corresponding counts for the intra-core pipelines are 1,410 and 209. For K=256, conventional fusion corresponds to 6,909 and 3,402, with intra-core pipelines being 13,821 and 6,960, respectively. The exact counts per core can be found in [overlap.csv](results/overlap.csv).

## Where is the time difference concentrated?

Each output tile is divided into steps with a width of 16 along the K-dimensional axis. The first and last valid issues for each step are reconstructed according to the program order of each computing warp. The earliest and latest boundaries of the four warps are taken. The following table shows the mutual exclusion time periods for core 0 from launch to completion, with units being device cycles. The intervals within a step include any waiting time, while the intervals between steps indicate that the core is not performing WGMMA computation microoperations; other warps and units can still be running.

| K | Mapping | Before first issue | Union of K-step issue intervals | Gaps between K-steps within a tile | Gaps between output tiles | Last issue to completion |
|---:|---|---:|---:|---:|---:|---:|
| 64 | Conventional fusion | 4,632 | 2,966 | 23,314 | 20,314 | 3,990 |
| 64 | intra-core Pipeline | 4,034 | 5,879 | 16,143 | 31,950 | 12,516 |
| 256 | Conventional fusion | 4,169 | 28,340 | 111,523 | 20,459 | 4,417 |
| 256 | intra-core Pipeline | 3,998 | 45,587 | 69,900 | 7,643 | 9,057 |

- In **K=64**, each output only undergoes 4 K steps. The intra-core pipeline reduces the step interval within tile 0 by 7,171 cycles. However, the 7 intervals between adjacent outputs increase the total by 11,636 cycles. Finally, the issue to completion adds another 8,526 cycles. The shorter step intervals and increased core overlap fail to offset these costs.
- In **K=256**, each output undergoes 16 K steps. The step interval within the tile of core 0 is reduced by 41,623 cycles, and the interval between adjacent outputs is reduced by 12,816 cycles. Even though the issue interval within each step becomes wider and the end of the step becomes longer, the entire chain still uses 32,723 fewer cycles. Core 1 also reduces the cycle time by 50,142 and 13,300 cycles in these two cases.
- After the last issue of both Ks, cache flushes are included. The flush for the conventional fusion is 1,113 cycles, and the intra-core pipeline is 1,081 cycles. Tail growth occurs before the flush. The independent ReLU warps and the single output slot provide a possible mechanism for tile boundary waiting; the timestamp cannot be separated to determine how much time is spent on ReLU, barriers, and local memory access. The increased TCU/DXA overlapping core cycles cannot be directly considered as saved device cycles.

[Complete Segmentation of Two-Core](results/phases.csv) · [Core 0 Activity Timeline](results/timeline.png). The diagram is divided into 1,000 cycles. The color of each row represents the proportion of cycles occupied by that event. White areas indicate that the operation has been completed. The table uses the original per-cycle data.

## Reproduction and validation

In the previous round of unified baseline Linux environment, run from the unified_evaluation directory:

```bash
bash run.sh activity /tmp/project20-activity
python3 -B activity/analyze.py /tmp/project20-activity
python3 activity/plot.py /tmp/project20-activity
```

The final step requires Matplotlib and NumPy. When recalculating with the archived results, replace the paths with `activity/results`. Each line in the original events.gz contains an event, SimX global cycle, core number, and additional information (issue event records with warp ID). Eight runs are compared item by item with the previous round's output, cycle, traffic, DXA, and TCU counts. The same mapping and two input seeds for K yield the same original event flow. All segmented stages are added back to the entire chain cycle, and the length of the DXA intervals per core is also added back to the previous round's worker cycle count.
