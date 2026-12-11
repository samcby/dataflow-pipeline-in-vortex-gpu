# Eight versus sixteen warp slots with fixed compute and memory resources

## Conclusion

This round of experiments used the same kernel software to verify the impact of additional warp state capacity. **All 32 performance/correctness cases and 4 debug cases have been passed**. In scenarios with multiple CTAs, PC fusion in a 16-warp configuration reduced the cycle time by approximately 17%–20% compared to its 8-warp configuration. The difference compared to conventional fusion decreased from approximately 19%–23% to −2.6% to +1.0%. The situation remained largely unchanged in single CTA scenarios.

Scheduling trace verification: In conventional fusion, the peak value of "all warps of a single CTA surviving simultaneously" increased from 2 to 4, and the PC increased from 1 to 3. The results support the previous conclusions regarding the relationship between multi-CTA degradation and warp residency resources, as well as scheduling interleaving. However, they do not prove that all differences can be explained by a single occupancy number.

## 1. Experimental Control

- Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1.
- Independent construction: `build32-warp-capacity-8`, `build32-warp-capacity-16`, the original construction and the original baseline are retained.
- Fixed 1 core, 32 lanes/warp, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, and all cache configurations; L2/L3 disabled.
- When NUM_WARPS is changed to 16, the default LSU pending size will change from 16 to 32, and the AMO RS size will change from 8 to 16. Therefore, this round will explicitly fix the values for both configurations: `VX_CFG_LSU_PENDING_SIZE=16`, `VX_CFG_AMO_RS_SIZE=8`, and `VX_CFG_LMEM_LOG_SIZE=16`.
- The only configuration differences in the fully analyzed version are related to `VX_CFG_NUM_WARPS: 8→16`. The 8-warp control has not changed any of the previously analyzed configuration items, and it has reproduced the same cycle, number of requests, and output hash as the previous identical case.
- Using the previously verified `gemm_relu` source code, the conventional fusion is set to 4 warps/CTA, with a PC of 4 compute + 1 loader. Both methods fuse ReLU, using double buffering; no additional independent activation warps are added.
- Both configurations produced the **same device kernel binary**, SHA256 `9eed0a1f46b1d217071a6872e6f3fb7f3f5c2dcdf91b661291f09569a70c9f62`. Each configuration used its own matching SimX driver.

Increasing the hardware warp naturally increases the capacity of registers/context and scheduling states. In this experiment, the focus is on computing units, shared memory, and explicit memory access queues, rather than comparing equal areas or equal total register capacity. No PPA measurements were taken.

## 2. Workload and Correctness

The main seed=1 covers the 64×32×64/256 for a single CTA, the 128×128×64/256 for 8 CTAs, and the 256×128×64/256 for 16 CTAs. Additionally, the 64×32×256 and 128×128×64 scenarios have an extra seed=2026.

The input, CPU reference, zero rows/columns, NaN sentinels, and precise numerical checks remain the same as in the previous round. Under all shape/seed combinations, the final output hashes of the two execution methods and two hardware configurations are consistent. The cycles, instructions, and memory requests for the 4 debug cases are also the same as those for the corresponding normal runs.

## 3. Cycle Results

The following table shows the simulation device cycles for seed=1. The lower the value, the better. "PC change" refers to PC/conventional fusion −1.

| M×N×K | 8w conventional fusion | 8w PC | 8W PC Changes | 16w conventional fusion | 16w PC | 16W PC Changes |
| --- | --- | --- | --- | --- | --- | --- |
| 64×32×64 | 6442 | 6628 | +2.89% | 6435 | 6621 | +2.89% |
| 64×32×256 | 20825 | 18999 | -8.77% | 20818 | 18995 | -8.76% |
| 128×128×64 | 43658 | 52052 | +19.23% | 44181 | 43031 | -2.60% |
| 128×128×256 | 121769 | 150189 | +23.34% | 118245 | 119417 | +0.99% |
| 256×128×64 | 84688 | 103850 | +22.63% | 85147 | 84592 | -0.65% |
| 256×128×256 | 242393 | 299175 | +23.43% | 238939 | 240871 | +0.81% |

Compare the 16-warp results of each method itself with its 8-warp results:

| M×N×K | conventional fusion Cycle Variation | PC Cycle Variation |
| --- | --- | --- |
| 64×32×64 | -0.11% | -0.11% |
| 64×32×256 | -0.03% | -0.02% |
| 128×128×64 | +1.20% | -17.33% |
| 128×128×256 | -2.89% | -20.49% |
| 256×128×64 | +0.54% | -18.54% |
| 256×128×256 | -1.42% | -19.49% |

