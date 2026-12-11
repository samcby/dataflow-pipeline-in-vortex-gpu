# Eight tiles on two RTL cores: GEMM at K=256 followed by 56 FMAs

This experiment increases the GEMM of [The last round of eight short flows](../factorial_eight_fused/README.md) from K=16 to K=256, and performs 56 instances of the FP32 FMA with data dependencies after the ReLU function for each element. The input matrices are all 64×32, with M=N=128. Each post-processing step updates a register using `y = fma(y, 0.984375f, 0.03125f)`, with no additional input tensors. This is a synthetic operator used to control the computational complexity. [Post-processing Implementation](../../../unified_evaluation/stage_balance/post.h)

| Configuration | Conventional fusion | Cross-core paired publish and paired ACK (PP) |
| --- | --- | --- |
| Dual-core Division of Labor | The two cores each have four blocks, each performing GEMM, ReLU, and FMA operations. | Core 0 performs all GEMM operations, Core 1 performs all ReLU and FMA operations. |
| Warp Allocation | Each core has four working warps | Core 0's CTA reserves eight warps, with the first four used for GEMM; Core 1's eight warps are allocated for the elements. |
| Intermediate results | Leave in the register and write the final Y. | Two global memory slots of 8 KiB each are shared through the L2 cache to connect to the original GEMM tile |
| Synchronization | intra-core input buffer barrier | Additionally, there are barriers that are acquired every one, and released every two. Each slot has its own independent ready/ack sequence numbers. |

Both entries are located in the same device image, using the same host, the same inputs, and the same RTL observer. conventional fusion uses default allocation, while PP explicitly requests CTA placement for 0/1 cores. Check the actual execution cores. Each core has 8 hardware warps, 32 lanes, a firing width of 4, with DXA and TCU enabled, shared L2, and private D-cache disabled. Both rounds use the same dual-core Verilated model and observer. Scalar floating-point and tensor dot products use Vortex's DPI backend. The firing, operand, memory access, and synchronization paths follow RTL principles. [Model Compilation Parameters](../system-results/rtlsim_dpi_verilator.stamp) · [Kernel and Host Changes](heavy.patch)

## Verification and Timing

Each mapping calculates 16,384 final values. The host performs element-wise verification using integer dot products and `std::fma` in FP32; the independent Python reference is step-by-step rounded to FP32, generating the original GEMM and post-processing results. The conventional fusion should retain the NaN and zero flags from the two unused slots; the PP should keep the original GEMM values from tiles 6 and 7, and both the ready and ack sequences should be 7 or 8. [Independent Numerical References](reference.py) · [Golden Standard Summary](results/gold.txt)

The device cycles through their respective `RUN_BEGIN` to `RUN_END busy=0`, including the start and end phases. The L2 scanning cycle is the number of times each bank is being scanned; when four banks are scanning simultaneously, it's counted as one cycle. The fence_lock of the LSU can overlap with the scanning process. The progress is output based on the last Y write request received by the LSU for each block. The final completion is still determined by whether the device is idle.

Both RTLs completed 16,384 element-by-element checks for the output, and the output hashes were identical, which is `10717481984264398632`. In the conventional fusion, even blocks were written by core 0, and odd blocks by core 1; the final output of PP was written by core 1. The total number of tensor micro-operations for both groups was 16,384. The independent checkers processed the disassembly and retirement events of the device. There were 28,672 full 32-lane `fmadd.s` retirements for each mapping, which is **917,504 valid elements using FMA**. In the conventional fusion, each core performed 458,752 operations, while PP was entirely performed by core 1. The 64 SIMD write requests for each of the eight blocks were checked for the address and value of lane 0. PP also checked the 64 write slots and 64 read slots of each original GEMM operation. Six overwrites were received an old ack before each pair of blocks was written back before the first ack was sent. [FMA Retirement Count](results/fma_commits.csv) · [Block-by-block Output and Slot Order](results/tile_progress.csv)

## Measurements for eight tiles

| RTL workload | Conventional fusion | Cross-core PP | PP / fusion time | Excess PP cycles |
| --- | ---: | ---: | ---: | ---: |
| K=16, ReLU, 1 consumer warp | 16,588 | 265,106 | 15.98× | 248,518 |
| K=256, ReLU + 56 FMA, 8 consumers per warp | **165,561** | **962,190** | **5.81×** | **796,629** |

