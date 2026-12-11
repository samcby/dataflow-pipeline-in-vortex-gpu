# GEMM followed by ReLU: separate kernels and fusion

## Scope and findings

This round of experiments focuses on the GEMM→ReLU process under both positive and negative mixed inputs. It compares the fusion version with independent ReLU and conventional fusion after the standard double-buffer GEMM, as well as the version with independent loader/compute. Additionally, grid-stride ReLU is introduced to reduce the CTA management overhead of independent activations.

All **45 host runs and 63 kernel launches passed**. Conventional fusion beat separate execution with grid-stride ReLU in all six primary configurations. Producer–consumer (PC) fusion used about 8.77% fewer cycles than conventional fusion on a single CTA at 64×32×256. A second input seed reproduced the cycle count. PC fusion was slower in the remaining primary configurations, illustrating the dependence on workload and CTA resources.

## 1. Hardware configuration and implementation

- Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1, standard timing SimX.
- 1 core, 8 hardware warps, 32 lanes/warp, issue width=4, 4 TCU blocks, 64 KiB LMEM; L2/L3 disabled. The hardware configuration follows the previous batch.
- The new application uses `tests/regression/gemm_relu`, leveraging the existing `build32-pipeline`; the old application and the original baseline remain unchanged. The RTL/SimX implementations are not modified.
- The same device module contains `gemm_base`, `gemm_pc`, `relu_k`, and `relu_grid_stride`. Each execution method uses the same binary, the same input, and the same buffer allocation order.
- The ordinary GEMM has 4 warps per CTA, with a PC of 4 compute + 1 loader. Both use two sets of A/B shared memory buffers. The PC follows the bitwise indexing and ready/free emptying protocols used in the previous validated batch.
- `mode=0` represents the non-activated GEMM control; `mode=1` represents the separate execution; `mode=2` represents the conventional fusion; `mode=3` represents the PC plus activated fusion. Both conventional fusion and PC fusion perform fmax on the accumulator after completing the entire K reduction, and then store the final result. This batch does not have an independent activation warp.
- The independent ReLU operation is performed out-of-place, from C→Y. With 128 threads per CTA, the default version has one element per thread. The grid-stride version limits it to two CTA, but all elements are covered through loops.

## 2. Correctness checks using mixed-sign inputs

The A/B elements are taken from `[-16,16]/16`, while the zero rows and columns are fixed. The input can be precisely represented in FP16, and the summation of products with K≤256 can also be precisely represented in FP32. The CPU uses integer dot products divided by 256 to obtain the reference value. Therefore, all outputs are compared using precise numerical comparisons, without the need to relax the floating-point tolerance. Positive and negative zeros are treated as equal in value.

Each case includes positive output, negative output, and zero output. Separate versions are downloaded additionally to verify the intermediate C, ensuring that GEMM itself is correct; the fused version checks the final ReLU output. The output hashes of all ReLU versions are completely consistent under the same shape/seed. A NaN sentinel is set as a pre-set value; elements that are not written back will trigger a check failure.

The M×N×K architecture covers resolutions of 64×32×16/48/64/256, 128×128×64/256. For 64×32×48, 64×32×256, and 128×128×64, a seed of 2026 is added, with a main seed of 1.

## 3. Measurement windows for core and uncore counters

Source code confirmation: The MPM counters in `sim/simx/core.cpp` are accumulated across launches; the global memory statistics in `sim/simx/processor.cpp` are cleared at each run/reset. The cache tags are also cleared during launch reset. The start/end_ns for event profiling are derived from the host clock.

Therefore, after each kernel is completed, the core cycle/instructions and global memory read/write requests are read first, and then the next kernel is started:

- The core count in the first stage starts at 0. In the second stage, the core count is calculated by subtracting the value of the previous snapshot from the value of the current snapshot.
- The number of memory requests is added together for each launch.
- The entire chain core cycle must equal the last cumulative snapshot of the core; the analysis script checks this invariant for each core individually.

The report presented here is for **Sum of simulation device execution cycles**. It includes the startup and cleanup of each kernel, but does not include the host submission intervals. The cache states of the kernels are not retained across launches, so these results cannot be directly used as the end-to-end latency of the warm-cache on the actual GPU.

In the initial statistics, the cumulative core snapshots were directly added together, with repeated calculations using GEMM. After discovery, the corrections were made according to the source code semantics, and all formal comparisons were re-performed. `counter_semantics=core-delta_uncore-per-launch_v2` is the final record identifier. The old smoke and the first matrix logs were only used for debugging purposes and were not included in the table below.

## 4. Device Cycle Comparison

The primary seed value in the table is 1. The lower the cycle, the better. The last two columns represent periodic changes; negative values indicate improvement.

| M×N×K | Separate ReLU | Separate grid-stride | Conventional fusion | PC fusion | conventional fusion vs. Optimized Separation | PC vs. conventional fusion |
| --- | --- | --- | --- | --- | --- | --- |
| 64×32×16 | 6882 | 5790 | 3451 | 3637 | -40.40% | +5.39% |
| 64×32×48 | 8875 | 7783 | 5444 | 5622 | -30.05% | +3.27% |
| 64×32×64 | 9857 | 8765 | 6442 | 6628 | -26.50% | +2.89% |
| 64×32×256 | 24267 | 23187 | 20825 | 18999 | -10.19% | -8.77% |
| 128×128×64 | 69335 | 57375 | 43658 | 52052 | -23.91% | +19.23% |
| 128×128×256 | 148472 | 136191 | 121769 | 150189 | -10.59% | +23.34% |

