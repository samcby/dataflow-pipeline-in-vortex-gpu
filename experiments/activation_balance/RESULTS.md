# Activation warp allocation and loop unrolling

All 78 timing SimX runs passed exact CPU-reference checks, covered positive, negative and zero values, and passed output-hash checks. With two activation warps and four-way element unrolling, the three-stage pipeline narrowed the gap to the two-stage baseline. The baseline remained faster in this single-persistent-CTA study.

## 1. Research Questions and Control Conditions

The previous round of three-phase actual execution phase overlapped, but it was slower than the two-phase approach. This batch changes the activation warp number and cycle expansion, and we will check whether load distribution and instruction organization can improve the results.

- Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1.
- 1 core, 32 lanes, issue width=4, 4 TCU blocks; 1 block each for ALU/LSU/FPU; 64 KiB of LMEM, LSU pending=16, AMO RS=8, L2/L3 disabled. The main experiment consists of 16 hardware warps, with an additional 8-warp control group.
- New application `tests/regression/activation_balance` retains conventional fusion, two-stage, and three-stage methods. The original application `persistent_pipeline` and its results are not covered. Conventional fusion continues to support A/B prefetch across output tiles.
- The computation still requires 4 warps, and the loading still requires 1 warp. The three-stage activation requires 1/2 warp, and the total CTA requires 6/7 warps. Additional activation warps do not increase the number of FPU/LSU blocks, but they do increase the number of warps used per CTA context.
- Each output tile is 64×32 in size. M=64, N=32×number of tiles used, K=16/64. The A/B depth is fixed at 2. The queue depth of C is 1/2, which corresponds to 14/22 KiB of SMEM per CTA. The average size of a fused file, considering both single-phase and two-phase formats, is 6 KiB.

`A1/U4` represents an activation warp. Each outer loop processes four groups, with one element per group per lane. This is a compile-time loop unrolling, and the SIMD width is not expanded by four times. The number of elements in the current tile is divisible by `32 × activation_warps × unroll`, so there is no out-of-bounds at the end of the unrolling.

The participants for the "ready/free" state have been changed to `4 + activation_warps`; the input "ready/free" remains at 5. The two activation warps process non-overlapping rows, and the C slots are released only after all processing is complete. The LSU drain semantics from BAR are retained, with trailing empty slots preserved.

## 2. Fairness and Correctness

The source code hashes for all stages and resource configuration are consistent. The device binaries for 8/16-warp and debug/normal are also consistent in hash. The conventional fusion and two-stage methods accurately reproduce all six shapes from the previous cycle, instructions, global request counts, and output hash.

The new three-stage cycle is a method of template-based allocation, which differs slightly from the previous round of function layout/code generation. The new baseline should use the current round’s `A1/U1` values. Any slight changes compared to the previous round should not be attributed to the number of warps used. All of these improvements in this round were measured against a baseline within the same new application.

Input still the exact FP16 value of `[-16,16]/16`. The CPU uses integer dot products and divides by 256, including zero rows/columns and positive/negative results. Output pre-fills NaN for missing checks. 36 main matrices, 6 smoke cases, 14 stage position/seed/queue control cases, 6 8-warp comparisons, 12 key repetitions, and 4 debug trace cases.

## 3. Device cycles for the primary comparison

16 hardware warps, C depth=1, seed=1. The lower the cycle, the better.

| Output Tiles | K | Conventional fusion | Two-stage | A1/U1 | A1/U4 | A2/U1 | A2/U4 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 16 | 3512 | 3809 | 12851 | 9624 | 8208 | 6570 |
| 1 | 64 | 6701 | 6792 | 15998 | 12600 | 11190 | 9553 |
| 2 | 16 | 6076 | 5958 | 23646 | 16664 | 13829 | 10648 |
| 2 | 64 | 12728 | 11605 | 26571 | 19843 | 17288 | 14087 |
| 5 | 16 | 12759 | 12065 | 54608 | 37406 | 30325 | 22285 |
| 5 | 64 | 28396 | 26660 | 57619 | 41232 | 35128 | 27586 |

5 Output Tiles, K=64 Resources and Instruction Comparison:

| Mapping | CTA warps | SMEM bytes | cycles | instructions | Cycle vs Two-Stage |
| --- | --- | --- | --- | --- | --- |
| Conventional fusion | 4 | 6144 | 28396 | 7946 | +6.51% |
| Two-stage | 5 | 6144 | 26660 | 7298 | +0.00% |
| A1/U1 | 6 | 14336 | 57619 | 11768 | +116.13% |
| A1/U4 | 6 | 14336 | 41232 | 10568 | +54.66% |
| A2/U1 | 7 | 14336 | 35128 | 11972 | +31.76% |
| A2/U4 | 7 | 14336 | 27586 | 10772 | +3.47% |

Changing the activation warp number and cycle expansion can reduce the cycle time of this three-stage prototype. Cycle expansion reduces the number of retired instructions by 1200 for 5-tile, K=64 configuration. The two warps themselves slightly increase the total number of instructions, but significantly shorten the execution cycle. It is worth optimizing the parallel degree of the support phase and the cycle organization. There is no causal relationship between cycle-by-cycle isolation scheduling, memory access latency, and code generation.

## 4. Where is ReLU placed?

In four compute warps, the accumulator performs ReLU operations. The results are then passed to the output warp through the same C queue. The output warp reads from the read-only shared memory and writes to the global memory. Ultimately, the same GEMM→ReLU output is verified, and no final calculations are discarded.