The single CTA does not have additional CTA concurrency opportunities; both methods differ by only a few cycles. In multiple CTA scenarios, the PC benefits are significantly greater. The changes in conventional fusion are smaller, and they are not always faster. This makes the explanation of “additional resident warps helping PC to hide latency” more consistent with the current comparison results than the explanation of “increased computational throughput”.

## 4. Trace of full and partial CTA residency

Reconstruct the warp→CTA attribution from the exit events of the existing schedulers, `dispatch CTA warp` and `tmask=0`. Each trace contains 8 CTA instances; in conventional fusion, there are 32 warp assignments/exits per instance, and 40 PC instances. All are paired and there are no remnants at the end.

| hardware warps | Method | Peak Live Warp | Peak has started and has not ended yet CTA | Peak rank: All ranks that have been occupied and not yet ended in CTA | Peak values survive simultaneously across all warps in CTA |
| --- | --- | --- | --- | --- | --- |
| 8 | Conventional fusion | 8 | 3 | 3 | 2 |
| 8 | PC fusion | 8 | 3 | 2 | 1 |
| 16 | Conventional fusion | 16 | 6 | 5 | 4 |
| 16 | PC fusion | 16 | 4 | 4 | 3 |

The dispatcher allocates resources per warp, without reserving all warps required for a CTA atomically. Once some warps in a CTA exit, other CTA's may enter earlier. Therefore, the statement “8 hardware warps can only accommodate one 5-warp CTA” is only a intuitive estimate of the capacity of a complete CTA, and should not be interpreted as meaning that the scheduler never allows a second CTA to appear.

The aforementioned different peak values do not necessarily occur at the same time, nor are they a time-average occupancy. The dispatch logs do not have an exact cycle field, so the `preceding_trace_cycle` in the CSV file is only used to locate adjacent traces. The peak statistics are based on the sequence of events, not calculated based on the average dwell time.

## 5. Memory Requests and Dynamic Execution

The following table shows the total number of global memory read+write requests, including data, instruction, and stack accesses. It is not directly converted into tensor bytes or energy consumption.

| M×N×K | 8w conventional fusion | 8w PC | 16w conventional fusion | 16w PC |
| --- | --- | --- | --- | --- |
| 64×32×64 | 604 | 611 | 604 | 611 |
| 64×32×256 | 1564 | 1571 | 1564 | 1571 |
| 128×128×64 | 5243 | 4701 | 5289 | 5139 |
| 128×128×256 | 12802 | 12381 | 12564 | 12591 |
| 256×128×64 | 10444 | 9375 | 10872 | 10404 |
| 256×128×256 | 25406 | 24735 | 25415 | 25336 |

The same kernel binary may execute a different number of dynamic instructions, and generate different requests due to the initial setup of more physical warp slots, scheduling interleaving, and stack address access. Therefore, this intervention is an overall change in the capacity of the warp state and its scheduling effects. The costs of each individual item have not been broken down separately.

The measurement uses the corrected caliber: the core cycle/instruction is accumulated across launches, and the memory count is reset for each launch. All comparisons in this batch involve a single fused kernel, without any host scheduling intervals; the issue of resetting the cache from previously separated kernels was not included in this round of comparisons.

## 6. Impact on the project direction

There is now evidence that the effectiveness of manual warp specialization is related to the availability of resident warp resources. It is important to continue maintaining a 8-warp baseline and a 16-warp sensitivity comparison. We should not focus solely on reports that suggest more advantageous configurations, nor should we present increasing warp descriptions as optimizations that do not incur any hardware costs.

The subsequent full three-stage queue design should take into account the warp overhead of loader, compute, and activation, as well as the output tile scheduling. Conventional fusion remains the primary approach. Currently, independent activation warp, cross-core/L2 queues, KMU placement, or a complete WASP compiler/RFQ have not been implemented. RTL parity, XRT, and PPA have also not been performed.

## 7. Reproduction and Documentation

```bash
python3 'experiments/warp_capacity/config_probe.py'
python3 'experiments/warp_capacity/run_sweep.py' --phase matrix --warps 8
python3 'experiments/warp_capacity/run_sweep.py' --phase matrix --warps 16
python3 'experiments/warp_capacity/run_sweep.py' --phase trace --warps 8
python3 'experiments/warp_capacity/run_sweep.py' --phase trace --warps 16
python3 'experiments/warp_capacity/analyze_sweep.py'
```

- `configurations.json`: The fully configured state after natural configuration changes and subsequent control actions.
- `analysis.json`, `measurements.csv`: Aggregates and processes data on a case-by-case basis.
- `residency_w*_v*.csv`: Event-by-event warp/CTA ownership changes.
- The original trace has been preserved in gzip format; the paths to the logs, configuration files, source code, and device binary snapshots are provided in `analysis.json`.

This batch only includes new experimental scripts and standalone builds; the RTL/SimX/original kernel source codes that are under version control have not been modified.