The 64×32×256 CTA has an average fusion time of 20,825 cycles, with a PC of 18,999. The second seed also results in 20,825/18,999 cycles. This case involves longer K cycles, allowing for overlapping loading and computation. There is no chance of the second CTA's concurrency being occupied by an additional loader. This is consistent with observations, and independent causal decomposition has not yet been completed.

The 128×128 corresponds to 8 CTA's. The 5-warp CTA of the PC has a maximum warp capacity of 1 CTA on the current 8-warp cores, while a regular 4-warp CTA has a capacity of 2 CTA's. The PC still lags behind with multiple CTA's, which is consistent with the previous round of resource comparisons.

## 5. Activation overhead and conventional fusion

| M×N×K | Pure GEMM cycles | Newly added cycles in fusion | New Fusion Instructions | Independent ReLU cycles | grid-stride ReLU cycles |
| --- | --- | --- | --- | --- | --- |
| 64×32×16 | 3283 | 168 | 64 | 3599 | 2507 |
| 64×32×48 | 5276 | 168 | 64 | 3599 | 2507 |
| 64×32×64 | 6274 | 168 | 64 | 3599 | 2507 |
| 64×32×256 | 20657 | 168 | 64 | 3626 | 2546 |
| 128×128×64 | 43107 | 551 | 512 | 26841 | 14881 |
| 128×128×256 | 120465 | 1304 | 512 | 27050 | 14769 |

In a single CTA, conventional fusion performs an additional 64 warp instructions. In an 8-CTA configuration, this increases to 512 warp instructions, meaning that each of the 16 accumulator elements of each computational warp is executed once, with fmax being applied. Independent ReLU operations require an additional round of scheduling, load/store, and kernel/CTA management. The grid-stride approach significantly reduces these management costs, but it is still necessary to read intermediate matrices and write the final output.

Here, pure GEMM operations and conventional fusion operations produce results that are written to the same final output address. When executing the instructions separately, write C first, then Y. The additional buffer address may affect the memory access timing; All methods allocate C/Y resources proportionally. No adjustments are made to the layout to account for the reduction in the number of buffers required during the fusion process.

## 6. Memory Traffic

The numbers represent the number of requests to the SimX global memory counter, including instructions, stack, and data requests. The total difference should not be directly interpreted as intermediate tensor bytes, nor should it be used to calculate energy consumption.

| M×N×K | Optimized Separate Read | Optimized Separation Write | conventional fusion | conventional fusion | PC read | PC write | Eliminated Logic C Write+Read Bytes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 64×32×16 | 489 | 264 | 228 | 136 | 233 | 138 | 16384 |
| 64×32×48 | 649 | 264 | 388 | 136 | 393 | 138 | 16384 |
| 64×32×64 | 729 | 264 | 468 | 136 | 473 | 138 | 16384 |
| 64×32×256 | 1689 | 264 | 1428 | 136 | 1433 | 138 | 16384 |
| 128×128×64 | 5947 | 2343 | 3909 | 1334 | 3639 | 1062 | 131072 |
| 128×128×256 | 13608 | 2325 | 11529 | 1273 | 11319 | 1062 | 131072 |

The fusion eliminates the need for single writes and reads of the entire intermediate C: 16 KiB for 64×32, and 128 KiB for 128×128. The actual physical requests are also affected by cache, code, and stack access.

In a 128×128×64 configuration, the read and write requests for the PC are fewer than those in a conventional fusion, but the cycle is longer. Data transfer, computational overlap, and CTA concurrency need to be evaluated together.

## 7. Questions for follow-up experiments

Priority research on warp resource allocation: Maintain the issue width, TCU/FPU/LSU quantities, and LMEM unchanged. Compare the changes in both execution methods under 8/16 hardware warp configurations. Check whether the differences due to multiple CTAs converge. This experiment requires the separate construction and reconfirmation of all valid configurations; it has not yet been executed.

The independent activation warp is not currently considered a source of benefit: the current ReLU is very lightweight, and conventional fusion is already cost-effective. If a true activation phase is added in the future, the transfer costs should be clearly measured. A heavier operator chain, such as GEMM→activation→GEMM, might provide more hidden opportunities for optimization. Cross-core/L2 and RTL parity remain to be addressed in the future.

## 8. Files and Reproduction

```bash
python3 'experiments/gemm_relu/run_relu.py' --phase matrix
python3 'experiments/gemm_relu/run_relu.py' --phase activation
python3 'experiments/gemm_relu/run_relu.py' --phase validation
python3 'experiments/gemm_relu/analyze_relu.py'
```

The source code images are located in this directory: `gemm_relu/`. `analysis.json` contains the log paths and summaries. `measurements.csv` stores the data for each individual case. The official batch log directories are as follows:

- [`relu_matrix_20261028T081809Z`](../../archive/logs/gemm_relu/relu_matrix_20261028T081809Z/)
- [`relu_activation_20261028T081828Z`](../../archive/logs/gemm_relu/relu_activation_20261028T081828Z/)
- [`relu_validation_20261028T082014Z`](../../archive/logs/gemm_relu/relu_validation_20261028T082014Z/)

This round of experiments is conducted at the kernel software/run-time API layer; the validation scope is SimX. It is not claimed to have been validated through RTL, XRT, FPGA, or PPA methods.
