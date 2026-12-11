# A three-stage intra-core pipeline for consecutive output tiles

## Results at a glance

The conventional fusion, two-stage and three-stage kernels each use one CTA to process consecutive output tiles. All 44 SimX runs passed exact numerical checks on mixed-sign inputs. The three-stage shared-memory output queue supports one or two slots and a final drain. Traces show compute on tile j+1 overlapping activation on tile j.

The current three-stage process is significantly slower compared to the two-stage or conventional integration methods. The main observation is that the processing time for individual activations is quite long. Increasing the depth of the output queue only results in minor improvements. At this stage, only functional and data flow verifications have been completed. No conclusion regarding the three-stage acceleration process has been reached yet.

## 1. Platform and Fair Comparison

- Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1.
- The main experiment consists of 1 core, 16 hardware warps, 32 lanes/warp, issue width=4, 4 TCU blocks, and 64 KiB of LMEM. There is 1 block each for the ALU/LSU/FPU, with LSU pending=16, AMO RS=8, and L2/L3 disabled.
- The new application is for `tests/regression/persistent_pipeline`. The old application and the old baseline are retained. The RTL/SimX source code has not been modified.
- All three versions process multiple complete output tiles in sequence, with each CTA being activated only once. Conventional fusion uses 4 warps; the independent loader with two stages uses 5 warps; the independent loader/compute/activation three-stage approach uses 6 warps.
- The standard fusion mechanism also supports A/B prefetching across output tiles. In the initial version, prefetching was only performed within each output tile. Later improvements involved rerunning all official comparisons to avoid mistaking differences in prefetching strategies for the full benefits of dedicated warps. The initial logs are retained but not mixed into the following table.
- Each output tile is 64×32. K must be fully reduced before it can enter the ReLU function. The main matrix is M=64, N=32×number of output tiles.
- The A/B dual-buffer occupies 6 KiB. The three-stage C queue occupies 8/16 KiB respectively, so the shared memory per CTA is 14/22 KiB. For conventional fusion and two-stage methods, it is 6 KiB.

## 2. Queue Protocol

The input queue uses barrier slots 0/1 to indicate readiness, and 2/3 to indicate availability. It is handled by 1 loader + 4 compute warps. The input sequence is also continuous at the output tile boundaries, supporting cross-output prefetching.

The output queue uses slots 4/5 to indicate "ready" and 6/7 to indicate "free". It is processed by 4 compute + 1 activation warps. The compute phase involves storing the complete accumulator in shared memory before becoming "ready". The activation phase waits to read data, execute ReLU, write the final output, and then becomes "free" again. The compute phase can calculate the next output tile while processing old results during the activation phase, but must wait until the C slot is freed before overwriting it.

The existing implementation of BAR/arrive is waiting for the LSU to empty; SimX is located at `sfu_unit.cpp`, and RTL is located at `VX_core.sv`/`VX_wctl_unit.sv`. The prototype follows this semantics, without adding idealized zero-cost communications. The input and output queues complete the tail free handshake before exiting the CTA.

## 3. Accuracy and Scope

The main experiment covered the output tile count of 1/2/5, K=16/64, and three methods, totaling 18 cases. Subsequently, additional runs were performed with C depth=2, a second seed, an 8-warp comparison, debug traces, and key case repetitions.

CPU reference follows the precise dyadic input format: A/B is represented as `[-16,16]/16`, consisting of zero rows and zero columns. Both FP16 inputs and FP32 dot products within the range of K can be accurately represented. All methods and queue-depth output hashes are identical for the same input; failure occurs if no NaN sentinels are written back.

There is only one permanent call-to-action button for all of the formal examples. The interleaving between multiple persistent CTAs has not been verified yet, and cross-core communication has not been implemented yet.

## 4. Cycle Results

The main experiment uses a 16 hardware warps, C depth=1, and seed=1. The lower the cycle, the better.

| Number of output tiles | K | Conventional fusion | Two-stage | Three-stage | Three-stage vs Two-stage |
| --- | --- | --- | --- | --- | --- |
| 1 | 16 | 3512 | 3809 | 13060 | +242.87% |
| 1 | 64 | 6701 | 6792 | 16068 | +136.57% |
| 2 | 16 | 6076 | 5958 | 23546 | +295.20% |
| 2 | 64 | 12728 | 11605 | 26831 | +131.20% |
| 5 | 16 | 12759 | 12065 | 54516 | +351.85% |
| 5 | 64 | 28396 | 26660 | 58421 | +119.13% |

It is not possible to directly compare the absolute cycle with applications that use different binary/scheduling methods from the previous rounds. Here, we mainly compare three organizational methods within the same new application, including filling, emptying, synchronization, and storage costs.

## 5. Output Queue Depth

5 output tiles, 16 hardware warps:

| K | depth1 cycles | depth1 SMEM bytes | depth2 cycles | depth2 SMEM bytes | depth2 cycle variation |
| --- | --- | --- | --- | --- | --- |
| 16 | 54516 | 14336 | 54620 | 22528 | +0.19% |
| 64 | 58421 | 14336 | 58222 | 22528 | -0.34% |

depth2 occupies 8 KiB of shared memory, but the variation in this group's cycles is very small. Therefore, treating deepening the output queue as an effective method to solve the current bottleneck is not feasible.