| Mapping | consumer ReLU cycles | producer ReLU + consumer copy cycles | Cyclic Variation |
| --- | --- | --- | --- |
| A1/U1 | 57619 | 58945 | +2.30% |
| A1/U4 | 41232 | 40647 | -1.42% |
| A2/U1 | 35128 | 36697 | +4.47% |
| A2/U4 | 27586 | 28626 | +3.77% |

Moving the ReLU does not result in a stable improvement. It cannot be assumed that the current overhead mainly comes from a single fmax operation. This comparison also changes the arithmetic positions and scheduling relationships, and should not be considered as an exact measurement of pure FPU latency or pure shared memory overhead. Input handling, shared memory access for a complete C tile, final output, and handshake operations still exist.

## 5. Queues and Hardware Warps

Expanded version of the C depth=1/2 architecture:

| K | Mapping | depth1 cycles | depth2 cycles | Cyclic Variation |
| --- | --- | --- | --- | --- |
| 16 | A1/U4 | 37406 | 37082 | -0.87% |
| 64 | A1/U4 | 41232 | 40476 | -1.83% |
| 16 | A2/U4 | 22285 | 21574 | -3.19% |
| 64 | A2/U4 | 27586 | 27516 | -0.25% |

depth2 increases by 8 KiB in SMEM; this batch does not change the conclusion that the three-stage approach is still slower than the two-stage approach. The output queue depth cannot be used as a substitute for stage parallelism.

Comparison of 16/8 hardware warps for fixing the same CTA workload:

| Mapping | 16 hardware warp cycles | 8 hardware warp cycles |
| --- | --- | --- |
| Conventional fusion | 28396 | 28456 |
| Two-stage | 26660 | 26782 |
| A1/U1 | 57619 | 57605 |
| A1/U4 | 41232 | 41199 |
| A2/U1 | 35128 | 35262 |
| A2/U4 | 27586 | 27599 |

All current CTA's only require 4/5/6/7 warps. An 8-warp configuration is sufficient to handle them. This only examines the sensitivity of a single CTA to hardware warp capacity. It does not represent the results of multiple CTAs residing together, nor is it an equal-area comparison.

## 6. Repetition and trace

The following configuration includes the main matrix, two additional repetitions, as well as corresponding debug operations. All cores/memory configurations are consistent with each other. The second “seed” passes the correctness check individually.

| Mapping | Number of Observations with the Same Configuration | min cycles | median cycles | max cycles |
| --- | --- | --- | --- | --- |
| Conventional fusion | 3 | 28396 | 28396 | 28396 |
| Two-stage | 3 | 26660 | 26660 | 26660 |
| A1/U1 | 4 | 57619 | 57619.0 | 57619 |
| A1/U4 | 4 | 41232 | 41232.0 | 41232 |
| A2/U1 | 4 | 35128 | 35128.0 | 35128 |
| A2/U4 | 4 | 27586 | 27586.0 | 27586 |

| Mapping | DXA transfers | WGMMA events | FMIN_MAX events | activation span median | Activation events within the next compute window | Sum of the same ticks |
| --- | --- | --- | --- | --- | --- | --- |
| A1/U1 | 40 | 2560 | 320 | 9581 | 74 | 9 |
| A1/U4 | 40 | 2560 | 320 | 6356 | 110 | 12 |
| A2/U1 | 40 | 2560 | 320 | 5162 | 143 | 9 |
| A2/U4 | 40 | 2560 | 320 | 3489 | 231 | 12 |

Each version executes the same number of DXA, WGMMA, and ReLU events. The activation for each output tile begins after all K reductions in that tile have been completed. The events are grouped by order within each warp, and the total number of events is checked. See `activity_a*_u*.csv` for the window details.

The activation span is the duration between the first and last FMIN_MAX events, including memory access, instruction dependencies, and scheduling waits. It does not include pure FPU delays, the complete epilogue time, or hardware utilization. Window overlap and events occurring at the same tick are evidence of actual overlap, not separate proofs of performance benefits.

## 7. Range and Next Steps

These experiments show that a significant portion of the severe degradation in the first three stages can be improved through better activation work distribution and cycle organization. However, the lightweight ReLU has yet to be proven to be worth separating from the accumulator fusion path. The standard fusion/two-stage approach avoids the additional shared memory transfers required by the complete C tile, and remains an important comparison.

The next priority is to expand from a single CTA to multiple persistent CTA. Under 8/16 hardware warps, it will be checked whether the improvements in A2/U4 can offset the cost increase of 5 to 7 warps per CTA. Each CTA still needs to continuously process multiple output tiles. The length of the K or tile sequence can also be extended to observe the relationship between filling/emptying costs and computational complexity. Then, a more intensive post-processing or finer-grained output blocks can be chosen for expansion. After completing these internal comparisons, the cross-core queue/KMU placement can be expanded. No changes were made to the upstream RTL/SimX this round, and no RTL, XRT, or PPA conclusions were added due to no previous RTL builds being rerun.

## 8. Reproduction and Documentation

```bash
python3 'experiments/activation_balance/run_balance.py' --phase smoke --warps 16
python3 'experiments/activation_balance/run_balance.py' --phase matrix --warps 16
python3 'experiments/activation_balance/run_balance.py' --phase controls --warps 16
python3 'experiments/activation_balance/run_balance.py' --phase repeat --warps 16
python3 'experiments/activation_balance/run_balance.py' --phase trace --warps 16
python3 'experiments/activation_balance/run_balance.py' --phase capacity --warps 8
python3 'experiments/activation_balance/analyze_balance.py'
```

The new source code image is located at `activation_balance/`, and the generation process is at `prepare_sources.py`; it stops when the old source code hash does not match. The script runs to save the command for each instance, source code, device binary/dump, complete valid configuration, and compressed trace. `measurements.csv` represents the total number of instances, and `analysis.json` saves the verified summary and log path.