The relative scaling has decreased, while the absolute difference has increased for **548,111 Pixels**. When performing conventional fusion processing under heavy loads, the time required is 9.98 times that under light loads; the PP has increased by 3.63 times. The MCYCLE readings for the heavy load timing SimX are 163,641 and 260,788 (1.59×). The SimX count covers the period from startup to event waiting for a return. The device edges in the RTL table do not include host operations. [RTL Metrics](results/comparison.csv) · [Cross-Load Comparison](results/workload_comparison.csv) · [SimX Counts](results/simx_counters.csv)

### Why is cross-core still slow?

**Out of the 796,629 peta differences, 690,024 peta (86.62%) fell into the L2 scanning category. There were also 106,605 peta that did not fall under scanning.**: conventional fusion does not have L2 scanning within the device's timing interval. Each bank of PP initiates 330 scans, which is 84 scans at light load. All scans occur during the time when one core's LSU is waiting for memory barriers. The table below counts the hardware states at the same clock, and the time spent waiting for barriers by two cores does not overlap in these measurements. [Per-core Barrier and Scan Intersection](results/fence_windows.csv)

| PP run | Producer fence-wait entries | L2 scan cycles during producer waits | Consumer fence-wait entries | L2 scan cycles during consumer waits |
| --- | ---: | ---: | ---: | ---: |
| Light load | 16 | 125,260 | 12 | 50,136 |
| Heavy Load | 16 | 113,286 | 96 | 576,738 |

Each of the eight reloading consumer cores performs eight fetch barriers and four paired release barriers. The scan ratio within the consumer core barrier window is 526,602 times higher than that in the producer core window, by 11,974 times. After accounting for this difference, the overall scan ratio increases by **514,628 Pixels**, which accounts for the **93.89%** increase in the absolute difference between the two rounds. Other warps can continue to progress while the barrier waits; there are 2,902 full 32-lane FMA instructions with a duration of 2,902 that retire within the consumer core barrier window. These observations identify the time spent in various states, allowing us to quantify the net costs of changing the number of consumer warps or barrier strategies individually.

The gap persists between completed pairs. Measuring from the last output-write request of one pair to that of the next, the three intervals after the first pair take **39,383, 39,832 and 38,583** cycles for conventional fusion, versus **228,921, 237,956 and 232,691** for PP. The final write request to device idle takes only 1,702 and 6,476 cycles, respectively. K, post-processing intensity and consumer warp count all change in this comparison. The earlier 56-FMA long-stream SimX crossover used per-tile handoff. This paired eight-tile result applies to its own configuration. [Pair progress and final drain](results/pair_progress.csv) · [Long-stream SimX configuration](../../../unified_evaluation/tile_stream/fma_sensitivity/RESULTS.md)

![Eight dual-core cycles' difference and block-by-block output progress](results/heavy_comparison.png)

## Reproduction

Use Python 3.10+ in the root directory of the repository. The following command generates a table from the archived logs. The last entry with `--plot` can be redrawn, requiring Matplotlib.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56
python3 "$p/analyze.py" "$p/results"
python3 "$p/tile_progress.py" "$p/results"
python3 "$p/compare_workloads.py" "$p/results" --plot
```

To run the experiment from scratch, you need to prepare Vortex v3.0, the original application, and a dual-core DPI observer using [Instructions for Building Eight PP Mirrors and Hosts](../factorial_queue_eight/README.md). The following script builds the application separately on Linux/WSL, runs two sets of timing SimX, and then launches two independent RTL processes in parallel.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56
out="$PWD/reproduced-eight-heavy56"
bash "$p/build.sh" "$out"
python3 "$p/run_rtl.py" "$out" --jobs 2
python3 "$p/analyze.py" "$out"
python3 "$p/tile_progress.py" "$out"
python3 "$p/compare_workloads.py" "$out" --plot
```

After fixing this set of reloading, double-trough, and paired connections, [Four and eight working warps on the consumer side, with identical mirrors](../eight_heavy56_w4/README.md) individually measured the impact of the number of warps involved on L2 scanning and device time.
