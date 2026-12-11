# Intra-core pipeline cost attribution (2026-11-03)

This round of experiments advances the existing results to a more interpretable level: The context capacity threshold at 8-warp is directly supported; the benefit configuration at 16-warp indeed relies on the overlap between computation and output phases. The increased shared memory traffic and dynamic workload during the three stages have been quantified. Different costs will affect the scheduling and memory access timing, and they cannot be simply added together by assigning each a fixed number of cycles.

## 1. Scope of Research and Verification

With fixed M=256 and N=128, there are 16 64×32 output tiles in total. Two existing scenarios will be emphasized: the three-stage A1/U4 with 16 hardware warps, K=64, and g=2; and the three-stage A2/U4 with 8 hardware warps, K=256, and g=4. Additionally, a small amount of comparison for g=1 and other role assignments will be retained. Since the K/g values for the two groups differ, absolute cycles across groups cannot be used to attribute the hardware warp capacity separately.

- Fixed Vortex submission for `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1. 1-core, 32 lanes, issue width 4, 4 TCU blocks, 1 ALU/LSU/FPU each, LMEM 64KiB, LSU pending 16, AMO RS 8; the complete and valid configuration is the same as the previous round. The only difference between the two configurations is NUM_WARPS.
- New independent application `cost_pipeline`; capacity supplementation uses another independent application `cost_capacity`. The original `activation_balance` and the version-controlled upstream SimX/RTL remain unchanged. The capacity comparison is saved as a separate binary; the conventional fusion in both binaries accurately replicates the old baseline counts.
- All 90 SimX runs passed: 66 primary attribution runs, 3 development smoke tests and 21 capacity controls. Twenty runs recorded full debug traces. Repeats and seed=2026 passed CPU-reference, sign and zero coverage, NaN sentinel and same-input hash checks. At the same seed, normal repeats and debug runs matched on cycles, instructions, global requests and all 18 core MPM counters. Key cycle measurements also matched at the second seed.
- Independent observation copy `/root/cs254a/project20/cost-attribution-observer/simx` only adds logs, recording the BAR gate status, dispatch/exit ticks. The above counts in each trace are consistent with the original SimX run; the observed code has not changed the simulation timing. The original/observed SHA256 values from the source files can be found in `observer_sources.json`.
- Primary attribution binary SHA256: `519288e8227040a2e63a94e3db7db51a9218bd2a50fd6a151d914211cf924ee6`. Capacity-control binary SHA256: `e1eebd864c9aa0ac3ed85e9a3f334a5215ab3cccf555e3651455f7366966b869`.

## 2. Controls for resource allocation, data movement and overlap

The smaller the cycle, the better. All rows should use the same GEMM, ReLU, and final output methods. The output queue depth is 1, and there is double buffering for input.

| Control Methods | Number of CTA Warps | SMEM KiB | 16w/K64/g2 cycles | 8w/K256/g4 cycles |
| --- | --- | --- | --- | --- |
| Conventional fusion | 4 | 6 | 85592 | 242342 |
| Two-stage | 5 | 6 | 83192 | 280850 |
| Two-stage, reserved 14 KiB | 5 | 14 | 83192 | 280850 |
| Two-stage + C round trip through shared memory | 5 | 14 | 81976 | 291333 |
| Two-stage + final join5, reserved 6KiB | 5 | 6 | 83806 | 277341 |
| Two-stage + final join5, reserved 14KiB | 5 | 14 | 83806 | 277341 |
| Two-stage + 1 idle warp + join6 | 6 | 14 | 84129 | 277652 |
| Two-stage + 2 idle warps + join7 | 7 | 14 | 84915 | 268179 |
| Three-stage A1/U4 | 6 | 14 | 80423 | 292294 |
| Three-stage A1, early wait for C slot | 6 | 14 | 95761 | 370139 |
| Three-stage A2/U4 | 7 | 14 | 81546 | 285096 |
| Three-stage A2, early wait for C slot | 7 | 14 | 81138 | 313471 |

The meaning and limitations of each reference:

1. **Only additional reserved shared memory space**: The two-stage architecture still uses 5 warps, with SMEM increasing from 6 to 14 KiB, but without accessing the newly added regions. The cycles, dynamic instructions, and 18 core counts in both scenarios are exactly the same. Under the current g/warp budget, the additional 8 KiB of capacity reserved is not a cause of performance degradation. This does not mean that other shapes or more CTA's would have no impact on capacity, nor does it mean that there is no impact on area/energy costs.
2. **Only increasing the C round-trip path**: Still using 5 warps. The calculation results are written to the C shared memory. After a barrier of 4 compute warps, they are read back in a WGMMA n-major layout using volatile read operations. Then, the data is ReLU-ed and written to Y. The trace confirms that exactly one write and one read operation occurs for each output. With 8w cycles, there is an increase of 10,483 (+3.73%); with 16w cycles, there is a decrease of 1,216 (-1.46%). What it measures is the net effect of "round-trip + synchronization + timing variations." The former cannot be considered as a universal pure SMEM delay.
3. **Two-stage + idle warp**: First, measure the net change in the end of join5, and then compare it with join6/join7. The 16w from join5 to join6/7 slows down slightly; however, the 8w in join7 is faster than join5. Therefore, the idle context will also change the scheduling, and the cycle cannot be directly predicted by the number of warps. This comparison starts with 5 warps, and it already crosses the 8w double CTA capacity threshold. The next section needs to complete the comparison from 4 to 5.
4. **Limit the overlap of the output stages**: Moves the barrier that waits for the C slot to be released from after completing the current tile calculation to before starting the next tile calculation. The roles, SMEM, output operations, and number of barriers remain unchanged. The trace confirms that the intersection of the previous tile activation and the next tile calculation window is set to zero. The compiler may still change a small number of instructions and parameter reads: 16w A1 changes from 33,352 to 33,320 dynamic instructions, with an additional 2,048 lane operations for stack/parameter loads. Therefore, this is an executable scheduling ablation, not a completely unchanged machine code or an ideal switch with no overhead.

## 3. Warp capacity control: adding an idle warp to conventional fusion

Copy the original conventional fusion algorithm to shared inline functions, starting with 4/5 warps respectively. Ranks 0–3 execute the same conventional fusion, while rank 4 only waits at the end with a barrier. Both join4 and join5 include the same end join position to measure the impact of an additional context. SMEM remains at 6KiB, with no C queue.

| hardware warps | K | g | Traditional Fusion | conventional fusion + join4 | conventional fusion + Idle warp + Join5 | join5 vs join4 |
| --- | --- | --- | --- | --- | --- | --- |
| 8 | 256 | 1 | 381134 | 380910 | 381191 | +0.07% |
| 8 | 256 | 4 | 242342 | 248911 | 357772 | +43.73% |
| 16 | 64 | 2 | 85592 | 85869 | 88337 | +2.87% |

At 8w and g=4, the increase from 4 to 5 warps results in 108,861 cycles, a rise of approximately 43.73%. The dynamic instructions only increase from 84,424 to 84,500 (approximately +0.09%). The same change at g=1 is only +281 cycles, approximately 0.07%. This strongly supports the causal effect of the multi-CTA context capacity threshold, rather than the small number of startup instructions added due to the additional warps. In the case of 16w and g=2, the increase is +2.87%. Two 5-warp CTA contexts can still fully reside in this scenario. The difference in K in this case is not used to isolate the capacity change from 8 to 16.

Reconstruct using precise dispatch/exit times, with the denominator of the average residence time being the number of times dispatch occurs up to the last exit; "complete computation group" refers to 4 compute warps surviving simultaneously, **Not simultaneous execution, readiness rate, or TCU utilization rate**.

| hardware warps | Control Methods | Average Complete Computing Group CTA | Average Total Warp Survival CTA | WGMMA event | ReLU Event |
| --- | --- | --- | --- | --- | --- |
| 8 | Conventional fusion + final join4 | 1.994 | 1.994 | 32768 | 1024 |
| 8 | Conventional fusion + 1 idle warp + join5 | 1.000 | 1.000 | 32768 | 1024 |
| 16 | Conventional fusion + final join4 | 1.978 | 1.978 | 8192 | 1024 |
| 16 | Conventional fusion + 1 idle warp + join5 | 1.974 | 1.974 | 8192 | 1024 |

The actual locations within the main scene are as follows: The capacity allocated to each CTA is also included in their respective Warps. The capacity division is not considered as an actual measure of concurrent processing.

| hardware warps | Method | Average Live Warps | Average Complete Computing Group CTA | Average Total Warp Survival CTA |
| --- | --- | --- | --- | --- |
| 16 | Conventional fusion | 7.897 | 1.962 | 1.962 |
| 16 | Two-stage | 9.789 | 1.953 | 1.933 |
| 16 | Three-stage A1/U4 | 11.671 | 1.975 | 1.800 |
| 8 | Conventional fusion | 7.924 | 1.964 | 1.964 |
| 8 | Two-stage | 7.245 | 1.003 | 0.989 |
| 8 | Three-stage A2/U4 | 7.731 | 1.001 | 0.946 |

The 8w conventional fusion can maintain approximately 1.96 complete computation groups. The two/three-stage approach with a 5/7-warp configuration results in approximately 1.00 complete computation groups. The dedicated loader/activation will reduce the context left for other CTA's, thus limiting the latency hiding provided by independent CTA's. The actual two-stage approach is faster than the “conventional fusion + idle warp” approach, indicating that the dedicated loader is also effective. It cannot be directly equated with a certain proportion of the actual three-stage degradation, as 43.73% of the idle warp corresponds to only a portion of the actual three-stage degradation.

## 4. Stage overlap and its dependence on configuration

| hardware warps | K | g | activation warps | The original three-stage cycles | Wait in advance for C-slot cycles | Waiting in advance vs. the original three stages |
| --- | --- | --- | --- | --- | --- | --- |
| 16 | 64 | 2 | 1 | 80423 | 95761 | +19.07% |
| 8 | 256 | 4 | 2 | 285096 | 313471 | +9.95% |
| 16 | 64 | 2 | 2 | 81546 | 81138 | -0.50% |

After waiting in advance for 16w A1, there were 15,338 more cycles. The original pipeline had approximately 16.02% fewer cycles compared to this reduction. In the trace, there were 592 activation events for A1 located in the same tile's calculation window as CTA. After waiting in advance, this number became 0. After 8w A2 was restricted from overlapping, it also slowed down significantly; the existing benefits of overlapping were still not enough to offset the overall cost of the relative conventional fusion.

In 16W A2 mode, waiting in advance actually results in a slight improvement, by about 0.50% (408 cycles less). Stage overlap does not necessarily translate into net benefits in all cases. Additionally, the concept of “occurring at the same tick” is not equivalent to hardware utilization. The ablation ratio used for A1 cannot be generalized to A2 or other shapes.

## 5. Measured dynamic costs

| hardware warps | Method | Dynamic Instruction Count | BAR instructions include expect/arrive | C Write Lane Operations | C Read Lane Operations | Y Write Lane Operation |
| --- | --- | --- | --- | --- | --- | --- |
| 16 | Conventional fusion | 25204 | 560 | 0 | 0 | 32768 |
| 16 | Two-stage | 23086 | 704 | 0 | 0 | 32768 |
| 16 | Three-stage A1/U4 | 33352 | 864 | 32768 | 32768 | 32768 |
| 8 | Conventional fusion | 84296 | 2272 | 0 | 0 | 32768 |
| 8 | Two-stage | 76476 | 2816 | 0 | 0 | 32768 |
| 8 | Three-stage A2/U4 | 87740 | 3008 | 32768 | 32768 | 32768 |

Both scenarios result in a total output of 32,768 FP32 values. In the third phase, there are 32,768 C-write operations and 32,768 C-read operations. This means 128 KiB of write operations plus 128 KiB of read operations equals **256KiB additional SMEM payload**. This refers to the 4-byte FP32 data operations at the program level. It does not relate to DRAM traffic, on-chip bus transfers, or energy consumption. The DXA system itself does not process this type of general LSU request statistics at all. The packed shared memory load of input A, WGMMA/activation events, and the total output workload are all checked individually for accuracy.

In the 16w two-phase process, the dynamic instructions for A1 increased from 23,086 to 33,352 (approximately +44.47%); in the 8w two-phase process, A2 increased from 76,476 to 87,740 (approximately +14.73%). The increase in execution work comes from queue handling, indexing, loops, additional memory access, and synchronization. This cannot be entirely attributed to ReLU arithmetic overhead. The total number of computations and ReLU events remains unchanged.

Although adding shared memory transactions results in an additional 16w of work, the overall performance is still slightly better. Meanwhile, the number of warp cycles required for processing input data has decreased from 321,616 to 214,568. Additionally, the number of BAR gate blockages has also decreased. This indicates that the insertion operation also affects the timing of prefetching/synchronization processes. The current results are not sufficient to determine the appropriate fixed periodic tax rate for “transportation itself”.

## 6. Synchronization stalls: LSU drain and barrier waits

The current SimX requires `core_->lsu_drained()` before entering Wctl in BAR; it is a full-core LSU check, so different warps/CTAs may affect each other. The code does not cancel the drain, nor does it change the barrier semantics. Here, two types of time are distinguished:

- **Gate Blocking Ticks**: At least one BAR did not enter the barrier processing during the same tick due to the LSU not being emptied. This is an actual gate activity, and does not indicate that no other work was done by the entire core during that tick. It cannot be directly called a "loss cycle".
- **suspended warp-cycles**: The cumulative waiting time after a warp has reached a barrier, until it is resumed. Multiple warps can wait simultaneously, and the value can be greater than the kernel elapsed cycles. It cannot be added together with gate, scoreboard, and other MPM metrics.

| hardware warps | Method | LSU gate blockage ticks | ticks / kernel cycles | C-ready warp-cycles for activation, etc. | C-free warp-cycles for compute operations |
| --- | --- | --- | --- | --- | --- |
| 16 | Conventional fusion | 15475 | 18.08% | 0 | 0 |
| 16 | Two-stage | 18488 | 22.22% | 0 | 0 |
| 16 | Three-stage A1/U4 | 3463 | 4.31% | 35977 | 53512 |
| 8 | Conventional fusion | 21462 | 8.86% | 0 | 0 |
| 8 | Two-stage | 19122 | 6.81% | 0 | 0 |
| 8 | Three-stage A2/U4 | 8623 | 3.02% | 436115 | 58511 |

The three-stage process reduced from 18,488 gate block ticks to 3,463 at 16w, and from 19,122 to 8,623 at 8w. However, the number of barriers increased instead. Therefore, the claim that “more barriers lead to more LSU drains, thus slowing down the three-stage process” cannot fully explain the current results. Gate block ticks still have an impact, but they cannot be the sole cause. Nor can the gate tick difference be used directly to explain the net cycle difference.

The waiting time at input-ready is further categorized according to the actual barrier count and DXA event status:

| hardware warps | Method | Only DXA is needed to complete the warp-cycles. | Only the participants' warp-cycles are missing. | Both lack warp-cycles. |
| --- | --- | --- | --- | --- |
| 16 | Two-stage | 321616 | 5424 | 25430 |
| 16 | Three-stage A1/U4 | 398584 | 134 | 18665 |
| 8 | Two-stage | 47000 | 708752 | 326049 |
| 8 | Three-stage A2/U4 | 111912 | 290634 | 267205 |

The 16w two/three-stage input-ready phase is mainly waiting for the DXA to be completed. The three-stage A1 phase only has 134 warps-cycles, which means there are “only missing participants.” The 8w two-stage phase has 708,752 warps-cycles, and the three-stage phase has 290,634 warps-cycles. These participants in the three-stage phase are waiting, and they may be missing compute resources, loaders, or both. `analysis.json` records the specific missing roles, and it cannot be simply referred to as a shortage of loader resources. The last participants in the three-stage C-ready phase are all compute in both groups of 16 outputs. The cumulative C-ready time for the 8w activation phase reaches 436,115 warps-cycles. It is also not possible to simply attribute the main bottleneck to the arithmetic speed of activation.

## 7. Interpretation and limits

**16w/K64/g2 A1 Why Achieves Minor Profit Increase:**: Both computing groups remain fully resident, with real cross-tile overlaps between computations and activations. The delayed ablation results in a clear loss of 15,338 cycles. At the same time, this change alters the synchronization/LSU competition dynamics, significantly reducing gate blocking. The additional 256KiB of SMEM and more dynamic instructions offset some of the benefits. Ultimately, this results in 2,769 fewer cycles than the two-stage approach (3.33%). These changes interact with each other, and cannot be simply added together for arithmetic calculations involving 15,338, gate differences, and SMEM comparisons.

**Why does the 8w/K256/g4 architecture perform worse than a conventional fusion architecture in three stages?**: conventional fusion can hide latency by using approximately two complete computation groups. Specialized roles reduce the need for a complete group to reside, resulting in more participant waits and additional connections. The direct proof of capacity degradation due to idle warp dissipation in conventional fusion confirms this. Although the three-stage approach benefits from overlap, it still requires 285,096 cycles, which is 17.64% more than conventional fusion's 242,342 cycles. Even if the three-stage approach is optimized for the best g=1 scan, it still requires 267,631 cycles, which is still 10.44% more. The main explanation has shifted from a general “pipelines are costly” approach to a combination of capacity thresholds, role synchronization, and additional dynamic work.

**Limits of the evidence**: The slowdown is not solely due to multiple reservations of SMEM; nor does the number of BAR drains necessarily indicate slower performance. It is not possible to simply count activation warps or focus only on the results of individual CTA. There is no accurate cycle-based allocation for this batch, nor is there any proof of a unified bottleneck for all shapes.

If only one design exploration is carried out later, it is preferable to reuse the role context when the 8w capacity is tight, or reduce the dedicated warp requirements. Keep the conventional fusion base line and the same prefetch strategy. If the 16w benefit scenario is chosen, a targeted DXA/LSU/TCU activity timeline should be added to determine the supply rhythm. It is not advisable to cancel the memory visibility semantics, directly design large-scale cross-core queues, or continue with the unbounded scanning policy. All data in this round is limited to single-core timing SimX; there are no new RTL, PPA, FPGA, automatic compiler/RFQ implementation conclusions.

## 8. Reproduction and artifacts

```bash
EXP='experiments/cost_attribution'
python3 "$EXP/run_cost.py" --phase smoke --warps 8
for w in 8 16; do
  for phase in normal validate trace; do
    python3 "$EXP/run_cost.py" --phase "$phase" --warps "$w"
    python3 "$EXP/run_cost.py" --phase "$phase" --warps "$w" --capacity
  done
done
python3 "$EXP/analyze_cost.py"
python3 "$EXP/report_cost.py"
```

`measurements.csv` contains 87 official case studies, while `analysis.json` includes summaries and sources from 20 traces. Each trace has corresponding `*_residency.csv`, `*_activity.csv`, and `*_waits.csv` entries; the original compressed traces, source code, kernel dumps, and binaries are stored in the logs directory pointed to by JSON. The counting parameters come from the fixed submissions of `sfu_unit.cpp`, `wctl_unit.cpp`, `barrier_unit.cpp`, `scheduler.cpp`, `cta_dispatcher.cpp`, and `core.cpp`, and log patches are generated by `prepare_cost.py`.

During the development process, the first C-round smoke experiment failed due to misuse of the WMMA m-major accumulator read. This issue has been resolved by changing to the WGMMA n-major inverse mapping. The failure logs have been retained but not included in the official measurements. Another issue occurred during the Makefile path check when reusing the build directory; this issue occurred before SimX execution and has been resolved by implementing an idempotent check. No relaxation of the CPU checker or consistency conditions for counting has been applied.
