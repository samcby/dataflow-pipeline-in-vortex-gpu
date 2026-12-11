# Intra-core GEMM–ReLU with one or two output slots

The same SimX hardware, with inputs and eight output tiles per core. A/B retains double buffering; each CTA uses 1 loader warp, 4 GEMM warps, and 1 ReLU warp. The order of processing each output is the same. The only kernel modification is that the local C slots are rotated by the output sequence per core: each of the two output slots occupies 8 KiB, and shared memory is requested 8 KiB more per CTA. Input barriers 0–3 are retained; the two output slots are labeled as ready 4/5 and free 6/7. The calculator waits for the corresponding slot to be released when writing to the 3rd and subsequent outputs, and collects the last two release signals in order before exiting.

## End-to-end execution and final drain

The unit of measurement is SimX device cycles. It represents the number of cycles during which four GEMM warps are waiting, with no one releasing the waiting state. Finally, the waiting time is summed over the last two slots with the same definition. The waiting time for **Duration** starts from when all four producers reach the first final barrier until the last final barrier is opened, including the interval between the two slot switching barriers. The total device cycles are the global values for a single run, and the waiting times for each core are calculated along their respective time lines.

| K | Output slots | Total device cycles | Reuse wait, cores 0 / 1 | Final drain wait, cores 0 / 1 | Final drain duration, cores 0 / 1 |
|---:|---:|---:|---:|---:|---:|
| 64 | 1 | 70,522 | 30,050 / 30,220 | 6,245 / 6,245 | 6,245 / 6,245 |
| 64 | 2 | 70,541 | 23,198 / 22,920 | 12,427 / 12,427 | 12,519 / 12,519 |
| 256 | 1 | 136,185 | 657 / 493 | 6,245 / 6,245 | 6,245 / 6,245 |
| 256 | 2 | 139,426 | 0 / 0 | 6,338 / 6,183 | 6,430 / 6,277 |

With K=64 and dual slots, the reuse wait for core 0 is reduced by 6,852 cycles. The final drain wait increases by 6,182 cycles, which is equivalent to 90.2% of the former. For core 1, the wait is reduced by 7,300 cycles and increased by 6,182 cycles (84.7%). Both cores are blocked for 6,091 and 6,336 cycles respectively in both slots. The total difference in cycles for core 0 can be decomposed into -6,852 for reuse wait, +6,182 for final drain wait, and +689 for other cycles, totaling +19 (+0.027%). The percentages here are the ratios of the difference between the two intervals.

K=256 two-slot configuration reduced the latency for both cores to zero. The final empty waiting time for core 0 increased by 93 cycles, while for core 1 it decreased by 62 cycles. The overall chain latency increased by 3,241 cycles (+2.38%). Breaking down by core 0's TCU firing boundaries, there was an additional 315 cycles before the first firing. The total latency for the eight outputs, from the first to the last firing, increased by 3,644 cycles. Seven tile switches reduced the latency by 574 cycles, and there was a decrease of 144 cycles after the last firing. These intervals include internal waiting times. The timestamps help identify these differences, but it is not possible to attribute them entirely to a specific instruction or memory access delay.

## How long did each element wait before writing to the slot?

The table lists **Applying for written output**. Local indices run from 0 to 7 on each core. Core 0 owns global tiles 0,2,…,14, and Core 1 owns 1,3,…,15. Final drain after the last column is listed separately above. The reuse-wait metric extends to the final output write and includes reuse stalls after the preceding tile’s last TCU issue.

| K | Slots | Core | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|64|1|0|0|4,437|3,989|4,541|4,057|4,522|3,978|4,526|
|64|2|0|0|0|2,029|4,423|3,950|4,422|3,949|4,425|
|64|1|1|0|4,679|3,989|4,522|3,989|4,543|3,972|4,526|
|64|2|1|0|0|1,880|4,423|3,858|4,423|3,875|4,461|
|256|1|0|0|0|0|0|0|657|0|0|
|256|2|0|0|0|0|0|0|0|0|0|
|256|1|1|0|0|0|0|0|493|0|0|
|256|2|1|0|0|0|0|0|0|0|0|

At K=64, the additional slots allow the first two outputs to be released directly. The consumers are still served sequentially by a single warp, while the producers in the latter half still wait for approximately four thousand cycles. Observing at the same time boundary as the previous round, core 0 went through seven transitions, from 31,950 cycles to 25,601 cycles. The time from the last TCU issue to the completion of the task increased from 12,516 cycles to 18,819 cycles. The changes in the two intervals almost offset each other.

## Validation and reproduction

A total of eight runs were conducted under the same observation version. The results from the two seeds were compared element by element. The configuration, the DXA transmission number with a fixed K, and the effective WGMMA operation count were consistent. The single-tile binary hashing, the counters for all stages, and the release and arrival times for each tile were consistent with the previous round's records. The analysis script also checked the time results from the previous generation before each reuse, the number of participants for each barrier, and the time results from the two seeds.

In the deployed WSL/Linux project environment, run from the unified_evaluation directory:

```bash
bash run.sh output_slots /tmp/project20-output-slots
python3 -B output_slots/analyze.py /tmp/project20-output-slots
```

The direct audit of the archived logs can be executed using `python3 -B output_slots/analyze.py output_slots/results`. [two-slot code differences](two.patch) · [Per tile timestamp](results/tiles.csv) · [Two-core Aggregation](results/totals.csv)

