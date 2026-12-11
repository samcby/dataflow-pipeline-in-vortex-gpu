# Publish and ACK policies: a matched four-tile 2×2 RTL comparison

The two cores pass the GEMM results through two 8 KiB slots in the shared L2 cache. Core 0 performs GEMM with four warps, while core 1 performs ReLU with one warp. The input parameters are M=64, N=128, K=16, seed=1. The output consists of four 64×32 FP32 tiles. The dual-core RTL model includes actual instruction issue, DXA, LSU, KMU, and cache structures. Dot product arithmetic is performed using DPI. [Dual-core configuration](../SYSTEM.md)

Four groups share one code layout. The 793 instructions in the 7,461-byte image are located at the same address; only two immediate numbers, used for control release and confirmation, can differ. Each strategy only changes the timing of executing the release barrier and notifying the other core. The independent ready and ack numbers are written out in blocks. The consumer core executes the acquisition barrier after reading each block's ready, while the producer core waits for the ack of the slot before overwriting the old slot. [Core Changes](policies.patch) · [Byte-Level Verification with the Same Layout](results/layout.txt) · [Image Verification Value](results/images.sha256)

In the log, the first letter of the strategy name indicates the release, and the second one indicates the confirmation: `s` represents per tile, while `p` represents every two tiles. The time from when the device starts execution to when it returns to idle includes the startup and shutdown phases. The L2 scanning cycle is counted based on “at least one bank being scanned”; each global cycle is counted only once. For the producer core, two slots are taken, and `wait_seq` represents the sum of the actual times reached by MCYCLE, which can include L2 scanning.

## Correctness and slot reuse

All four groups passed the host verification in both SimX and dual-core RTL. The 8,192 ReLU outputs of each group matched element by element with the CPU. The last 4,096 original GEMM values and the four ready/ack flags in the two slots were correct, and the final output hash was `8943531074603557669`. Core 0 emitted all 512 tensor micro-operations, and each of the two cores processed four blocks. [Four sets of RTL summaries](results/summary.csv)

The RTL LSU tracking matches 64 SIMD write slots and 64 read slot instructions per tile. In eight actual slot reuses, the producer cores successfully read back the old ack before issuing the first overwrite write. During paired releases, the first ready of the pair is issued only after the second write. During paired acknowledgments, the first ack of the pair is issued only after the second read is completed. The sum of the two MCYCLE waits within each core for each strategy equals the `wait0` read back by the host. [Order of Read/Write for slots](results/slot_lifetimes.csv) · [producer core slot waiting](results/core_ack_waits.csv)

## Results for the four synchronization policies

| Producer publish policy | Consumer ACK policy | Scans per bank | L2 scan cycles | Non-scan cycles | Producer slot-wait cycles | End-to-end cycles |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Block by block | Block by block | 79 | 164,773 | 43,003 | 19,649 | 207,776 |
| Block by block | Paired | 71 | 148,140 | 44,124 | 22,309 | 192,264 |
| Paired | Block by block | 46 | 96,019 | 46,049 | 23,230 | 142,068 |
| Paired | Paired | 41 | 85,651 | 47,101 | 24,752 | 132,752 |

The end-to-end process from device startup to device idle state includes both startup and emptying phases. As long as one L2 bank is scanning, a count is recorded. The sum of the scanning and non-scoring columns equals the end-to-end cycle. The waiting slots are individually timed by the producer core using the MCYCLE metric, which can overlap with scanning. When both ends are processed in pairs, there is a reduction of 79,122 cycles due to scanning, and an increase of 4,098 cycles due to non-scoring. The net savings are **75,024 cycles (36.11%, 1.57×)**. [Original Metrics](results/summary.csv)

![End-to-end Time for Four Strategies and Benefits of Pair Confirmation](results/queue_factorial.png)

## Main effects and interaction

