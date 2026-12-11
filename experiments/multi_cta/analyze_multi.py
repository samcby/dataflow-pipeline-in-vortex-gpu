#!/usr/bin/env python3
"""Validate CTA-count sweeps and reconstruct logical CTA work and residency."""

import csv
import gzip
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import log_path, result_path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'warp_capacity'))
from trace_residency import parse as residency

FIELDS = ('m', 'n', 'k', 'ctas', 'mode', 'activation_warps', 'unroll', 'c_depth', 'seed')
VARIANTS = [(2, 0), (3, 0), (4, 1), (4, 2)]


def local(path):
    return log_path(path)


def label(mode, aw):
    return {2: 'Conventional fusion', 3: 'Two-stage'}.get(mode, f'Three-stage A{aw}/U4')


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---']*len(headers)) + ' |']
        + ['| ' + ' | '.join(map(str, r)) + ' |' for r in rows])


def work(case):
    dispatch = re.compile(r'dispatch CTA warp: cid=0, wid=(\w+), cta_id=(\w+), rank=(\w+)/(\w+).*blockIdx=\((\w+),(\w+)\)')
    exit_ = re.compile(r'core0.*warp-state: wid=(\w+), tmask=([01]+)\s*$')
    tcu = re.compile(r'TRACE\s+(\d+): .*tcu execute: op=WGMMA,.*wid=(\d+),.*rd=f')
    fpu = re.compile(r'TRACE\s+(\d+): .*fpu execute: op=FMIN_MAX,.*wid=(\d+),')
    active, compute, activation = {}, {}, {}
    transfers = 0
    with gzip.open(local(case['trace']), 'rt', errors='replace') as src:
        for line in src:
            m = dispatch.search(line)
            if m:
                wid, slot, rank, size, x, y = map(int, m.groups())
                assert y == 0 and wid not in active
                active[wid] = (x, rank)
            m = tcu.search(line)
            if m:
                identity = active[int(m[2])]
                compute.setdefault(identity, []).append(int(m[1]))
            m = fpu.search(line)
            if m:
                identity = active[int(m[2])]
                activation.setdefault(identity, []).append(int(m[1]))
            if re.search(r'dxa-core\[\d+\] start:', line):
                transfers += 1
            m = exit_.search(line)
            if m and int(m[2], 2) == 0:
                active.pop(int(m[1]))
    assert not active
    per_compute = (case['k']//16)*32
    act_ranks = list(range(5, 5+case['activation_warps'])) if case['mode'] == 4 else list(range(4))
    per_activation = 64//len(act_ranks)
    assert set(compute) == {(cta, r) for cta in range(case['ctas']) for r in range(4)}
    assert set(activation) == {(cta, r) for cta in range(case['ctas']) for r in act_ranks}
    overlap = 0
    same_tick = 0
    rows = []
    for cta, count in enumerate(case['tiles_per_cta']):
        assert all(len(compute[(cta,r)]) == count*per_compute for r in range(4))
        assert all(len(activation[(cta,r)]) == count*per_activation for r in act_ranks)
        groups = []
        for ordinal in range(count):
            c = [t for r in range(4) for t in compute[(cta,r)][ordinal*per_compute:(ordinal+1)*per_compute]]
            a = [t for r in act_ranks for t in activation[(cta,r)][ordinal*per_activation:(ordinal+1)*per_activation]]
            if case['mode'] == 4:
                assert min(a) > max(c), 'Activation before complete K reduction'
            else:
                for rank in range(4):
                    assert min(activation[(cta,rank)][ordinal*per_activation:(ordinal+1)*per_activation]) > max(compute[(cta,rank)][ordinal*per_compute:(ordinal+1)*per_compute])
            groups.append((c, a))
            rows.append(dict(cta=cta, ordinal=ordinal, output_tile=cta+ordinal*case['ctas'],
                compute_start=min(c), compute_end=max(c), activation_start=min(a), activation_end=max(a)))
        for ordinal, (c, a) in enumerate(groups[:-1]):
            later = groups[ordinal+1][0]
            overlap += sum(min(later) <= t <= max(later) for t in a)
            same_tick += len(set(a) & set(later))
    assert transfers == case['output_tiles']*(case['k']//16)*2
    return dict(dxa_transfers=transfers, wgmma_events=sum(map(len, compute.values())),
        relu_events=sum(map(len, activation.values())), activation_events_in_next_compute_window=overlap,
        same_tick_with_next_compute=same_tick, rows=rows)


def main():
    specs = [(8, 'smoke')] + [(w,p) for w in (8,16) for p in ('matrix','validation','repeat','trace','best')] + [(16,'besttrace')]
    runs = {(w,p): json.loads(result_path(f'multicta_w{w}_{p}_results.json').read_text()) for w,p in specs}
    previous = json.loads(result_path('activation_w16_matrix_results.json').read_text())
    groups, hashes, matrix_cases = {}, {}, {}
    for (w,p), run in runs.items():
        assert run['status'] == 'complete', (w,p,run['status'])
        assert run['source_hashes'] == previous['source_hashes'] and run['binary_sha256'] == previous['binary_sha256']
        assert run['effective_config'] == dict(previous['effective_config'], VX_CFG_NUM_WARPS=str(w))
        for c in run['cases']:
            assert c['passed'] and min(c['coverage'].values()) > 0 and c['hardware_warps'] == w
            assert c['cta_warps'] == (5+c['activation_warps'] if c['mode']==4 else c['mode']+2)
            assert c['smem'] == (14336 if c['mode']==4 else 6144)
            counts = [1+(c['output_tiles']-1-i)//c['ctas'] for i in range(c['ctas'])]
            assert c['output_tiles'] == (c['m']//64)*(c['n']//32) and c['tiles_per_cta'] == counts
            assert sum(counts)==c['output_tiles'] and min(counts)>0
            key = (w,)+tuple(c[n] for n in FIELDS)
            groups.setdefault(key, []).append(c)
            hashes.setdefault(tuple(c[n] for n in ('m','n','k','seed')), set()).add(c['output_hash'])
            if p=='matrix':
                matrix_cases[(w,c['k'],c['ctas'],c['mode'],c['activation_warps'])] = c
    assert all(len(h)==1 for h in hashes.values()), 'Output mismatch'
    assert all(len({tuple(sorted(c['chain'].items())) for c in cs})==1 for cs in groups.values()), 'Counter instability'
    matrix_rows, best_rows, best_validation, repeat_rows = [], [], [], []
    for w in (8,16):
        for k in (64,256):
            for g in (1,2,4,8):
                cs = [matrix_cases[(w,k,g,v,a)] for v,a in VARIANTS]
                matrix_rows.append([w,k,g,16//g]+[c['chain']['cycles'] for c in cs])
            bests = [min((matrix_cases[(w,k,g,v,a)] for g in (1,2,4,8)), key=lambda c:c['chain']['cycles']) for v,a in VARIANTS]
            tri = min(bests[2:], key=lambda c:c['chain']['cycles'])
            best_rows.append([w,k]+[f"{c['chain']['cycles']} (g={c['ctas']})" for c in bests]
                +[f"{100*(tri['chain']['cycles']/bests[0]['chain']['cycles']-1):+.2f}%",f"{100*(tri['chain']['cycles']/bests[1]['chain']['cycles']-1):+.2f}%"])
            for c in bests:
                seed2=next(x for x in runs[(w,'best')]['cases'] if (x['k'],x['mode'],x['activation_warps'])==(k,c['mode'],c['activation_warps']))
                assert seed2['ctas']==c['ctas']
                best_validation.append([w,k,label(c['mode'],c['activation_warps']),c['ctas'],c['chain']['cycles'],seed2['chain']['cycles']])
        for g in (4,8):
            for v,a in VARIANTS:
                c=matrix_cases[(w,64,g,v,a)]
                cs=groups[(w,)+tuple(c[n] for n in FIELDS)]
                vals=[x['chain']['cycles'] for x in cs]
                repeat_rows.append([w,g,label(v,a),len(vals),min(vals),max(vals)])
    traces=[]
    for (w,p), run in runs.items():
        if p not in ('trace','besttrace'):
            continue
        for c in run['cases']:
            res, rows = residency(local(c['trace']), w, c['cta_warps'], c['ctas'])
            events=work(c)
            stem=f"w{w}_g{c['ctas']}_v{c['mode']}_a{c['activation_warps']}"
            for suffix, data in (('residency',rows),('activity',events['rows'])):
                with (HERE/f'{stem}_{suffix}.csv').open('w',newline='') as out:
                    writer=csv.DictWriter(out,fieldnames=data[0].keys())
                    writer.writeheader(); writer.writerows(data)
            events.pop('rows')
            traces.append(dict(warps=w,ctas=c['ctas'],mode=c['mode'],activation_warps=c['activation_warps'],
                residency=res,work=events,trace=c['trace']))
    peaks=[[t['warps'],t['ctas'],label(t['mode'],t['activation_warps'])]+[t['residency']['peak'][n] for n in ('live_warps','started_live_ctas','all_warps_live_ctas')] for t in traces]
    work_rows=[[t['warps'],t['ctas'],label(t['mode'],t['activation_warps'])]+[t['work'][n] for n in ('dxa_transfers','wgmma_events','relu_events','activation_events_in_next_compute_window','same_tick_with_next_compute')] for t in traces]
    summary=dict(successful_simx_executions=sum(len(r['cases']) for r in runs.values()),
        phases={f'w{w}_{p}':len(r['cases']) for (w,p),r in runs.items()},matrix=matrix_rows,best=best_rows,
        best_seed_validation=best_validation,repeats=repeat_rows,traces=traces,
        source_hashes=previous['source_hashes'],binary_sha256=previous['binary_sha256'],
        provenance={f'w{w}_{p}':r['logs'] for (w,p),r in runs.items()})
    (HERE/'analysis.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    with (HERE/'measurements.csv').open('w',newline='') as out:
        writer=csv.writer(out)
        writer.writerow(['hardware_warps','phase']+list(FIELDS)+['cycles','instructions','reads','writes','smem_bytes','output_hash'])
        for (w,p),run in runs.items():
            for c in run['cases']:
                writer.writerow([w,p]+[c[n] for n in FIELDS]+[c['chain'][n] for n in ('cycles','instructions','reads','writes')]+[c['smem'],c['output_hash']])
    write_report(summary,matrix_rows,best_rows,best_validation,repeat_rows,peaks,work_rows)
    print(json.dumps(dict(runs=summary['successful_simx_executions'],best=best_rows,peaks=peaks),ensure_ascii=False))


def write_report(summary,matrix_rows,best_rows,best_validation,repeat_rows,peaks,work_rows):
    report=f'''# Distributing work across persistent CTAs

All {summary['successful_simx_executions']} timing SimX runs passed numerical checks. The source and device binary match the preceding study. The sweep varies the matrix dimensions, K, CTA count and 8/16 hardware warp slots. The three-stage result depends jointly on role allocation and CTA count. Some configurations beat two stages, while others were substantially slower.

## 1. Experimental Problem and Control Conditions

The main matrix is fixed at M=256 and N=128, resulting in 16 64×32 output tiles. K=64/256, and the number of CTA's is g=1/2/4/8. Each CTA processes 16/8/4/2 consecutive output tiles respectively. CTA i processes tiles i, i+g, i+2g, etc., so the pipeline is not reduced to having only one output per CTA.

- Vortex v3.0 fixed submission, `7fe19369587c087f902c3e2bc2add612aa910a95`, toolchain v3.0.1.
- 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM; LSU pending=16, AMO RS=8, L2/L3 disabled. There are 8/16 complete and valid configurations, with only a difference in NUM_WARPS.
- The unchanged `tests/regression/activation_balance` application uses the same application, RTL and SimX source as the previous study. All runs match the prior source hashes and device binary SHA256: `{summary['binary_sha256']}`.
- The conventional fusion uses 4 warps, 6 KiB of SMEM; the two-stage approach uses 4 compute + 1 loader, 6 KiB. The three-stage A1/U4 approach uses 4 compute + 1 loader + 1 activation, while A2/U4 uses 2 activations. In total, this approach uses 6/7 warps, 14 KiB. The depth of A/B is 2, and the depth of C is 1.
- The conventional fusion retains prefetching across output tiles. The two-stage ReLU is kept within the compute accumulator, while the three-stage version is transferred via the shared memory C queue. Synchronization includes the original BAR in the LSU drain and the tail emptying.

Changing g also affects the number of CTA management operations, the length of the pipeline per CTA, the order of tile traversal, cache reuse, and residency competition. This is an overall comparison of the actual scheduling schemes, and it is not possible to attribute all cycle changes solely to occupancy. Increasing the hardware warp also has context and scheduling state capacity costs; therefore, no area-equivalent comparison was performed in this experiment.

## 2. Accuracy and Progress

All usage cases check the precise CPU reference, coverage of positive/negative/zero inputs, NaN sentinels, and the final output hash. Under the same matrix/seed, the hashes of each execution method, CTA count, and hardware warp configuration are consistent.

Additionally, 9 output tiles were allocated to 4 CTA's (3/2/2/2), and 15 tiles were allocated to 8 CTA's (2/2/2/2/2/2/2/1). This resulted in an uneven distribution of tiles, odd number of queue algebras, and the situation where the last CTA had only one output. The matrix dimensions remained aligned with the tiles, and there were no test parts with boundary tiles.

Main scanning: 64 cases; multiple CTA smoke: 4 cases; uneven allocation/seed verification: 24 cases; critical repetition: 32 cases; second seed review for the optimal number of CTA cases: 16 cases; debug trace: 8 cases. The formal repetitions and debug cycles/instructions/global requests for the same configuration are all consistent.

## 3. Complete scans with a fixed total workload

The lower the cycle, the better. Both A1/A2 involve four sets of loop unrolling and three stages.

{table(['hardware warps','K','CTA number: g','Every CTA tile','Conventional fusion','Two-stage','Three-stage A1/U4','Three-stage A2/U4'],matrix_rows)}

## 4. Select the optimal number of CTA within the scanning range for each method

The following methods each select the minimum period based on g=1/2/4/8; The parentheses indicate the corresponding values of g. In the last two columns, choose the “3-stage” option from A1/A2. This corresponds to the best results obtained through single-stage fusion and two-stage fusion methods. Negative values indicate a shorter three-phase cycle.

{table(['hardware warps','K','Best conventional fusion','Best Two-Stage','Best A1/U4','Best A2/U4','Best Three-Stage vs. Ordinary','Best Three-Stage vs Two-Stage'],best_rows)}

Main Observations:

- 8-warp, K=64: The optimal three-stage configuration is A2/U4, g=1, with 80,797 cycles; the optimal conventional fusion is g=4, with 85,148 cycles. The current three-stage configuration can achieve a slight practical gain, but increasing the number of CTA will lead to a significant degradation.
- 16-warp, K=64: The optimal three-stage switch is A1/U4, g=2, with 80,423 cycles. This is approximately 3.33% less than the optimal two-stage approach (83,192 cycles), and 5.53% less than the optimal single fusion approach (85,132 cycles). The optimal activation distribution for a single CTA is not always the best for multiple CTAs.
- 8-warp, K=256: Best conventional fusion, 242,342 cycles, still faster than the best three-stage method with 267,631 cycles. Just looking at the 381,134 cycles for conventional fusion at g=1 would exaggerate the relative advantage of parallelization; it is necessary to allow conventional fusion to also choose an appropriate CTA number.
- 16-warp, K=256: Best three-phase result is 236,663, which is only about 0.18% different from the best two-phase result of 237,088. This should be considered a very close result within this batch, and no generalized conclusion on a significant stability advantage should be drawn.

These minimum values are merely the best points within the current scan range, and cannot be considered as the global optimal scheduling strategy. Compared to the previous round of 5 output tiles, the length of this batch's M/N, footprint, and tile sequence has also changed. The new gains cannot be simply interpreted as "the sequence is longer".

## 5. The second seed reviews the optimal points

Select the best g for each method based on the complete matrix with seed=1. Then, recheck with seed=2026, without having to select g again for the second seed.

{table(['hardware warps','K','Method','The selected g','seed1 cycles','seed2026 cycles'],best_validation)}

## 6. Actual CTA residency and workload

Use the existing dispatch and tmask=0 exit events to reconstruct the logic CTA lifecycle. Identify the logic CTA by blockIdx. Allow the hardware slot ID to be reused by subsequent CTA's. Each allocation/exit is paired, appears in all ranks, and leaves no remaining warps.

{table(['hardware warps','g','Method','Peak Live Warp','Peak has started but not yet ended CTA','Peak values survive simultaneously across all warps in CTA'],peaks)}

The dispatcher allocates tasks per warp, so it is possible for some CTA to occupy only a portion of warps. The peak values in the table may occur at different times, and should not be considered as a time-average occupancy. The dispatch logs do not have precise timestamps, and the preceding_trace_cycle in the CSV file is used only for locating adjacent traces.

At 16-warp and g=2, both A1 and A2 have two CTA's with their full warp remaining, using 12/14 warps each. The lower cycles of A1 cannot be explained solely by "more complete CTA's remaining"; scheduling, launching, and memory access competition at different stages still need further differentiation.

Collect the WGMMA and FMIN_MAX based on the physical warp and the current logical CTA/rank. Check the number of tiles, the number of K iterations, and all participants for each CTA. All values are for M=256, N=128, K=64, so the workload should be the same for all cases.

{table(['hardware warps','g','Method','DXA transfers','WGMMA events','ReLU events','Next activation events within the calculation window','Counting the intersection over the same tick according to CTA'],work_rows)}

The activation of all outputs in the three-stage process begins only after the complete K-reduction of that output has been performed. In the conventional fusion/two-stage check, each computational warp processes its output row only after completing its own K-reduction. Output overlap occurs only within the same logical CTA, to avoid mistaking the independent execution of two CTA's for overlapping execution within that CTA.

The intersection of the event window and the same tick represents overlapping evidence, not utilization rate or pure FPU latency. The global memory request count includes data, instructions, and the stack, and cannot be directly interpreted as tensor bytes, bandwidth, or energy consumption. The contributions of shared memory, LSU drain, cache, and scheduling have not yet been quantified separately.

## 7. Repeated execution

The cycle range for the main matrix, two additional repetitions, and the corresponding debug runs is as follows; the second seed is listed separately in the previous section.

{table(['hardware warps','g','Method','Same Input Observation Counts','min cycles','max cycles'],repeat_rows)}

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
'''
    (HERE/'RESULTS.md').write_text(report,encoding='utf-8')


if __name__=='__main__':
    main()
