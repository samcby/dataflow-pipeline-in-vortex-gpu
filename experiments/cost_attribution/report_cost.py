#!/usr/bin/env python3
"""Generate the source-backed Chinese attribution report after validation."""
import json
from pathlib import Path
import sys
from analyze_cost import HERE,label,table

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import result_path


def main():
    result=json.loads((HERE/'analysis.json').read_text(encoding='utf-8'))
    normal={w:json.loads(result_path(f'cost_w{w}_normal_results.json').read_text(encoding='utf-8'))['cases'] for w in (8,16)}
    cap={w:json.loads(result_path(f'cost_capacity_w{w}_normal_results.json').read_text(encoding='utf-8'))['cases'] for w in (8,16)}
    def find(w,v,a=0,r=0,g=None):
        return next(c for c in normal[w] if (c['mode'],c['aw'],c['reserve'],c['ctas'])==(v,a,r,g or (4 if w==8 else 2)))
    def tr(w,v,g=None):return next(t for t in result['traces'] if (t['hardware_warps'],t['mode'],t['ctas'])==(w,v,g or (4 if w==8 else 2)))
    matrix=[]
    for c in normal[16][:12]:
        other=find(8,c['mode'],c['aw'],c['reserve'])
        matrix.append([label(c),c['cta_warps'],c['smem']//1024,c['chain']['cycles'],other['chain']['cycles']])
    capacities=[]
    for w in (8,16):
        for g in ((1,4) if w==8 else (2,)):
            cs=[next(c for c in cap[w] if c['ctas']==g and c['mode']==v) for v in (2,10,11)]
            capacities.append([w,cs[0]['k'],g]+[c['chain']['cycles'] for c in cs]+[f"{100*(cs[2]['chain']['cycles']/cs[1]['chain']['cycles']-1):+.2f}%"])
    overlaps=[]
    for w,a in ((16,1),(8,2),(16,2)):
        yes,no=find(w,4,a),find(w,8,a)
        overlaps.append([w,yes['k'],yes['ctas'],a,yes['chain']['cycles'],no['chain']['cycles'],f"{100*(no['chain']['cycles']/yes['chain']['cycles']-1):+.2f}%"])
    counters=[];sync=[];deps=[];res=[]
    for w in (16,8):
        for v in (2,3,4):
            t=tr(w,v);d=t['detail'];c=find(w,v,1 if w==16 and v==4 else 2 if v==4 else 0)
            counters.append([w,label(c),c['chain']['instructions'],d['bar_instructions'],d['lane_memory_operations'].get('SMEM_C/ST',0),d['lane_memory_operations'].get('SMEM_C/LD',0),d['lane_memory_operations']['Y/ST']])
            sync.append([w,label(c),d['gate_blocked_unique_ticks'],f"{100*d['gate_blocked_unique_ticks']/t['cycles']:.2f}%",d['suspended_warp_cycles'].get('C_ready/activation',0),d['suspended_warp_cycles'].get('C_free/compute',0)])
            q=d['residency']['average']
            res.append([w,label(c),f"{q['live_warps']:.3f}",f"{q['full_compute_ctas']:.3f}",f"{q['full_live_ctas']:.3f}"])
            if v!=2:
                q=d['suspended_warp_cycles_by_dependency']
                deps.append([w,label(c)]+[q.get('input_ready/'+s,0) for s in ('DXA','participants','participants_and_DXA')])
    capres=[]
    for t in result['capacity']['traces']:
        d=t['detail'];q=d['residency']['average']
        capres.append([t['hardware_warps'],label(t),f"{q['full_compute_ctas']:.3f}",f"{q['full_live_ctas']:.3f}",d['wgmma_events'],d['relu_events']])
    text=f'''# Intra-core pipeline cost attribution (2026-11-03)

This round of experiments advances the existing results to a more interpretable level: The context capacity threshold at 8-warp is directly supported; the benefit configuration at 16-warp indeed relies on the overlap between computation and output phases. The increased shared memory traffic and dynamic workload during the three stages have been quantified. Different costs will affect the scheduling and memory access timing, and they cannot be simply added together by assigning each a fixed number of cycles.

## 1. Scope of Research and Verification

With fixed M=256 and N=128, there are 16 64×32 output tiles in total. Two existing scenarios will be emphasized: the three-stage A1/U4 with 16 hardware warps, K=64, and g=2; and the three-stage A2/U4 with 8 hardware warps, K=256, and g=4. Additionally, a small amount of comparison for g=1 and other role assignments will be retained. Since the K/g values for the two groups differ, absolute cycles across groups cannot be used to attribute the hardware warp capacity separately.

- Fixed Vortex submission for `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1. 1-core, 32 lanes, issue width 4, 4 TCU blocks, 1 ALU/LSU/FPU each, LMEM 64KiB, LSU pending 16, AMO RS 8; the complete and valid configuration is the same as the previous round. The only difference between the two configurations is NUM_WARPS.
- New independent application `cost_pipeline`; capacity supplementation uses another independent application `cost_capacity`. The original `activation_balance` and the version-controlled upstream SimX/RTL remain unchanged. The capacity comparison is saved as a separate binary; the conventional fusion in both binaries accurately replicates the old baseline counts.
- All {result['runs']} SimX runs passed: 66 primary attribution runs, 3 development smoke tests and 21 capacity controls. Twenty runs recorded full debug traces. Repeats and seed=2026 passed CPU-reference, sign and zero coverage, NaN sentinel and same-input hash checks. At the same seed, normal repeats and debug runs matched on cycles, instructions, global requests and all 18 core MPM counters. Key cycle measurements also matched at the second seed.
- Independent observation copy `/root/cs254a/project20/cost-attribution-observer/simx` only adds logs, recording the BAR gate status, dispatch/exit ticks. The above counts in each trace are consistent with the original SimX run; the observed code has not changed the simulation timing. The original/observed SHA256 values from the source files can be found in `observer_sources.json`.
- Primary attribution binary SHA256: `{result['binary_sha256']}`. Capacity-control binary SHA256: `{result['capacity']['binary_sha256']}`.

## 2. Controls for resource allocation, data movement and overlap

The smaller the cycle, the better. All rows should use the same GEMM, ReLU, and final output methods. The output queue depth is 1, and there is double buffering for input.

{table(['Control Methods','Number of CTA Warps','SMEM KiB','16w/K64/g2 cycles','8w/K256/g4 cycles'],matrix)}

The meaning and limitations of each reference:

1. **Only additional reserved shared memory space**: The two-stage architecture still uses 5 warps, with SMEM increasing from 6 to 14 KiB, but without accessing the newly added regions. The cycles, dynamic instructions, and 18 core counts in both scenarios are exactly the same. Under the current g/warp budget, the additional 8 KiB of capacity reserved is not a cause of performance degradation. This does not mean that other shapes or more CTA's would have no impact on capacity, nor does it mean that there is no impact on area/energy costs.
2. **Only increasing the C round-trip path**: Still using 5 warps. The calculation results are written to the C shared memory. After a barrier of 4 compute warps, they are read back in a WGMMA n-major layout using volatile read operations. Then, the data is ReLU-ed and written to Y. The trace confirms that exactly one write and one read operation occurs for each output. With 8w cycles, there is an increase of 10,483 (+3.73%); with 16w cycles, there is a decrease of 1,216 (-1.46%). What it measures is the net effect of "round-trip + synchronization + timing variations." The former cannot be considered as a universal pure SMEM delay.
3. **Two-stage + idle warp**: First, measure the net change in the end of join5, and then compare it with join6/join7. The 16w from join5 to join6/7 slows down slightly; however, the 8w in join7 is faster than join5. Therefore, the idle context will also change the scheduling, and the cycle cannot be directly predicted by the number of warps. This comparison starts with 5 warps, and it already crosses the 8w double CTA capacity threshold. The next section needs to complete the comparison from 4 to 5.
4. **Limit the overlap of the output stages**: Moves the barrier that waits for the C slot to be released from after completing the current tile calculation to before starting the next tile calculation. The roles, SMEM, output operations, and number of barriers remain unchanged. The trace confirms that the intersection of the previous tile activation and the next tile calculation window is set to zero. The compiler may still change a small number of instructions and parameter reads: 16w A1 changes from 33,352 to 33,320 dynamic instructions, with an additional 2,048 lane operations for stack/parameter loads. Therefore, this is an executable scheduling ablation, not a completely unchanged machine code or an ideal switch with no overhead.

## 3. Warp capacity control: adding an idle warp to conventional fusion

Copy the original conventional fusion algorithm to shared inline functions, starting with 4/5 warps respectively. Ranks 0–3 execute the same conventional fusion, while rank 4 only waits at the end with a barrier. Both join4 and join5 include the same end join position to measure the impact of an additional context. SMEM remains at 6KiB, with no C queue.

{table(['hardware warps','K','g','Traditional Fusion','conventional fusion + join4','conventional fusion + Idle warp + Join5','join5 vs join4'],capacities)}

At 8w and g=4, the increase from 4 to 5 warps results in 108,861 cycles, a rise of approximately 43.73%. The dynamic instructions only increase from 84,424 to 84,500 (approximately +0.09%). The same change at g=1 is only +281 cycles, approximately 0.07%. This strongly supports the causal effect of the multi-CTA context capacity threshold, rather than the small number of startup instructions added due to the additional warps. In the case of 16w and g=2, the increase is +2.87%. Two 5-warp CTA contexts can still fully reside in this scenario. The difference in K in this case is not used to isolate the capacity change from 8 to 16.

Reconstruct using precise dispatch/exit times, with the denominator of the average residence time being the number of times dispatch occurs up to the last exit; "complete computation group" refers to 4 compute warps surviving simultaneously, **Not simultaneous execution, readiness rate, or TCU utilization rate**.

{table(['hardware warps','Control Methods','Average Complete Computing Group CTA','Average Total Warp Survival CTA','WGMMA event','ReLU Event'],capres)}

The actual locations within the main scene are as follows: The capacity allocated to each CTA is also included in their respective Warps. The capacity division is not considered as an actual measure of concurrent processing.

{table(['hardware warps','Method','Average Live Warps','Average Complete Computing Group CTA','Average Total Warp Survival CTA'],res)}

The 8w conventional fusion can maintain approximately 1.96 complete computation groups. The two/three-stage approach with a 5/7-warp configuration results in approximately 1.00 complete computation groups. The dedicated loader/activation will reduce the context left for other CTA's, thus limiting the latency hiding provided by independent CTA's. The actual two-stage approach is faster than the “conventional fusion + idle warp” approach, indicating that the dedicated loader is also effective. It cannot be directly equated with a certain proportion of the actual three-stage degradation, as 43.73% of the idle warp corresponds to only a portion of the actual three-stage degradation.

## 4. Stage overlap and its dependence on configuration

{table(['hardware warps','K','g','activation warps','The original three-stage cycles','Wait in advance for C-slot cycles','Waiting in advance vs. the original three stages'],overlaps)}

After waiting in advance for 16w A1, there were 15,338 more cycles. The original pipeline had approximately 16.02% fewer cycles compared to this reduction. In the trace, there were 592 activation events for A1 located in the same tile's calculation window as CTA. After waiting in advance, this number became 0. After 8w A2 was restricted from overlapping, it also slowed down significantly; the existing benefits of overlapping were still not enough to offset the overall cost of the relative conventional fusion.

In 16W A2 mode, waiting in advance actually results in a slight improvement, by about 0.50% (408 cycles less). Stage overlap does not necessarily translate into net benefits in all cases. Additionally, the concept of “occurring at the same tick” is not equivalent to hardware utilization. The ablation ratio used for A1 cannot be generalized to A2 or other shapes.

## 5. Measured dynamic costs

{table(['hardware warps','Method','Dynamic Instruction Count','BAR instructions include expect/arrive','C Write Lane Operations','C Read Lane Operations','Y Write Lane Operation'],counters)}

Both scenarios result in a total output of 32,768 FP32 values. In the third phase, there are 32,768 C-write operations and 32,768 C-read operations. This means 128 KiB of write operations plus 128 KiB of read operations equals **256KiB additional SMEM payload**. This refers to the 4-byte FP32 data operations at the program level. It does not relate to DRAM traffic, on-chip bus transfers, or energy consumption. The DXA system itself does not process this type of general LSU request statistics at all. The packed shared memory load of input A, WGMMA/activation events, and the total output workload are all checked individually for accuracy.

In the 16w two-phase process, the dynamic instructions for A1 increased from 23,086 to 33,352 (approximately +44.47%); in the 8w two-phase process, A2 increased from 76,476 to 87,740 (approximately +14.73%). The increase in execution work comes from queue handling, indexing, loops, additional memory access, and synchronization. This cannot be entirely attributed to ReLU arithmetic overhead. The total number of computations and ReLU events remains unchanged.

Although adding shared memory transactions results in an additional 16w of work, the overall performance is still slightly better. Meanwhile, the number of warp cycles required for processing input data has decreased from 321,616 to 214,568. Additionally, the number of BAR gate blockages has also decreased. This indicates that the insertion operation also affects the timing of prefetching/synchronization processes. The current results are not sufficient to determine the appropriate fixed periodic tax rate for “transportation itself”.

## 6. Synchronization stalls: LSU drain and barrier waits

The current SimX requires `core_->lsu_drained()` before entering Wctl in BAR; it is a full-core LSU check, so different warps/CTAs may affect each other. The code does not cancel the drain, nor does it change the barrier semantics. Here, two types of time are distinguished:

- **Gate Blocking Ticks**: At least one BAR did not enter the barrier processing during the same tick due to the LSU not being emptied. This is an actual gate activity, and does not indicate that no other work was done by the entire core during that tick. It cannot be directly called a "loss cycle".
- **suspended warp-cycles**: The cumulative waiting time after a warp has reached a barrier, until it is resumed. Multiple warps can wait simultaneously, and the value can be greater than the kernel elapsed cycles. It cannot be added together with gate, scoreboard, and other MPM metrics.

{table(['hardware warps','Method','LSU gate blockage ticks','ticks / kernel cycles','C-ready warp-cycles for activation, etc.','C-free warp-cycles for compute operations'],sync)}

The three-stage process reduced from 18,488 gate block ticks to 3,463 at 16w, and from 19,122 to 8,623 at 8w. However, the number of barriers increased instead. Therefore, the claim that “more barriers lead to more LSU drains, thus slowing down the three-stage process” cannot fully explain the current results. Gate block ticks still have an impact, but they cannot be the sole cause. Nor can the gate tick difference be used directly to explain the net cycle difference.

The waiting time at input-ready is further categorized according to the actual barrier count and DXA event status:

{table(['hardware warps','Method','Only DXA is needed to complete the warp-cycles.',"Only the participants' warp-cycles are missing.",'Both lack warp-cycles.'],deps)}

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
'''
    (HERE/'RESULTS.md').write_text(text,encoding='utf-8')
    print(HERE/'RESULTS.md')


if __name__=='__main__':main()
