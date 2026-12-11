# Distributing work across persistent CTAs

All 148 timing SimX runs passed numerical checks. The source and device binary match the preceding study. The sweep varies the matrix dimensions, K, CTA count and 8/16 hardware warp slots. The three-stage result depends jointly on role allocation and CTA count. Some configurations beat two stages, while others were substantially slower.

## 1. Experimental Problem and Control Conditions

The main matrix is fixed at M=256 and N=128, resulting in 16 64×32 output tiles. K=64/256, and the number of CTA's is g=1/2/4/8. Each CTA processes 16/8/4/2 consecutive output tiles respectively. CTA i processes tiles i, i+g, i+2g, etc., so the pipeline is not reduced to having only one output per CTA.

- Vortex v3.0 fixed submission, `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1.
- 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM; LSU pending=16, AMO RS=8, L2/L3 disabled. There are 8/16 complete and valid configurations, with only a difference in NUM_WARPS.
- The unchanged `tests/regression/activation_balance` application uses the same application, RTL and SimX source as the previous study. All runs match the prior source hashes and device binary SHA256: `1eec69a52b6e41c884665a38867f3bc2d7754f373ef9acfea7797c1aa392669d`.
- The conventional fusion uses 4 warps, 6 KiB of SMEM; the two-stage approach uses 4 compute + 1 loader, 6 KiB. The three-stage A1/U4 approach uses 4 compute + 1 loader + 1 activation, while A2/U4 uses 2 activations. In total, this approach uses 6/7 warps, 14 KiB. The depth of A/B is 2, and the depth of C is 1.
- The conventional fusion retains prefetching across output tiles. The two-stage ReLU is kept within the compute accumulator, while the three-stage version is transferred via the shared memory C queue. Synchronization includes the original BAR in the LSU drain and the tail emptying.

Changing g also affects the number of CTA management operations, the length of the pipeline per CTA, the order of tile traversal, cache reuse, and residency competition. This is an overall comparison of the actual scheduling schemes, and it is not possible to attribute all cycle changes solely to occupancy. Increasing the hardware warp also has context and scheduling state capacity costs; therefore, no area-equivalent comparison was performed in this experiment.

## 2. Accuracy and Progress

All usage cases check the precise CPU reference, coverage of positive/negative/zero inputs, NaN sentinels, and the final output hash. Under the same matrix/seed, the hashes of each execution method, CTA count, and hardware warp configuration are consistent.

Additionally, 9 output tiles were allocated to 4 CTA's (3/2/2/2), and 15 tiles were allocated to 8 CTA's (2/2/2/2/2/2/2/1). This resulted in an uneven distribution of tiles, odd number of queue algebras, and the situation where the last CTA had only one output. The matrix dimensions remained aligned with the tiles, and there were no test parts with boundary tiles.

Main scanning: 64 cases; multiple CTA smoke: 4 cases; uneven allocation/seed verification: 24 cases; critical repetition: 32 cases; second seed review for the optimal number of CTA cases: 16 cases; debug trace: 8 cases. The formal repetitions and debug cycles/instructions/global requests for the same configuration are all consistent.

## 3. Complete scans with a fixed total workload

The lower the cycle, the better. Both A1/A2 involve four sets of loop unrolling and three stages.

| hardware warps | K | CTA number: g | Every CTA tile | Conventional fusion | Two-stage | Three-stage A1/U4 | Three-stage A2/U4 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 64 | 1 | 16 | 94515 | 85753 | 119429 | 80797 |
| 8 | 64 | 2 | 8 | 85374 | 86919 | 124785 | 85227 |
| 8 | 64 | 4 | 4 | 85148 | 88134 | 134627 | 93373 |
| 8 | 64 | 8 | 2 | 87660 | 92142 | 154670 | 110447 |
| 8 | 256 | 1 | 16 | 381134 | 275915 | 268148 | 267631 |
| 8 | 256 | 2 | 8 | 243546 | 278276 | 277019 | 276635 |
| 8 | 256 | 4 | 4 | 242342 | 280850 | 292294 | 285096 |
| 8 | 256 | 8 | 2 | 249166 | 285668 | 323810 | 305849 |
| 16 | 64 | 1 | 16 | 94183 | 85747 | 119460 | 81384 |
| 16 | 64 | 2 | 8 | 85592 | 83192 | 80423 | 81546 |
| 16 | 64 | 4 | 4 | 85132 | 86076 | 83944 | 81637 |
| 16 | 64 | 8 | 2 | 89120 | 86653 | 86223 | 87550 |
| 16 | 256 | 1 | 16 | 381125 | 275500 | 268581 | 267977 |
| 16 | 256 | 2 | 8 | 245920 | 237088 | 236663 | 238445 |
| 16 | 256 | 4 | 4 | 243789 | 243503 | 239828 | 241747 |
| 16 | 256 | 8 | 2 | 245471 | 241169 | 243353 | 250095 |

## 4. Select the optimal number of CTA within the scanning range for each method

The following methods each select the minimum period based on g=1/2/4/8; The parentheses indicate the corresponding values of g. In the last two columns, choose the “3-stage” option from A1/A2. This corresponds to the best results obtained through single-stage fusion and two-stage fusion methods. Negative values indicate a shorter three-phase cycle.

| hardware warps | K | Best conventional fusion | Best Two-Stage | Best A1/U4 | Best A2/U4 | Best Three-Stage vs. Ordinary | Best Three-Stage vs Two-Stage |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 64 | 85148 (g=4) | 85753 (g=1) | 119429 (g=1) | 80797 (g=1) | -5.11% | -5.78% |
| 8 | 256 | 242342 (g=4) | 275915 (g=1) | 268148 (g=1) | 267631 (g=1) | +10.44% | -3.00% |
| 16 | 64 | 85132 (g=4) | 83192 (g=2) | 80423 (g=2) | 81384 (g=1) | -5.53% | -3.33% |
| 16 | 256 | 243789 (g=4) | 237088 (g=2) | 236663 (g=2) | 238445 (g=2) | -2.92% | -0.18% |

Main Observations:

- 8-warp, K=64: The optimal three-stage configuration is A2/U4, g=1, with 80,797 cycles; the optimal conventional fusion is g=4, with 85,148 cycles. The current three-stage configuration can achieve a slight practical gain, but increasing the number of CTA will lead to a significant degradation.
- 16-warp, K=64: The optimal three-stage switch is A1/U4, g=2, with 80,423 cycles. This is approximately 3.33% less than the optimal two-stage approach (83,192 cycles), and 5.53% less than the optimal single fusion approach (85,132 cycles). The optimal activation distribution for a single CTA is not always the best for multiple CTAs.
- 8-warp, K=256: Best conventional fusion, 242,342 cycles, still faster than the best three-stage method with 267,631 cycles. Just looking at the 381,134 cycles for conventional fusion at g=1 would exaggerate the relative advantage of parallelization; it is necessary to allow conventional fusion to also choose an appropriate CTA number.
- 16-warp, K=256: Best three-phase result is 236,663, which is only about 0.18% different from the best two-phase result of 237,088. This should be considered a very close result within this batch, and no generalized conclusion on a significant stability advantage should be drawn.

These minimum values are merely the best points within the current scan range, and cannot be considered as the global optimal scheduling strategy. Compared to the previous round of 5 output tiles, the length of this batch's M/N, footprint, and tile sequence has also changed. The new gains cannot be simply interpreted as "the sequence is longer".

## 5. The second seed reviews the optimal points

Select the best g for each method based on the complete matrix with seed=1. Then, recheck with seed=2026, without having to select g again for the second seed.

| hardware warps | K | Method | The selected g | seed1 cycles | seed2026 cycles |
| --- | --- | --- | --- | --- | --- |
| 8 | 64 | Conventional fusion | 4 | 85148 | 85148 |
| 8 | 64 | Two-stage | 1 | 85753 | 85753 |
| 8 | 64 | Three-stage A1/U4 | 1 | 119429 | 119429 |
| 8 | 64 | Three-stage A2/U4 | 1 | 80797 | 80797 |
| 8 | 256 | Conventional fusion | 4 | 242342 | 242342 |
| 8 | 256 | Two-stage | 1 | 275915 | 275915 |
| 8 | 256 | Three-stage A1/U4 | 1 | 268148 | 268148 |
| 8 | 256 | Three-stage A2/U4 | 1 | 267631 | 267631 |
| 16 | 64 | Conventional fusion | 4 | 85132 | 85132 |
| 16 | 64 | Two-stage | 2 | 83192 | 83192 |
| 16 | 64 | Three-stage A1/U4 | 2 | 80423 | 80423 |
| 16 | 64 | Three-stage A2/U4 | 1 | 81384 | 81384 |
| 16 | 256 | Conventional fusion | 4 | 243789 | 243789 |
| 16 | 256 | Two-stage | 2 | 237088 | 237088 |
| 16 | 256 | Three-stage A1/U4 | 2 | 236663 | 236663 |
| 16 | 256 | Three-stage A2/U4 | 2 | 238445 | 238445 |

## 6. Actual CTA residency and workload

Use the existing dispatch and tmask=0 exit events to reconstruct the logic CTA lifecycle. Identify the logic CTA by blockIdx. Allow the hardware slot ID to be reused by subsequent CTA's. Each allocation/exit is paired, appears in all ranks, and leaves no remaining warps.

| hardware warps | g | Method | Peak Live Warp | Peak has started but not yet ended CTA | Peak values survive simultaneously across all warps in CTA |
| --- | --- | --- | --- | --- | --- |
| 8 | 8 | Conventional fusion | 8 | 3 | 2 |
| 8 | 8 | Two-stage | 8 | 3 | 1 |
| 8 | 8 | Three-stage A2/U4 | 8 | 2 | 1 |
| 16 | 8 | Conventional fusion | 16 | 5 | 4 |
| 16 | 8 | Two-stage | 16 | 4 | 3 |
| 16 | 8 | Three-stage A2/U4 | 16 | 4 | 2 |
| 16 | 2 | Three-stage A1/U4 | 12 | 2 | 2 |
| 16 | 2 | Three-stage A2/U4 | 14 | 2 | 2 |

The dispatcher allocates tasks per warp, so it is possible for some CTA to occupy only a portion of warps. The peak values in the table may occur at different times, and should not be considered as a time-average occupancy. The dispatch logs do not have precise timestamps, and the preceding_trace_cycle in the CSV file is used only for locating adjacent traces.

At 16-warp and g=2, both A1 and A2 have two CTA's with their full warp remaining, using 12/14 warps each. The lower cycles of A1 cannot be explained solely by "more complete CTA's remaining"; scheduling, launching, and memory access competition at different stages still need further differentiation.

Collect the WGMMA and FMIN_MAX based on the physical warp and the current logical CTA/rank. Check the number of tiles, the number of K iterations, and all participants for each CTA. All values are for M=256, N=128, K=64, so the workload should be the same for all cases.

| hardware warps | g | Method | DXA transfers | WGMMA events | ReLU events | Next activation events within the calculation window | Counting the intersection over the same tick according to CTA |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 8 | Conventional fusion | 128 | 8192 | 1024 | 0 | 0 |
| 8 | 8 | Two-stage | 128 | 8192 | 1024 | 0 | 0 |
| 8 | 8 | Three-stage A2/U4 | 128 | 8192 | 1024 | 457 | 28 |
| 16 | 8 | Conventional fusion | 128 | 8192 | 1024 | 0 | 0 |
| 16 | 8 | Two-stage | 128 | 8192 | 1024 | 0 | 0 |
| 16 | 8 | Three-stage A2/U4 | 128 | 8192 | 1024 | 222 | 7 |
| 16 | 2 | Three-stage A1/U4 | 128 | 8192 | 1024 | 592 | 13 |
| 16 | 2 | Three-stage A2/U4 | 128 | 8192 | 1024 | 152 | 9 |

The activation of all outputs in the three-stage process begins only after the complete K-reduction of that output has been performed. In the conventional fusion/two-stage check, each computational warp processes its output row only after completing its own K-reduction. Output overlap occurs only within the same logical CTA, to avoid mistaking the independent execution of two CTA's for overlapping execution within that CTA.

The intersection of the event window and the same tick represents overlapping evidence, not utilization rate or pure FPU latency. The global memory request count includes data, instructions, and the stack, and cannot be directly interpreted as tensor bytes, bandwidth, or energy consumption. The contributions of shared memory, LSU drain, cache, and scheduling have not yet been quantified separately.

## 7. Repeated execution

The cycle range for the main matrix, two additional repetitions, and the corresponding debug runs is as follows; the second seed is listed separately in the previous section.

| hardware warps | g | Method | Same Input Observation Counts | min cycles | max cycles |
| --- | --- | --- | --- | --- | --- |
| 8 | 4 | Conventional fusion | 3 | 85148 | 85148 |
| 8 | 4 | Two-stage | 3 | 88134 | 88134 |
| 8 | 4 | Three-stage A1/U4 | 3 | 134627 | 134627 |
| 8 | 4 | Three-stage A2/U4 | 3 | 93373 | 93373 |
| 8 | 8 | Conventional fusion | 4 | 87660 | 87660 |
| 8 | 8 | Two-stage | 4 | 92142 | 92142 |
| 8 | 8 | Three-stage A1/U4 | 3 | 154670 | 154670 |
| 8 | 8 | Three-stage A2/U4 | 4 | 110447 | 110447 |
| 16 | 4 | Conventional fusion | 3 | 85132 | 85132 |
| 16 | 4 | Two-stage | 3 | 86076 | 86076 |
| 16 | 4 | Three-stage A1/U4 | 3 | 83944 | 83944 |
| 16 | 4 | Three-stage A2/U4 | 3 | 81637 | 81637 |
| 16 | 8 | Conventional fusion | 4 | 89120 | 89120 |
| 16 | 8 | Two-stage | 4 | 86653 | 86653 |
| 16 | 8 | Three-stage A1/U4 | 3 | 86223 | 86223 |
| 16 | 8 | Three-stage A2/U4 | 4 | 87550 | 87550 |

## 8. Current Conclusions and Next Steps

The allocation of multiple CTAs within the kernel and uneven persistent tiles was successfully completed in this batch of tests. The three-stage approach has already surpassed the two-stage strong baseline in some configurations, but the benefits are conditional: stage allocation, the number of CTAs, and the hardware warp budget must be considered together. Current evidence does not support the use of more activation warps or more CTAs in a fixed manner.

The next batch can first form a small selection list: choose the conventional fusion/two-stage/three-stage method and g based on K, the total number of tiles, and the hardware warp capacity. Then, use the new shape that was not selected to check generalization. If switching to cross-core queues, the memory visibility, progress, and KMU placement of the atomic queues should be verified separately. Cross-core correctness cannot be inferred from the success within this batch of cores.

This round did not implement an automatic compiler/RFQ, did not re-run the previously timed-out RTL build, and did not result in any new RTL/XRT, FPGA, or PPA conclusions.

## 9. Reproduction and Documentation

```bash
python3 'experiments/multi_cta/run_multi.py' --phase smoke --warps 8
python3 'experiments/multi_cta/run_multi.py' --phase matrix --warps 8
python3 'experiments/multi_cta/run_multi.py' --phase matrix --warps 16
python3 'experiments/multi_cta/run_multi.py' --phase finish --warps 8
python3 'experiments/multi_cta/run_multi.py' --phase finish --warps 16
python3 'experiments/multi_cta/run_multi.py' --phase best --warps 8
python3 'experiments/multi_cta/run_multi.py' --phase best --warps 16
python3 'experiments/multi_cta/run_multi.py' --phase besttrace --warps 16
python3 'experiments/multi_cta/analyze_multi.py'
```

The execution order is as follows: first, validation; then, repeat; finally, trace. The “best” value depends on the complete configuration matrix. `measurements.csv`: Stores all individual data records. `analysis.json`: Stores summaries and information regarding the sources of the data. `*_residency.csv`/`*_activity.csv`: Stores detailed records of each individual event. The source code, device binary/dump files, complete configuration files, and compressed trace data are all retained in each batch of logs.