The key 5-tile, K=64 case is repeated three times, with the following ranges. There may be slight differences in cycles between different seeds/batches, but these minor differences are not considered to be significant.

| Mode: 2 Normal/3 Two-Stage/4 Three-Stage | C depth | min cycles | median cycles | max cycles |
| --- | --- | --- | --- | --- |
| 2 | 1 | 28396 | 28396 | 28396 |
| 3 | 1 | 26660 | 26660 | 26660 |
| 4 | 1 | 58421 | 58421 | 58421 |
| 4 | 2 | 58222 | 58222 | 58222 |

## 6. Actual Phase Overlap

Use existing SimX debug events without inserted kernel timestamps. Under the current configuration, each tile output and each warp calculation involves `(K/16)×32` WGMMA operations to process uops; in two-stage calculations, each warp involves 16 FMIN_MAX operations, and in three-stage independent activation, each tile output involves 64 FMIN_MAX operations. Group by the order within each warp, and verify the total number of events.

| mode | DXA transfers | WGMMA compute events | activation FMIN_MAX events | activation(j) is an event that occurs within the time window of compute(j+1). | Sum of different tick counts in the same cycle as the next tile TCU event |
| --- | --- | --- | --- | --- | --- |
| 3 | 40 | 2560 | 320 | 0 | 0 |
| 4 | 40 | 2560 | 320 | 71 | 11 |

In the three-stage architecture, the first execution event for each output tile's activation occurs later than all the WGMMA calculations for that tile. In the two-stage fusion epilogue, each warp processes its own K-reduction before processing its output rows, without waiting for the independent output rows of other warps. The three-stage architecture observes overlapping calculations/activations across output tiles. The window overlap count does not equal the hardware utilization rate, and the windows also include memory access and scheduling delays. For details on the output time windows, refer to `activity_v3.csv` and `activity_v4.csv`.

Currently, the activation process involves a step-by-step traversal of 2048 FP32 elements. This process includes operations such as shared memory reading, calculation of fmax, and final storage of results. Its activity range is significantly longer than that of the next tile in the WGMMA hierarchy. Therefore, even if there is any overlap between their activity ranges, the total throughput may still be limited by the capacity of the activation mechanism. The core-level LSU functions, queue management, and register/stack management involved in BAR may also contribute to the overall cost. However, the exact causal relationships between these factors and the total cost have not been fully analyzed yet.

## 7. RTL Small-Scale Inspection

RTL batch status: `complete`. Each case uses one CTA, K=16 and seed 1. Device cycles come from each backend's `CHAIN cycles`. Before ReLU the CPU reference covers positive, negative and zero values. The numerical check compares the post-ReLU output element by element.

| Number of output tiles | K | Method | SimX Cycle | SimX Output Hash | SimX Inspection | RTL Cycle | RTL Output Hash | RTL Inspection | Both ends of the output |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 16 | Conventional fusion | 3512 | 6522507862531244837 | Through | 3761 | 6522507862531244837 | Through | Match |
| 1 | 16 | Three-stage | 13060 | 6522507862531244837 | Through | 13171 | 6522507862531244837 | Through | Match |
| 2 | 16 | Three-stage | 23546 | 8590685684391723813 | Through | 23585 | 8590685684391723813 | Through | Match |

Output hashes matched for 3/3 paired SimX/RTL inputs, and both backends reported the same CPU-reference sample distribution. All runs in this batch used kernel image SHA-256 `f661298f4e34260623edf0cad006ada8838f985729367a6642cf7ff00312c403`.

The single-tile case checks the initial loading and finalization phases. The two-tile three-phase case will also reuse the same output slot. The device cycle describes two models under this small-scale input, with coverage limited to single-core and single CTA scenarios.

## 8. Next step

Prioritize the decomposition of activation costs. For example, compare 1/2 an activation warp (retaining 4 computational warps), and use stage-role to distinguish the differences between shared memory transfers and conventional fusion. Alternatively, use continuous element partitioning to increase the parallel memory access for a single activation warp. When expanding resources, still record the total warp/SMEM cost.

It should continue to maintain the conventional fusion strong baseline that supports cross-output prefetching. After verifying multiple persistent CTA's, the L2 atomic queue and KMU placement will be expanded. The complete WASP compiler/RFQ, PPA, and cross-core results are not yet within the current completion scope.

## 9. Reproduction

```bash
python3 'experiments/persistent_pipeline/run_persistent.py' --phase matrix --warps 16
python3 'experiments/persistent_pipeline/run_persistent.py' --phase depth --warps 16
python3 'experiments/persistent_pipeline/run_persistent.py' --phase depth --warps 8
python3 'experiments/persistent_pipeline/run_persistent.py' --phase trace --warps 16
python3 'experiments/persistent_pipeline/run_persistent.py' --phase repeat --warps 16
python3 'experiments/persistent_pipeline/run_persistent.py' --phase rtl --warps 16 --rtl-build-timeout 3600
python3 'experiments/persistent_pipeline/analyze_persistent.py'
```

The source code images are located in this directory: `persistent_pipeline/`. The historical SimX data is in `measurements.csv`. The steps of the single-core RTL batch, exit codes, and original log paths can be found in `results/persistent_pipeline/persistent_w16_rtl_results.json` (relative to the repository root directory). In the checkout with `archive/logs/`, you can run the last analysis command separately to regenerate these tables from the archived data.
