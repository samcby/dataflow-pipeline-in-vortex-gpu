# How a single output slot affects GEMM–ReLU tile handoff

Reusing the previous round of dual-core configuration, device binary, input, and placement, with observations only in the SimX model. Each core has four GEMM warps and one independent ReLU warp, processing a total of eight 64×32 output tiles. Additionally, observations of the ReLU registers and output stores in the conventional fusion kernel are conducted, with their original execution paths retained for comparison. Eight runs with two K types, two mapping types, and two input seeds each reproduced the previous round's output, device cycles, and counters. The two seeds obtained the same tile-by-tile timestamps.

## Four Events

- **GEMM released** takes the moment when all four computing warps have reached the ready barrier. Prior to that, each warp has executed the instruction to write C to the shared slot.
- **ReLU begins** retrieves the instruction from the consumer that first emitted the C data for that tile. It also records the moment when the consumer reaches the ready barrier.
- **Completed ReLU implementation** captures the moment when the last Y store request from the LSU is sent to the memory pathway. This window includes read C, address calculation, ReLU, write Y, and intermediate waiting times. The cache is eventually emptied, and this is also counted as part of the device's final cleanup.
- **Output-slot release** is the point where the consumer reaches the free barrier and relinquishes the slot. This can precede the arrival of the compute warps. The trace also records the separate phase change once all five participating warps have arrived.

[Per tile data](results/tiles.csv) includes two cores with full output. The waiting time in each row is caused by the consumers in that row: the first seven rows correspond to the slots that need to be reused for subsequent outputs, while the eighth row corresponds to the final drain. The time difference from the last computing warp reaching the free barrier until the consumer releases the slot is counted as “four computing warps waiting for the slot.” Additionally, the value calculated from the first computing warp arriving is retained. Each core counts independently, and the intersection and union of the intervals with left endpoints closed and right endpoints open are calculated.

## A strict comparison with conventional fusion

The following table represents the core 0 scenario. The switching window follows the definition of the previous round, from the next cycle after the last TCU issue in the previous tile, to the first TCU issue in the next tile. The end section covers the next cycle after the last TCU issue in the last tile, up to the completion of the entire chain. The switching window is the sum of these seven windows. Within the window, first count the periods during which all producers in the same previous tile relinquish slots. Then, count the remaining periods when the service window is active. Finally, count the remaining periods. These three quantities are mutually exclusive. The activation window for conventional fusion is the union of the intervals from the first issue of each warp until the last output store request.

| K | Mapping | Window | Total cycles | All compute warps waiting for the previous tile to release the slot | Remaining ReLU and writeback cycles | Other cycles |
|---:|---|---|---:|---:|---:|---:|
| 64 | Conventional fusion | Switching | 20,314 | 0 | 13,998 | 6,316 |
| 64 | intra-core Pipeline | Switching | 31,950 | 25,524 | 3,122 | 3,304 |
| 64 | Conventional fusion | Finalizing the work | 3,990 | 0 | 2,008 | 1,982 |
| 64 | intra-core Pipeline | Finalizing the work | 12,516 | 4,526 | 6,209 | 1,781 |
| 256 | Conventional fusion | Switching | 20,459 | 0 | 13,866 | 6,593 |
| 256 | intra-core Pipeline | Switching | 7,643 | 657 | 3,436 | 3,550 |
| 256 | Conventional fusion | Finalizing the work | 4,417 | 0 | 2,029 | 2,388 |
| 256 | intra-core Pipeline | Finalizing the work | 9,057 | 0 | 6,150 | 2,907 |

**Seven Swaps for K=64** requires 11,636 more cycles than a conventional fusion. The mutual exclusion increment is 25,524 equal slots; the remaining activated windows are -10,876, and the remaining cycles are -3,012. Out of the 25,524 waiting cycles, 25,117 are in the consumer's read C to write Y window. Seven switching windows on core 1 also measured 25,694 cycles with all equal slots. Equal slots are a recurring producer blocking in this configuration; the net acceleration that can be achieved by removing this waiting period still requires changing the number of slots before re-testing.

**Final stage for K=64** spent 8,526 cycles on core 0, with increments of +4,526, +4,201, and −201. The last tile is tile 14. It took four producers until tile 12 released a slot, from 58,065 to 62,591 cycles later. Then, tile 14 was released at 62,960 cycles, and reading C started at 63,051 cycles. The last write request for Y was made at 69,201 cycles, and the slot was released at 69,266 cycles. The entire chain completed at 70,522 cycles. The activation of the last piece itself took 6,150 cycles, all included within the 6,245 cycles of final drain waiting time. The value of 6,209 in the table also includes 59 cycles of work done by the previous activation, outside of the full slot waiting period.

In the seven switching windows of **K=256**, core 0 has only 657 cycles to complete all tasks, while core 1 has 493 cycles. In core 0, only the consumers in tile 8 cause all subsequent producers to be blocked; in tile 12, some producers arrive after 34 cycles. Before the final output, both cores have enough time to wait for the previous task to release, so this value is zero. Both K's spend 6,150 cycles on the last ReLU task. The longer K mainly creates overlapping opportunities for production and consumption in adjacent blocks; the last task still requires complete completion.

[Two-core Aggregation](results/totals.csv) · [Window Decomposition](results/windows.csv) · [Core 0: Tile-by-Tile Time Axis](results/tile_handoff.png). The window definitions are checked item by item against the previous round's phases.csv. The time within the windows can be added back to the observations; it cannot be further divided into FPU operations, memory access waits, and physical DRAM completion.

## Reproduction

Executed in the WSL/Linux environment of the Unified Baseline experiment directory:

```bash
bash run.sh handoff /tmp/project20-handoff
python3 -B handoff/analyze.py /tmp/project20-handoff
python3 handoff/plot.py /tmp/project20-handoff
```

The existing results can directly replace the path with `handoff/results`. Plotting requires Matplotlib. The PC in the observer corresponds to the archived kernel hash, and the script will verify this before running. The four columns of the original compressed event data are: event, device cycle, kernel ID, and warp ID.
