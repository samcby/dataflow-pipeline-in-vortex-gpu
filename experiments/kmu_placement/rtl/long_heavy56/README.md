# Long-stream evaluation on two RTL cores: 8 to 128 output tiles

This experiment investigates whether extending the input length can reduce the startup and emptying times across cores, and whether the performance intersections observed in the timing SimX can be replicated in the RTL design. The parameters are fixed: K=256, N=128, FP16 input, FP32 accumulation. Each output is first processed with ReLU, followed by 56 interdependent FP32 FMA operations. Each tile contains 64 × 32 elements, and the length is increased by adding M to extend the pipeline. Each length and each mapping is a separate startup.

**All 26 sets of formal RTL runs and the corresponding 26 sets of timing SimX runs have passed the verification.**'s original block-based program leads in SimX with 96 and 128 block points, and in RTL, it also has an advantage over conventional fusion. The paired transfer program outperforms 8 post-processing warps in six different scales in RTL, and conventional fusion outperforms two cross-core divisions. The formal RTL device cycle includes both startup and idle states, including the final drain. [Original Program Re-test](legacy/README.md) · [Original RTL logs for paired handovers](results/rtl)

![The cross-core and fusion time ratios for each RTL cycle of the paired transactions, as well as the block-by-block original program on SimX and RTL](results/long_stream.png)

## Testing the original SimX crossover in RTL

| Output tiles | SimX fusion | SimX per-tile cross-core | RTL fusion | RTL per-tile cross-core |
| ---: | ---: | ---: | ---: | ---: |
| 64 | 1,270,000 | 1,279,183 | 1,286,040 | 9,275,402 |
| 92 | 1,825,839 | 1,829,582 | 1,844,516 | 13,106,941 |
| 96 | 1,911,586 | **1,905,265** | **1,931,573** | 13,899,960 |
| 128 | 2,555,415 | **2,531,015** | **2,574,889** | 18,524,524 |

Using the original device image and input, SimX achieved a 0.33% and 0.95% reduction in cross-core cycles when using 96 and 128 blocks, respectively. The cross-core time on the RTL level was 7.20 times and 7.19 times that of the conventional fusion in the same group. When using 128 blocks, the conventional fusion on the RTL level took 2,574,889 cycles, and the cross-core **Non-Scanned** cycles were only 2,594,703. However, there was also an additional **15,929,821** cycle of L2 scanning, accounting for 99.88% of the 15,949,635 cycles difference between the end-to-end processes. The scanning window represents the observed cache status; it is necessary to measure how much cycles can be saved after modifying the barrier timing. [Cross-validation with the same image](legacy/results/comparison.csv) · [Scanning, the first piece, and emptying](legacy/results/metrics.csv)

## RTL stream-length sweep with paired handoffs

| Output tiles | Two-core fusion | Cross-core, 4 consumer warps | Cross-core, 8 consumer warps |
| ---: | ---: | ---: | ---: |
| 8 | 165,446 | 628,183 | 927,204 |
| 16 | 323,848 | 1,215,045 | 1,836,510 |
| 32 | 639,714 | 2,406,494 | 3,652,908 |
| 64 | 1,285,826 | 4,788,182 | 7,285,979 |
| 96 | 1,931,346 | 7,170,565 | 10,919,320 |
| 128 | 2,574,761 | 9,552,147 | 14,552,219 |

All six of these objects are longer than those produced by the conventional fusion process. The fourth post-processing step involves measuring one of the two possible ways of dividing tasks among cores. It’s the faster of the two methods. The number of operations has increased from 8 to 128. As a result, the time required for the fusion process has decreased significantly, from 3.80 to 3.71. [18 independent startups](results/summary.csv)  ·  [Table of Contents](results/comparison.csv)

| RTL cycles at 128 tiles | Conventional fusion | Cross-core 4W | Cross-core 8W |
| --- | ---: | ---: | ---: |
| Starting to the first complete tile, issuing the last output write request | 45,238 | 110,364 | 146,492 |
| One tile is outputted from the middle of the stream. | 20,072 | 74,400 | 113,483 |
| The last output request went to the device's idle state. | 951 | 23,496 | 11,001 |
| 96 → 128: Two independent starts, with each additional piece added in one cycle | 20,107 | 74,424 | 113,528 |
| At least one L2 bank during the total scanning cycle | 0 | 5,265,733 | 10,550,208 |

Increasing the number of streams does indeed reduce some of the fixed costs, but the speed at which each piece is processed determines the final outcome. The 4-warp cross-core solution has five scales, from 16 to 128 pieces, with a total of 23,496 cycles. Just increasing from 96 to 128 pieces, the cross-core approach uses 1,738,167 more cycles than the fusion approach. The mid-stage speed, calculated based on the output requests per piece, matches the difference between the two independent scales. The 8-warp approach has a shorter total cycle, but it incurs higher synchronization overhead per piece. Running with 128 pieces at once, the scanning cycle is approximately twice that of the 4-warp approach. [Length Increment](results/marginal.csv) · [Progress per piece](results/tile_progress.csv) · [Progressing one pair at a time](results/pair_progress.csv)

