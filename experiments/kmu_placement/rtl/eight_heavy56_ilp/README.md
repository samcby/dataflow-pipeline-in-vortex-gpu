# Can four additional independent elements per thread recover performance with two warps?

[The previous round](../eight_heavy56_w2/README.md) reduced the number of consumer cores from four working warps to two. The number of memory barriers decreased, but the time to process eight tiles increased, resulting in a 31,133-cycle delay in the overall RTL run. By retaining two consumer warps, the number of independent output elements processed by each thread increased from four to eight. The next FMA operation for one element still requires the previous result, but different elements can be calculated in an alternating manner.

## Experimental controls

Core 0 has four working warps handling GEMM, while Core 1 handles ReLU and 56 FP32 FMA operations for each consecutive element. M=N=128, K=256, seed is 1. The output is divided into eight 64×32 tiles. Both cores share L2, two 8 KiB buffers, and the release and confirmation are done in pairs. Each CTA has 256 threads, and the core allocation is the same as the previous round. The model enables DXA and TCU, using DPI scalar floating-point and tensor dotbackend.

This iteration incorporates two versions within one device image, with selection made at the consumption stage. The four-element and eight-element versions use the same post-processing function. Each group is calculated for 56 iterations, and then these elements are written back. Two warps × four elements are the baseline of this iteration's modification. Additionally, the same image is used to retest four warps × four elements, to determine whether the optimization of two warps can keep up with the original faster solution. The new branches and compilation will change the instruction layout, so the computational benefits are based on the values obtained from this iteration's retesting. [Code Changes](elements.patch) · [Post-processing Function](../../../unified_evaluation/stage_balance/post.h)

## Measured results

**The dual warp has increased from four independent outputs per thread to eight. This resulted in a 3,208 cycles (0.49%) delay from the RTL end to end.** Compared to the same mirror with four warps × four elements, the eight-element solution uses 43,338 cycles (6.99%). All three groups calculated and verified 16,384 outputs, with all hash values being... `10717481984264398632` Each execution unit performs 16,384 tensor micro-operations, 917,504 valid element FMA operations. All six slots are covered after the previous generation ack. Ultimately, both the two slots with ready and ack values of 7 and 8.

| Consumer warps × independent elements per thread | End-to-end RTL cycles | L2 scan cycles | Non-scan cycles from slot read to output | Non-scan cycles outside that window | Timing SimX |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 × 4 | 660,314 | 217,862 | 312,604 | 129,848 | 423,260 |
| 2 × 8 | 663,522 | 217,998 | 310,162 | 135,362 | 427,387 |
| **4 × 4** | **620,184** | 325,976 | 161,499 | 132,709 | **271,519** |

The two four-element baselines of the previous round were 659,316 and 628,183 cycles, respectively. The two warps corresponding to this round have 998 more cycles, while the four-warps baseline has 7,999 fewer cycles. The main table has three levels, all sharing the same new mirror, host, and hardware. [Compare with the same image.](results/effects.csv) · [Cross-image Control](results/controls.csv)

### The number of loops was reduced by half, and the retirement rate of FMA is almost the same

The disassembly and core 1 retirement records show that the two-warp four-element and eight-element versions accumulate on four and eight separate floating-point registers, respectively. During the entire execution, there were 28,672 full 32-lane FMA instructions retired. The eight-element version reduces the 56 rounds of calculations for a batch of elements from 128 warp-level batches to 64. The inner loop backtracking is reduced from 7,168 to 3,584 times. Both versions have no LSU requests for the inner FMA loops. Within each batch, the average interval between the retirement of two adjacent FMA instructions on the same issue slot is **19.498 cycles and 19.499 cycles**. These data can directly measure the retirement rate. To further distinguish between issues, operand preparation, and FPU reception limitations, corresponding signals are needed. [Instructions Executed and Loop Statistics](results/loop_activity.csv)

The total duration from the first FMA retirement to the last is added together. In the eight-element version, this decreases from 309,467 cycles to 304,177 cycles, saving 5,290 cycles. There are 1,038 more cycles before the first FMA, and 1,810 cycles from the last FMA to the moment the last output write request is issued. In total, **2,442** cycles are saved across the eight output windows. Within these windows, counting instructions that use stack pointers as base addresses, the number of stack read requests received by LSU increases from 5 to 168. The number of requests cannot be directly converted into exclusive latency. [Block-by-block Time](results/tile_service.csv) · [Complete Execution Segment](results/service_summary.csv)

### Where has the saved time been spent?

Both sets of block consumption windows do not include L2 scanning. The eight-element version has an additional **5,514 non-scanning cycles** outside the window. Of these, 4,014 fall between the time when the consumer core reads the correct ready sequence up to the first request for that tile, 1,415 fall between the time when the initial write or previous block writes are completed until the next successful read of the ready sequence. Finally, there are an additional 85 non-scanning cycles. Both sets of consumer core perform 16 fetches of the fence and 8 releases of the fence. Each L2 bank is scanned 104 times, with the total scanning time only increasing by **136** cycles. Combining these three factors gives a total difference of **−2,442 + 5,514 + 136 = +3,208 cycles** cycles. Using the last output write request for each pair as a boundary, the four segments each take an additional 1,300, 628, 545, and 638 cycles, resulting in a total of 97 more cycles for the final drain. [Barriers and Scans](results/fence_roles.csv) · [Each pair of outputs and final drain](results/pair_progress.csv)

![Time variation of three sets of RTL end-to-end decomposition and each pair of outputs](results/interleave.png)

## Timing and reproduction

The RTL end-to-end cycle is from the start of the process to the return of the device to idle state. Any of the four L2 banks is scanning at any given time, and each scan is counted as one cycle. The block consumption window includes the request to read data from the first queue to the last write request (including the first and last cycles). The non-scanning cycles inside and outside the consumption window, plus all scanning cycles, exactly equal the total runtime of the process. SimX compares the differences in MCYCLE between each process during the host startup and waiting for event returns.

The following command reconstructs the table from the complete log archive. Numerical analysis is performed with Python 3.10+; Matplotlib is used additionally by `--plot`.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_ilp
python3 "$p/analyze.py" "$p/results"
python3 "$p/tile_service.py" "$p/results" --plot
python3 "$p/loop_activity.py" "$p/results"
```

During the initial simulation, prepare two warps, a dual-core Verilated model, and an observer using [The steps taken in the previous round of reproduction attempts.](../eight_heavy56_w2/README.md#reproduction). Return to the root directory of the repository and run the following commands using the same Linux/WSL environment. `--jobs 3` involves starting three independent processes; use `--jobs 1` when memory is limited.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_ilp
out="$PWD/reproduced-eight-heavy56-ilp"
bash "$p/build.sh" "$out"
python3 "$p/run_rtl.py" "$out" --jobs 3
python3 "$p/analyze.py" "$out"
python3 "$p/tile_service.py" "$out" --plot
python3 "$p/loop_activity.py" "$out"
```

In the next round, add [FMA's RTL Probes](../eight_heavy56_fma_trace/README.md) to the same image. Track instructions, scoreboards, operand collection, FPU reception, and retirement. This will help explain the approximately 19.5-week interval for the same launch slot.
