# Per-step TCU issue timing with one or two output slots at K=256

Replicating the two copies of the previous round's kernel binary, with each core calculating 8 output tiles. Each tile is divided into 16 steps along the K axis (numbered 0–15, with each step being 16 units wide). Each step has four warps, each performing 32 effective WGMMA microoperations. The same tile is considered to have its first effective issue at zero, and each step is aligned to the same output, same K-block, and same warp program order. Each step counts its own first to last issue interval, and also the interval between the last issue of the previous step and the first issue of this step. The 0th step only counts its own interval. The sum of the 16 steps exactly equals the span of the first and last issues of the previous round's tiles.

## Which tiles contribute to the 3,644 cycles?

All differences are calculated as the difference between two slots, measured in simulation device cycles. Core 0's eight tiles totaled 115,487 → 119,131 cycles. From startup to completion, there was an additional +315 cycle for the initial launch, a -574 cycle for the tiles, and a -144 cycle after the final launch. The net increase for the entire chain was 3,241 cycles. Core 1's tiles alone saw a net increase of 3,171 cycles. Both cores operate on the same clock axis.

| Core 0 tile | 0 | 2 | 4 | 6 | 8 | 10 | 12 | 14 | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Difference between step intervals | +54 | +92 | +365 | +2,471 | −3,545 | −5,469 | +1,840 | +990 | −3,202 |
| The difference in the range of launches at the beginning and end of each step | +47 | +125 | +938 | −3,296 | +5,741 | +7,122 | −2,595 | −1,236 | +6,846 |
| Net Difference | +101 | +217 | +1,303 | −825 | +2,196 | +1,653 | −755 | −246 | **+3,644** |

- Step 0 of tile 8 increases by 653; steps 2, 4, 6, 8, 10, 12, 14 increase by 115, 277, 238, 250, 247, 209, 223 respectively.
- Steps 2–12 of tile 10 gradually slow down, with an increase of 143–188 in each step, totaling 1,762. This exceeds the net increment of this tile.
- Tile 4 has a clear pattern of alternating odd and even elements. In steps 2–14, even-numbered steps increase by 619–761 each, while odd-numbered steps from steps 1–13 decrease by 353–582 each. If we only consider the slowest step, we may overestimate the net cost of that tile.

[Difference Map for All Tiles and Step K](results/step_deltas.png)  ·  [Step-by-Step Difference Table](results/step_deltas.csv)

## How to assign the same batch of cycles

The following table shows the mutual exclusion division of cycles within the tile for core 0. The steps are counted starting from the next frame after the last issue from the previous step. If the arrival event occurs earlier than the window, it is cropped out. First, record the arrival of the last computing warp, then check the arrival of the loader. After that, wait until both DXA handling notifications arrive and the input ready barrier is released. The 1,024 logical steps recorded in the actual measurement (two slots × two subtypes × two cores × 128 steps) all meet the condition that “the release moment is equal to the latest moment when the above conditions are met”.

| Location | Observed state | One slot | Two slots | Difference |
|---|---|---:|---:|---:|
| Inter-frame | Wait until all four computing warps have reached the input barrier. | 8,236 | 8,191 | −45 |
| Inter-frame | Calculating the warp until the single arrival of the loader | 0 | 0 | 0 |
| Inter-frame | All five warps have been completed. Still waiting for the notification from the completion of this step of DXA. | 11,176 | 15,232 | +4,056 |
| Inter-frame | Time from barrier release to the first valid TCU launch | 50,488 | 43,275 | −7,213 |
| Within each step | At least one block is effectively emitted | 9,452 | 10,426 | +974 |
| Within each step | All cores have no valid issues, and at least one TCU operand waiting to be emitted is not ready. | 35,030 | 40,838 | +5,808 |
| Within each step | Periods without any valid issues | 1,105 | 1,169 | +64 |

In the DXA wait increment of 4,056 for the input barrier, tile 4 contributes 3,862 individually; tile 8 contributes 42, and tile 10 contributes 0. All the cycles that contribute to this item overlap with the busy periods of the **This step** DXA worker. Summed up for the entire core 0, the post-release timing is sufficient to offset the additional barrier wait. The post-release window includes scalar address generation, operand loading, scheduling, and TCU initial preparation.

The main difference between tile 8 and 10 lies within the steps. Both have an additional 5,192 and 6,431 cycles with "no valid issues and TCU operands not ready," respectively. In contrast, tile 6 and 12 have reduced numbers by 2,948 and 2,332, respectively. The same overall trend is observed for core 1: a decrease of 3,117 between steps, and an increase of 6,288 within steps. Additionally, there are 5,252 cycles with no issues due to unready operands.

## One-step instance

Core 0, tile 10, step 7: Both configurations have zero DXA cycles when all warps are aligned. In the single-slot configuration, the four warps fire simultaneously at the first time, and the last firing occurs at the 65th cycle of this step. In the two-slot configuration, the initial firing offsets of the four warps are 0, 0, 4, 659, and the last firing offsets are 586, 586, 655, 721. Both configurations perform 128 computational microoperations. The span within the step increases from 66 to 722, and the number of operations without firing or with unready operands increases from 27 to 616. The DXA worker input in the next step increases from a busy 0 cycle to 581 cycles during the firing interval; the pre-interval also shortens by 491, resulting in a net increase of 165 for the entire step.

The observer directly sampled the branches in SimX where a non-setup WGMMA microoperation was found at the TCU input, and the operand ready bit was zero. During intersection, only the periods when the entire core has no valid issue are counted. The DXA worker's busyness includes waiting for memory; overlapping counts do not represent two requests competing for the same bank and the same period. The timeline supports the scenario where “next-step handling often coincides with the extended current issue period, while warp issues are more dispersed.” It is still uncertain how much of this variation comes from specific shared memory bank conflicts, operand buffer replenishment, or warp scheduling.

## Reproduction and validation

Run in the Linux environment on the unified baseline, in the unified_evaluation directory:

```bash
bash run.sh step_cost /tmp/project20-step-cost
python3 -B step_cost/analyze.py /tmp/project20-step-cost
python3 step_cost/plot.py /tmp/project20-step-cost
```

For existing data, the path can be replaced with `step_cost/results`. Plotting requires Matplotlib and NumPy. All four runs passed numerical validation. Hardware configuration, various versions of binaries, stage counts, output verification, and the timestamps of each TCU/output barrier from the previous round were all matched item by item. Each step can restore two DXA transactions on the same core, and the summary of the interval from order receipt to completion is consistent with the worker cycle count of the hardware model. The absolute times of the two seeds, the warp-based offsets, and the attribution values are all consistent.

[Step-by-step Absolute and Relative Timestamps](results/steps.csv)  ·  [Tile Decomposition](results/tile_deltas.csv)