The same pair of machine codes are also ahead in six different scales when evaluated using the timing SimX algorithm. 128 conventional fusion at block level, across cores 4 Warp, cross-core 8 Warp are denoted by different symbols 2,557,293 , 3,950,101 and 3,746,122 cycle; The two types of backends have opposite performance rankings when it comes to handling 4 and 8 consumer warps. [Same Image SimX Record](results/simx_summary.csv)

## What the two programs measure

- **A pair of published and confirmed procedures** uses the same eight experimental device machine codes, allowing the host to receive different M values. The conventional fusion method involves having two cores calculate half of each tile separately, with post-processing in the register. The cross-core solution involves core 0 performing all GEMM operations, while core 1 uses 4 or 8 warps for post-processing. The two 8 KiB slots are shared through the L2 cache. All three configurations use the same device image, with measurements conducted for 8, 16, 32, 64, 96, and 128 tiles. [Eight Blocks for Comparison](../eight_heavy56_w2/README.md)
- **The program that appears at the intersection in SimX** retains the block synchronization, 8 post-processing warps of the original machine code, the original input sequence of seed 1, the original fusion entry, and the matrix size. Only the host is changed; the device address and length of the output are provided to the observer. Comparing the two mappings within their respective program versions allows distinguishing the impact of changing the simulation backend from the impact of changing the program itself. [Original Threshold Experiment](../../../unified_evaluation/tile_stream/dense/RESULTS.md)

## Measurement Range

RTL uses the Vortex dual-core model. Each core has 8 hardware warps, and each warp contains 32 lanes. There are 4 transmission paths. Features such as DXA, TCU, and shared L2 are available. Additionally, private D-cache is utilized for caching purposes. KMU operations such as placement, issue, arithmetic operations, barriers, LSUs, and caching are all performed in the Verilated RTL format. Scalar floating-point calculations and tensor dot products utilize Vortex’s DPI backend for execution. [Model Configuration](../SYSTEM.md)

- **End-to-End Cycle** measures the time from the device launch edge to the device returning to idle state, including the start and end processes. This does not include the time spent on host data preparation and result reading back. SimX uses the timers already available in their respective programs to measure the time taken for conventional fusion calculations on both backends.
- **Per tile cycle in the intermediate stage** selects the cycle between the 2nd and the last 3rd tiles, sorted by output progress. This cycle is divided by the number of new tiles between the two ends. By subtracting the total time from different independent lengths, the marginal cost of multiprocessing can be obtained.
- **Finalization Cycle** sends the last output write request from the last piece to the device becoming idle. **L2 Scan Cycle** counts the number of scans for at least one bank within the end-to-end window. Scans of all four banks are counted only once. Scans can overlap with other tasks on the core.
- Each output is compared element by element with the CPU reference. The pairing procedures also use separate Python numerical references to verify the output hash for each scale, and to check the actual placement of the two cores, the distribution of TCU instructions, and the final two slots and ready/ack numbers. The per-tile record must include 64 SIMD write requests directed to the final output, and all of them must come from the expected cores.

## Reproduction

First, prepare the Vortex v3.0 WSL/Linux environment using [Instructions for Building Eight Device Mirrors](../eight_heavy56_w4/README.md). The original block-by-block program still requires device images generated by [Historical Dense Experiment](../../../unified_evaluation/tile_stream/dense/RESULTS.md) and host source files. The following command runs from the root directory of the project repository, with `--jobs` controlling the number of independent processes running simultaneously.

```bash
p=experiments/kmu_placement/rtl/long_heavy56
out="$PWD/reproduced-long-heavy56"
bash "$p/build_host.sh" "$out"
python3 "$p/prepare_model.py"
python3 "$p/build_fast.py" --jobs 4
python3 "$p/run_simx.py" "$out" --jobs 3
python3 "$p/run_rtl.py" "$out/rtl" --observer long-observer-O1 --jobs 3
python3 "$p/analyze.py" "$out" --rtl-dir "$out/rtl"

bash "$p/legacy/build_host.sh" "$out/legacy"
python3 "$p/legacy/check_simx.py" --out "$out/legacy" --jobs 3
model="${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}/kmu-placement-rtl/vortex/build32-rtl-placement-dpi"
python3 "$p/legacy/run.py" --out "$out/legacy" --observer "$model/long-observer-O1" --jobs 3
python3 "$p/legacy/analyze.py" --out "$out/legacy"
python3 "$p/plot.py" --paired "$out" --original "$out/legacy"
```

Use only archived logs to verify results, without the need for WSL or Verilator. Run the following command in the root directory of the repository. The first two lines only require the Python standard library, while plotting requires Matplotlib.

```bash
p=experiments/kmu_placement/rtl/long_heavy56
python3 "$p/analyze.py" "$p/results" --rtl-dir "$p/results/rtl"
python3 "$p/legacy/analyze.py" --out "$p/legacy/results" --rtl-dir "$p/legacy/results/rtl"
python3 "$p/plot.py"
```