| Policy changed | End-to-end cycles saved with other end per-tile | Cycles saved with other end paired | Mean across both conditions |
| --- | ---: | ---: | ---: |
| Change producer publication from per tile to per pair | 65,708 | 59,512 | 62,610 |
| Change consumer acknowledgment from per tile to per pair | 15,512 | 9,316 | 12,414 |

The implementation sequence presents two equivalent computational processes. Changing the release phase before confirmation saves 65,708 + 9,316. Changing the confirmation phase before the release phase saves 15,512 + 59,512. Both approaches result in 75,024 cycles. Starting from changing each phase individually, the total savings are 81,220 cycles, which equals a total time of 126,556 cycles. However, the actual time taken was 132,752 cycles, with a difference of **6,196 cycles**. If we assign a number to each of the two processes, the average value in the table evenly distributes the impact of these interactions. The sum of the two values equals the actual combined benefit. [2×2 difference and additive prediction](results/factorial_effects.csv)

The scan records provide the main source for these 6,196 cycles. No matter how the production side releases, the combined ack reduces the number of scans from 16 to 12 for each bank during the consumer core fence period. During the producer core fence period, the combined ack also reduces the number of scans from 63 to 59 for each bank when releasing in blocks. When releasing in pairs, it reduces the number of scans from 30 to 29. Accordingly, the number of scan cycles lost during the producer core fence window is reduced from 8,294 to 2,063, a difference of 6,231. The consumer core window also has a difference of 34 scan cycles, and non-scan time offsets 69 of those cycles, resulting in exactly 6,196. The statistics here represent the actual RTL state of the sequence. [The intersection of scanning and fencing](results/factorial_effects.csv) · [Each fence segment](results/fence_intervals.csv)

The paired confirmation also changed who would take back the slot first. When the producer core issued blocks one after another, the combined ack time for slot 0 increased from 9,686 cycles to 21,877 cycles. However, the time for slot 1 decreased from 9,963 cycles to 432 cycles. In total, there was only a difference of 2,660 cycles. When issued in pairs, this corresponded to a difference of 12,224→24,434 and 11,006→318 cycles, resulting in a total difference of 1,522 cycles. In both cases, the producer core successfully reused slot 1 on the first poll. When both ends were paired, the producer core had the longest waiting time in total, but the entire device was completed earlier. [Per Slot Count](results/core_ack_waits.csv) · [Tile-by-tile Ready and Ack](results/handoffs.csv)

These values are for K=16, four blocks, and one ReLU warp in the short flow. Each conditional difference comes from the four new mirrors of this co-layout. [Eight Experiments on the Same Set of Mirrors with Length Comparisons](../factorial_queue_eight/README.md)

## Reproduction

Run the following command from the root directory of the repository to re-verify the results using the archived RTL events. Core submission, LSU, L2, fence, and device startup/idle are collected during the same simulation. The compressed log contains the complete event sequence, while the streamlined log only removes the instruction-by-instruction `CORE` lines. Matplotlib is required for plotting, and Python 3.10 or later is sufficient for the remaining offline verification tasks.

```bash
p=experiments/kmu_placement/rtl/factorial_queue
python3 "$p/analyze.py" "$p/results"
python3 "$p/verify_slots.py" "$p/results"
python3 "$p/plot_results.py" "$p/results"
```

When running the experiment from scratch in WSL/Linux, first prepare Vortex v3.0, the original four-block GEMM application, SimX, and the dual-core DPI RTL model using [System Construction Instructions](../SYSTEM.md). Then execute the following commands from the root directory of the repository. The build steps will also create four images, and four SimX correctness checks will be performed using the same host. `--jobs` controls the number of independent RTL processes that can run simultaneously.

```bash
p=experiments/kmu_placement/rtl/factorial_queue
out="$PWD/reproduced-factorial-queue"
bash "$p/build.sh" "$out"
python3 "$p/prepare_observer.py"
python3 "$p/run_rtl.py" "$out" --jobs 4
python3 "$p/analyze.py" "$out"
python3 "$p/verify_slots.py" "$out"
python3 "$p/plot_results.py" "$out"
```
