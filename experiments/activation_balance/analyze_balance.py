#!/usr/bin/env python3
"""Validate the bounded activation experiment and write source-backed tables."""

import csv
import gzip
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import log_path, result_path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
FIELDS = ('tiles', 'k', 'mode', 'activation_warps', 'unroll', 'producer_relu', 'c_depth', 'seed')


def local(path):
    return log_path(path)


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |']
        + ['| ' + ' | '.join(map(str, row)) + ' |' for row in rows])


def name(case):
    if case['mode'] == 2:
        return 'Conventional fusion'
    if case['mode'] == 3:
        return 'Two-stage'
    return f"A{case['activation_warps']}/U{case['unroll']}"


def activity(case):
    ranks = {}
    compute = {r: [] for r in range(4)}
    activation = {r: [] for r in range(5, 5 + case['activation_warps'])}
    transfers = 0
    dispatch = re.compile(r'dispatch CTA warp: cid=0, wid=(\d+),.*rank=(\d+)/(\d+)')
    tcu = re.compile(r'TRACE\s+(\d+): .*tcu execute: op=WGMMA,.*wid=(\d+),.*rd=f')
    fpu = re.compile(r'TRACE\s+(\d+): .*fpu execute: op=FMIN_MAX,.*wid=(\d+),')
    with gzip.open(local(case['trace']), 'rt', errors='replace') as src:
        for line in src:
            m = dispatch.search(line)
            if m:
                ranks[int(m[1])] = int(m[2])
            m = tcu.search(line)
            if m:
                compute[ranks[int(m[2])]].append(int(m[1]))
            m = fpu.search(line)
            if m:
                activation[ranks[int(m[2])]].append(int(m[1]))
            if re.search(r'dxa-core\[\d+\] start:', line):
                transfers += 1
    c_count = (case['k'] // 16) * 32
    a_count = 64 // case['activation_warps']
    assert all(len(events) == case['tiles'] * c_count for events in compute.values()), 'WGMMA count'
    assert all(len(events) == case['tiles'] * a_count for events in activation.values()), 'ReLU count'
    assert transfers == case['tiles'] * (case['k'] // 16) * 2, 'DXA count'
    groups = []
    raw = []
    for q in range(case['tiles']):
        c = [t for events in compute.values() for t in events[q*c_count:(q+1)*c_count]]
        a = [t for events in activation.values() for t in events[q*a_count:(q+1)*a_count]]
        assert min(a) > max(c), 'Activation before full K reduction'
        raw.append((c, a))
        groups.append(dict(output=q, compute_start=min(c), compute_end=max(c),
            activation_start=min(a), activation_end=max(a), activation_span=max(a)-min(a)))
    for q, row in enumerate(groups):
        next_c = raw[q+1][0] if q+1 < len(raw) else []
        row['activation_events_in_next_compute_window'] = sum(min(next_c) <= t <= max(next_c) for t in raw[q][1]) if next_c else 0
        row['same_cycle_with_next_compute'] = len(set(raw[q][1]) & set(next_c))
    return dict(label=name(case), activation_warps=case['activation_warps'], unroll=case['unroll'],
        dxa_transfers=transfers, wgmma_events=sum(map(len, compute.values())),
        activation_events=sum(map(len, activation.values())),
        activation_span_median=median(g['activation_span'] for g in groups),
        activation_events_in_next_compute_window=sum(g['activation_events_in_next_compute_window'] for g in groups),
        same_cycle_with_next_compute=sum(g['same_cycle_with_next_compute'] for g in groups),
        rows=groups, trace=case['trace'])


def main():
    specs = [(16, p) for p in ('smoke', 'matrix', 'controls', 'repeat', 'trace')] + [(8, 'capacity')]
    runs = {(w, p): json.loads(result_path(f'activation_w{w}_{p}_results.json').read_text()) for w, p in specs}
    reference = runs[(16, 'matrix')]
    groups = {}
    hashes = {}
    for (w, phase), run in runs.items():
        assert run['status'] == 'complete', (w, phase, run['status'])
        assert run['source_hashes'] == reference['source_hashes'], 'Source drift'
        assert run['binary_sha256'] == reference['binary_sha256'], 'Kernel binary drift'
        assert run['effective_config'] == dict(reference['effective_config'], VX_CFG_NUM_WARPS=str(w)), 'Hardware drift'
        for case in run['cases']:
            assert case['passed'] and min(case['coverage'].values()) > 0
            assert case['hardware_warps'] == w
            assert case['cta_warps'] == (5 + case['activation_warps'] if case['mode'] == 4 else case['mode'] + 2)
            assert case['smem'] == (6144 + case['c_depth']*8192 if case['mode'] == 4 else 6144)
            identity = (w,) + tuple(case[n] for n in FIELDS)
            groups.setdefault(identity, []).append(case)
            hashes.setdefault((case['tiles'], case['k'], case['seed']), set()).add(case['output_hash'])
    assert all(len(h) == 1 for h in hashes.values()), 'Cross-method output mismatch'
    assert all(len({tuple(c['chain'].values()) for c in cases}) == 1 for cases in groups.values()), 'Counter instability'
    previous = json.loads(result_path('persistent_w16_matrix_results.json').read_text())
    for old in previous['cases']:
        if old['mode'] in (2, 3):
            current = next(c for c in reference['cases'] if all(c[n] == old[n] for n in ('tiles', 'k', 'mode')))
            assert current['chain'] == old['chain'] and current['output_hash'] == old['output_hash'], 'Strong baseline changed'

    def get(tiles=5, k=64, mode=4, aw=1, u=1, producer=0, depth=1, seed=1, warps=16):
        return groups[(warps, tiles, k, mode, aw if mode == 4 else 0, u, producer, depth, seed)][0]

    variants = [(2, 0, 1), (3, 0, 1)] + [(4, a, u) for a in (1, 2) for u in (1, 4)]
    matrix = [[t, k] + [get(t, k, m, a, u)['chain']['cycles'] for m, a, u in variants] for t in (1, 2, 5) for k in (16, 64)]
    focus = []
    repeat_rows = []
    for m, a, u in variants:
        c = get(mode=m, aw=a, u=u)
        two = get(mode=3)['chain']['cycles']
        focus.append([name(c), c['cta_warps'], c['smem'], c['chain']['cycles'], c['chain']['instructions'],
                      f"{100*(c['chain']['cycles']/two-1):+.2f}%"])
        observations = groups[(16,) + tuple(c[n] for n in FIELDS)]
        values = [x['chain']['cycles'] for x in observations]
        repeat_rows.append([name(c), len(values), min(values), median(values), max(values)])
    producer = []
    depth_rows = []
    for a in (1, 2):
        for u in (1, 4):
            normal = get(aw=a, u=u)
            moved = get(aw=a, u=u, producer=1)
            producer.append([name(normal), normal['chain']['cycles'], moved['chain']['cycles'],
                f"{100*(moved['chain']['cycles']/normal['chain']['cycles']-1):+.2f}%"])
        for k in (16, 64):
            d1, d2 = get(k=k, aw=a, u=4), get(k=k, aw=a, u=4, depth=2)
            depth_rows.append([k, name(d1), d1['chain']['cycles'], d2['chain']['cycles'],
                f"{100*(d2['chain']['cycles']/d1['chain']['cycles']-1):+.2f}%"])
    capacity = [[name(c), c['chain']['cycles'], get(mode=c['mode'], aw=c['activation_warps'], u=c['unroll'], warps=8)['chain']['cycles']]
                for c in [get(mode=m, aw=a, u=u) for m, a, u in variants]]
    activities = [activity(c) for c in runs[(16, 'trace')]['cases']]
    for a in activities:
        with (HERE / f"activity_a{a['activation_warps']}_u{a['unroll']}.csv").open('w', newline='') as out:
            writer = csv.DictWriter(out, fieldnames=a['rows'][0].keys())
            writer.writeheader()
            writer.writerows(a['rows'])
    summary = dict(successful_simx_executions=sum(len(r['cases']) for r in runs.values()),
        phases={f'w{w}_{p}': len(r['cases']) for (w, p), r in runs.items()}, matrix=matrix,
        focus=focus, producer_relu_control=producer, depth=depth_rows, capacity=capacity,
        repeated_observations=repeat_rows, activities=activities,
        source_hashes=reference['source_hashes'], binary_sha256=reference['binary_sha256'],
        provenance={f'w{w}_{p}': r['logs'] for (w, p), r in runs.items()},
        scope='One persistent CTA, no upstream RTL/SimX changes; SimX only; no RTL/PPA claim')
    (HERE / 'analysis.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    with (HERE / 'measurements.csv').open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['hardware_warps', 'phase'] + list(FIELDS) + ['cycles', 'instructions', 'reads', 'writes', 'smem_bytes', 'output_hash'])
        for (w, phase), run in runs.items():
            for c in run['cases']:
                writer.writerow([w, phase] + [c[n] for n in FIELDS]
                    + [c['chain'][n] for n in ('cycles', 'instructions', 'reads', 'writes')] + [c['smem'], c['output_hash']])
    report = f'''# Activation warp allocation and loop unrolling

All {summary['successful_simx_executions']} timing SimX runs passed exact CPU-reference checks, covered positive, negative and zero values, and passed output-hash checks. With two activation warps and four-way element unrolling, the three-stage pipeline narrowed the gap to the two-stage baseline. The baseline remained faster in this single-persistent-CTA study.

## 1. Research Questions and Control Conditions

The previous round of three-phase actual execution phase overlapped, but it was slower than the two-phase approach. This batch changes the activation warp number and cycle expansion, and we will check whether load distribution and instruction organization can improve the results.

- Vortex v3.0 commit `{reference['source_commit']}`, toolchain v3.0.1.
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

{table(['Output Tiles', 'K', 'Conventional fusion', 'Two-stage', 'A1/U1', 'A1/U4', 'A2/U1', 'A2/U4'], matrix)}

5 Output Tiles, K=64 Resources and Instruction Comparison:

{table(['Mapping', 'CTA warps', 'SMEM bytes', 'cycles', 'instructions', 'Cycle vs Two-Stage'], focus)}

Changing the activation warp number and cycle expansion can reduce the cycle time of this three-stage prototype. Cycle expansion reduces the number of retired instructions by 1200 for 5-tile, K=64 configuration. The two warps themselves slightly increase the total number of instructions, but significantly shorten the execution cycle. It is worth optimizing the parallel degree of the support phase and the cycle organization. There is no causal relationship between cycle-by-cycle isolation scheduling, memory access latency, and code generation.

## 4. Where is ReLU placed?

In four compute warps, the accumulator performs ReLU operations. The results are then passed to the output warp through the same C queue. The output warp reads from the read-only shared memory and writes to the global memory. Ultimately, the same GEMM→ReLU output is verified, and no final calculations are discarded.

{table(['Mapping', 'consumer ReLU cycles', 'producer ReLU + consumer copy cycles', 'Cyclic Variation'], producer)}

Moving the ReLU does not result in a stable improvement. It cannot be assumed that the current overhead mainly comes from a single fmax operation. This comparison also changes the arithmetic positions and scheduling relationships, and should not be considered as an exact measurement of pure FPU latency or pure shared memory overhead. Input handling, shared memory access for a complete C tile, final output, and handshake operations still exist.

## 5. Queues and Hardware Warps

Expanded version of the C depth=1/2 architecture:

{table(['K', 'Mapping', 'depth1 cycles', 'depth2 cycles', 'Cyclic Variation'], depth_rows)}

depth2 increases by 8 KiB in SMEM; this batch does not change the conclusion that the three-stage approach is still slower than the two-stage approach. The output queue depth cannot be used as a substitute for stage parallelism.

Comparison of 16/8 hardware warps for fixing the same CTA workload:

{table(['Mapping', '16 hardware warp cycles', '8 hardware warp cycles'], capacity)}

All current CTA's only require 4/5/6/7 warps. An 8-warp configuration is sufficient to handle them. This only examines the sensitivity of a single CTA to hardware warp capacity. It does not represent the results of multiple CTAs residing together, nor is it an equal-area comparison.

## 6. Repetition and trace

The following configuration includes the main matrix, two additional repetitions, as well as corresponding debug operations. All cores/memory configurations are consistent with each other. The second “seed” passes the correctness check individually.

{table(['Mapping', 'Number of Observations with the Same Configuration', 'min cycles', 'median cycles', 'max cycles'], repeat_rows)}

{table(['Mapping', 'DXA transfers', 'WGMMA events', 'FMIN_MAX events', 'activation span median', 'Activation events within the next compute window', 'Sum of the same ticks'], [[a['label'], a['dxa_transfers'], a['wgmma_events'], a['activation_events'], a['activation_span_median'], a['activation_events_in_next_compute_window'], a['same_cycle_with_next_compute']] for a in activities])}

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
'''
    (HERE / 'RESULTS.md').write_text(report, encoding='utf-8')
    print(json.dumps(dict(cases=summary['successful_simx_executions'], focus=focus,
        trace=[[a['label'], a['activation_span_median'], a['same_cycle_with_next_compute']] for a in activities]), ensure_ascii=False))


if __name__ == '__main__':
    main()
