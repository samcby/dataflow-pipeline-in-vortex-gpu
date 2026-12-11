# Eight-tile GEMM–ReLU on two RTL cores: conventional fusion and paired handoff

On eight short streams with M=N=128 and K=16, the dual-core conventional fusion is completed using **16,588 cycles**. The fastest cross-core solution from the previous round uses **265,106 cycles**, and the latter takes **15.98 times** longer than the former. In the conventional fusion method, each core is responsible for four blocks, each performing the GEMM operation. After applying the ReLU function in the register, the final result is written directly. The cross-core solution (PP) has Core 0 responsible for eight blocks of GEMM, and Core 1 responsible for eight blocks of ReLU operations. Both ends communicate through two slots in the shared L2 buffer, releasing and confirming data every two blocks. [Matched metrics](results/comparison.csv) · [Original Experiment on Eight Handover Strategies](../factorial_queue_eight/README.md)

## Controls and correctness checks

This new run of the conventional fusion experiment uses cross-core data from the archived eight PP raw logs. Both runs use the same host executable, the same entry point in the PP device image, the same dual-core RTL configuration, and the same observer. All four SHA-256 checks match. Each core has 8 hardware warps, 32 lanes, a transmission width of 4, with DXA, TCU, and shared L2 enabled. The bypass private D-cache is utilized. Tensor dot product uses a DPI model, with transmission, operand processing, KMU, LSU, and cache determined by RTL simulation. The host uses default placement for the conventional fusion, and explicitly requests cores 0/1 for the cross-core scenario. The recorded CTA and physical core correspondence are both 0→0, 1→1. Timings are measured from the start edge to the device becoming idle, including the end process, excluding host preparation and readback. [Equipment and Hardware Inputs](results/rtl_fused.log) · [PP Comparison Log](../factorial_queue_eight/results/rtl_pp.log)

Both groups passed element by element through a CPU verification with 16,384 FP32 outputs, resulting in a hash output of `15631502380917375781`. In the conventional fusion, the two queue slots remained initially NaN, with ready/ack values both being 0. The PP checked the final data and sequence numbers of the two slots. The total number of tensor micro-operations for both groups was 1,024. The final SIMD write instructions were checked item by item. Each strategy had 64 write requests per tile, and the lane 0 address and FP32 operation count for each request were consistent with the CPU reference. In the conventional fusion, even-numbered blocks were written by core 0, and odd-numbered blocks were written by core 1; for the PP, all eight blocks were written by core 1. [Per tile output recording](results/output_tiles.csv)

## Where is the cycle difference?

| RTL metric | Conventional fusion | Cross-core PP |
| --- | ---: | ---: |
| Launch → Idle | 16,588 | 265,106 |
| Average Cycle / Tile | 2,073.50 | 33,138.25 |
| Any L2 bank is scanning a cycle | 0 | 175,396 |
| All L2 banks that are not scanned | 16,588 | 89,710 |
| A period during which any core is waiting for the LSU memory barrier | 0 | 179,234 |
| Number of TCU issues from core 0 / core 1 | 512 / 512 | 1,024 / 0 |
| The last output write request for the first complete tile | 7,228 | 53,446 |
| Last Write Request for the entire output | 15,145 | 258,476 |
| Last output write request → Idle | 1,443 | 6,630 |

The total difference among the eight blocks is **248,518 cycles**. Breaking down by hardware state, **175,396 Pixels (70.58%)** comes from differences in the scanning window, while the remaining **73,122 Pixels** comes from non-scanning windows. All scans in PP occur during periods when at least one core is waiting for memory barriers, and the counts of scans and barriers overlap. The non-scanning portion also includes different GEMM core assignments, read and write operations in between slots, polling, and finalizing. The current counts cannot separate their respective independent costs. The scan cycle describes the cache status and cannot be converted into off-chip transfer bytes. [Difference Calculation](results/gap.csv)

From the program progress, it can be seen that the conventional fusion returned idle at frame 16,588. The PP did not release the first ready block until frame 41,314. At frame 53,446, the PP issued the last output write request for the first block. The right side of the diagram shows the LSU request times by tile number; these times are earlier than the corresponding completion times of the writes. The total time for both methods is taken to be the edge of the device returning idle. [PP Handover Timeline](../factorial_queue_eight/results/handoffs.csv)

![Total cycles and per-block output write requests for eight ordinary fusions and cross-core PP](results/eight_tile_comparison.png)

## Reproduction

The subsequent experiment with the same hardware and eight outputs showed increased complexity due to GEMM and post-processing. The actual cycle times for the two mapping methods were 165,561 and 962,190 cycles, respectively. [K=256, RTL comparison for 56 iterations of FMA](../eight_heavy56/README.md)

In the WSL independent directory, the conventional fusion was run twice using the new device process. Both runs took 16,588 cycles. After removing the VXDRV logs that contained host pointers or wall clock time, the 6,967 RTL logs from both runs were consistent. Of these, 6,862 were CORE events. Offline recalculation from the original logs also reproduced three CSV files and a comparison chart.

Use the following commands from the root directory of the repository. The first two Python analysis commands only need to read the archive data to recalculate it; plotting requires Matplotlib.

```bash
p=experiments/kmu_placement/rtl/factorial_eight_fused
python3 "$p/analyze.py" "$p/results"
python3 "$p/output_tiles.py" "$p/results"
python3 "$p/plot.py" "$p/results"
```

During the re-simulation, first prepare eight hosts, four device images, and a dual-core DPI observer using [Eight Comparisons Experiments](../factorial_queue_eight/README.md). The new experiment uses the PP image. The following commands are executed in a separate directory to re-run the conventional fusion timing SimX and dual-core RTL, and compare the results with the archived PP.

```bash
p=experiments/kmu_placement/rtl/factorial_eight_fused
out="$PWD/reproduced-eight-fused"
python3 "$p/run.py" "$out"
python3 "$p/analyze.py" "$out"
python3 "$p/output_tiles.py" "$out"
python3 "$p/plot.py" "$out"
```
