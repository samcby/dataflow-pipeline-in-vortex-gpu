#!/usr/bin/env python3
"""Check the controlled resource sweep and reconstruct CTA residency."""

import csv
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import log_path, result_path

from config_probe import HERE, differences
from trace_residency import parse



def local(path):
    return log_path(path)


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
        '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
        ['| ' + ' | '.join(str(x) for x in row) + ' |' for row in rows])


def change(after, before):
    return 100 * (after / before - 1)


def main():
    runs = {(w, phase): json.loads(result_path(f'warp{w}_{phase}_results.json').read_text())
            for w in (8, 16) for phase in ('matrix', 'trace')}
    previous = json.loads(result_path('relu_matrix_results.json').read_text())
    previous_extra = json.loads(result_path('relu_validation_results.json').read_text())
    old = {(c['m'], c['n'], c['k'], c['seed'], c['mode']): c
           for c in previous['cases'] + previous_extra['cases'] if c['mode'] in (2, 3)}
    cases = {}
    references = runs[(8, 'matrix')]
    for (warps, phase), run in runs.items():
        if run['status'] != 'complete' or not all(c['passed'] for c in run['cases']):
            raise RuntimeError('Unfinished or failed sweep')
        if run['source_hashes'] != references['source_hashes']:
            raise RuntimeError('Application source mismatch')
        if run['binary_sha256'] != references['binary_sha256']:
            raise RuntimeError('Device binary changed between resource configurations')
        diff = differences(references['effective_config'], run['effective_config'])
        if set(diff) != ({'VX_CFG_NUM_WARPS'} if warps == 16 else set()):
            raise RuntimeError('Unexpected configuration difference')
        for c in run['cases']:
            if c['hardware_warps'] != warps or c['cta_warps'] != (4 if c['mode'] == 2 else 5):
                raise RuntimeError('Unexpected launch shape')
            key = (c['m'], c['n'], c['k'], c['seed'], c['mode'])
            if phase == 'matrix':
                cases[(warps,) + key] = c
                if warps == 8 and key in old and (c['chain'] != old[key]['chain']
                                                  or c['output_hash'] != old[key]['output_hash']):
                    raise RuntimeError('Eight-warp baseline no longer reproduces prior results')
            elif c['chain'] != next(x['chain'] for x in runs[(warps, 'matrix')]['cases']
                                   if all(x[k] == c[k] for k in ('m', 'n', 'k', 'seed', 'mode'))):
                raise RuntimeError('Debug instrumentation changed execution counts')

    groups = {key[1:5] for key in cases}
    for group in groups:
        if len({cases[(w,) + group + (mode,)]['output_hash'] for w in (8, 16) for mode in (2, 3)}) != 1:
            raise RuntimeError('Output mismatch across hardware/algorithm configurations')

    residency = []
    for w in (8, 16):
        for c in runs[(w, 'trace')]['cases']:
            summary, rows = parse(local(c['trace']), w, c['cta_warps'], 8)
            summary.update(mode=c['mode'], trace=c['trace'])
            residency.append(summary)
            with (HERE / f"residency_w{w}_v{c['mode']}.csv").open('w', newline='') as out:
                writer = csv.DictWriter(out, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)

    shapes = [(64, 32, k) for k in (64, 256)] + [(m, 128, k) for m in (128, 256) for k in (64, 256)]
    performance, scaling, traffic = [], [], []
    for m, n, k in shapes:
        b8, p8, b16, p16 = [cases[(w, m, n, k, 1, mode)]['chain']
                            for w, mode in ((8, 2), (8, 3), (16, 2), (16, 3))]
        performance.append([f'{m}×{n}×{k}', b8['cycles'], p8['cycles'],
            f"{change(p8['cycles'], b8['cycles']):+.2f}%", b16['cycles'], p16['cycles'],
            f"{change(p16['cycles'], b16['cycles']):+.2f}%"])
        scaling.append([f'{m}×{n}×{k}', f"{change(b16['cycles'], b8['cycles']):+.2f}%",
                        f"{change(p16['cycles'], p8['cycles']):+.2f}%"])
        traffic.append([f'{m}×{n}×{k}'] + [x['reads'] + x['writes'] for x in (b8, p8, b16, p16)])
    peak_rows = [[x['hardware_warps'], 'Conventional fusion' if x['mode'] == 2 else 'PC fusion',
                  x['peak']['live_warps'], x['peak']['started_live_ctas'],
                  x['peak']['fully_admitted_live_ctas'], x['peak']['all_warps_live_ctas']]
                 for x in residency]
    count = sum(len(run['cases']) for run in runs.values())
    summary = dict(successful_runs=count, matrix_runs=len(cases), trace_runs=len(residency),
        controlled_differences=differences(references['effective_config'], runs[(16, 'matrix')]['effective_config']),
        source_hashes=references['source_hashes'], identical_binary_sha256=references['binary_sha256'],
        performance=performance, scaling_16_vs_8=scaling, memory_request_totals=traffic,
        residency=residency, provenance={f'w{w}_{p}': run['logs'] for (w, p), run in runs.items()},
        limitations=['not an equal-area or equal-register-capacity comparison',
                     'CTA residency peaks are event-order peaks, not average occupancy',
                     'only finite exact-dyadic inputs and timing SimX are verified'])
    (HERE / 'analysis.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    with (HERE / 'measurements.csv').open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['hardware_warps', 'M', 'N', 'K', 'seed', 'mode', 'cycles',
                         'instructions', 'dram_read_requests', 'dram_write_requests', 'output_hash'])
        for key in sorted(cases):
            c = cases[key]
            writer.writerow(list(key) + [c['chain'][name] for name in ('cycles', 'instructions', 'reads', 'writes')]
                            + [c['output_hash']])

    report = f'''# Eight versus sixteen warp slots with fixed compute and memory resources

## Conclusion

This round of experiments used the same kernel software to verify the impact of additional warp state capacity. **All 32 performance/correctness cases and 4 debug cases have been passed**. In scenarios with multiple CTAs, PC fusion in a 16-warp configuration reduced the cycle time by approximately 17%–20% compared to its 8-warp configuration. The difference compared to conventional fusion decreased from approximately 19%–23% to −2.6% to +1.0%. The situation remained largely unchanged in single CTA scenarios.

Scheduling trace verification: In conventional fusion, the peak value of "all warps of a single CTA surviving simultaneously" increased from 2 to 4, and the PC increased from 1 to 3. The results support the previous conclusions regarding the relationship between multi-CTA degradation and warp residency resources, as well as scheduling interleaving. However, they do not prove that all differences can be explained by a single occupancy number.

## 1. Experimental Control

- Vortex v3.0 commit `{references['source_commit']}`, toolchain v3.0.1.
- Independent construction: `build32-warp-capacity-8`, `build32-warp-capacity-16`, the original construction and the original baseline are retained.
- Fixed 1 core, 32 lanes/warp, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, and all cache configurations; L2/L3 disabled.
- When NUM_WARPS is changed to 16, the default LSU pending size will change from 16 to 32, and the AMO RS size will change from 8 to 16. Therefore, this round will explicitly fix the values for both configurations: `VX_CFG_LSU_PENDING_SIZE=16`, `VX_CFG_AMO_RS_SIZE=8`, and `VX_CFG_LMEM_LOG_SIZE=16`.
- The only configuration differences in the fully analyzed version are related to `VX_CFG_NUM_WARPS: 8→16`. The 8-warp control has not changed any of the previously analyzed configuration items, and it has reproduced the same cycle, number of requests, and output hash as the previous identical case.
- Using the previously verified `gemm_relu` source code, the conventional fusion is set to 4 warps/CTA, with a PC of 4 compute + 1 loader. Both methods fuse ReLU, using double buffering; no additional independent activation warps are added.
- Both configurations produced the **same device kernel binary**, SHA256 `{references['binary_sha256']}`. Each configuration used its own matching SimX driver.

Increasing the hardware warp naturally increases the capacity of registers/context and scheduling states. In this experiment, the focus is on computing units, shared memory, and explicit memory access queues, rather than comparing equal areas or equal total register capacity. No PPA measurements were taken.

## 2. Workload and Correctness

The main seed=1 covers the 64×32×64/256 for a single CTA, the 128×128×64/256 for 8 CTAs, and the 256×128×64/256 for 16 CTAs. Additionally, the 64×32×256 and 128×128×64 scenarios have an extra seed=2026.

The input, CPU reference, zero rows/columns, NaN sentinels, and precise numerical checks remain the same as in the previous round. Under all shape/seed combinations, the final output hashes of the two execution methods and two hardware configurations are consistent. The cycles, instructions, and memory requests for the 4 debug cases are also the same as those for the corresponding normal runs.

## 3. Cycle Results

The following table shows the simulation device cycles for seed=1. The lower the value, the better. "PC change" refers to PC/conventional fusion −1.

{table(['M×N×K', '8w conventional fusion', '8w PC', '8W PC Changes', '16w conventional fusion', '16w PC', '16W PC Changes'], performance)}

Compare the 16-warp results of each method itself with its 8-warp results:

{table(['M×N×K', 'conventional fusion Cycle Variation', 'PC Cycle Variation'], scaling)}

The single CTA does not have additional CTA concurrency opportunities; both methods differ by only a few cycles. In multiple CTA scenarios, the PC benefits are significantly greater. The changes in conventional fusion are smaller, and they are not always faster. This makes the explanation of “additional resident warps helping PC to hide latency” more consistent with the current comparison results than the explanation of “increased computational throughput”.

## 4. Trace of full and partial CTA residency

Reconstruct the warp→CTA attribution from the exit events of the existing schedulers, `dispatch CTA warp` and `tmask=0`. Each trace contains 8 CTA instances; in conventional fusion, there are 32 warp assignments/exits per instance, and 40 PC instances. All are paired and there are no remnants at the end.

{table(['hardware warps', 'Method', 'Peak Live Warp', 'Peak has started and has not ended yet CTA', 'Peak rank: All ranks that have been occupied and not yet ended in CTA', 'Peak values survive simultaneously across all warps in CTA'], peak_rows)}

The dispatcher allocates resources per warp, without reserving all warps required for a CTA atomically. Once some warps in a CTA exit, other CTA's may enter earlier. Therefore, the statement “8 hardware warps can only accommodate one 5-warp CTA” is only a intuitive estimate of the capacity of a complete CTA, and should not be interpreted as meaning that the scheduler never allows a second CTA to appear.

The aforementioned different peak values do not necessarily occur at the same time, nor are they a time-average occupancy. The dispatch logs do not have an exact cycle field, so the `preceding_trace_cycle` in the CSV file is only used to locate adjacent traces. The peak statistics are based on the sequence of events, not calculated based on the average dwell time.

## 5. Memory Requests and Dynamic Execution

The following table shows the total number of global memory read+write requests, including data, instruction, and stack accesses. It is not directly converted into tensor bytes or energy consumption.

{table(['M×N×K', '8w conventional fusion', '8w PC', '16w conventional fusion', '16w PC'], traffic)}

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
'''
    (HERE / 'RESULTS.md').write_text(report, encoding='utf-8')
    print(json.dumps(dict(runs=count, performance=performance, residency=peak_rows), ensure_ascii=False))


if __name__ == '__main__':
    main()
