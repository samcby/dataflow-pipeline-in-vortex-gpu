#!/usr/bin/env python3
"""Summarize saved measurements and existing SimX DXA/TCU trace events."""

import csv
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import log_path, result_path
import re

HERE = Path(__file__).resolve().parent


def local_path(path):
    return log_path(path)


def main():
    old = json.loads(result_path('proposal_probe_results.json').read_text())
    runs = {phase: json.loads(result_path(f'pc_{phase}_results.json').read_text())
            for phase in ('micro', 'gemm', 'diagnostic', 'trace', 'indexing')}
    for phase, run in runs.items():
        if phase != 'diagnostic' and run['status'] != 'complete':
            raise RuntimeError('Incomplete run: ' + phase)
        if not all(case['passed'] for case in run['cases']):
            raise RuntimeError('Failed case: ' + phase)
    if len(runs['diagnostic']['cases']) != 6 or len(runs['trace']['debug_traces']) != 2:
        raise RuntimeError('Expected six controls and two recovered debug traces')
    if any(step['exit_code'] and not step['name'].startswith('trace_depth')
           for step in runs['diagnostic']['steps']):
        raise RuntimeError('Diagnostic failure outside the recovered trace step')
    cases = {case['name']: case for run in runs.values() for case in run['cases']}

    def cycles(name):
        return int(cases[name]['summary'][1])

    def change(after, before):
        return 100 * (after / before - 1)

    def table(headers, rows):
        return '\n'.join(['| ' + ' | '.join(headers) + ' |',
            '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
            ['| ' + ' | '.join(str(x) for x in row) + ' |' for row in rows])

    trace_summary = []
    for trace in runs['trace']['debug_traces']:
        text = local_path(trace['log']).read_text(errors='replace')
        starts = [int(x) for x in re.findall(r'TRACE\s+(\d+): .*dxa-core\[0\] start:', text)]
        ends = [int(x) for x in re.findall(r'TRACE\s+(\d+): .*dxa-core\[0\] complete:', text)]
        compute = [int(x) for x in re.findall(r'TRACE\s+(\d+): .*?-tcu execute: op=WGMMA,.*rd=f', text)]
        if len(starts) != 8 or len(ends) != 8 or len(compute) != 512:
            raise RuntimeError('Unexpected trace event counts')
        intervals = list(zip(starts, ends))
        if not all(a < b for a, b in intervals):
            raise RuntimeError('Invalid DXA interval pairing')
        overlap = [tick for tick in compute if any(a <= tick < b for a, b in intervals)]
        summary = re.findall(r'PERF:\s+instrs=(\d+),\s*cycles=(\d+),\s*IPC=([0-9.]+)', text)[-1]
        expected = cases[f"pc_d{trace['depth']}_small_k64"]['summary']
        if list(summary) != expected:
            raise RuntimeError('Debug execution differs from measured execution')
        trace_summary.append(dict(depth=trace['depth'], dxa_intervals=intervals,
            wgmma_compute_events=len(compute), events_inside_dxa_interval=len(overlap),
            distinct_overlap_cycles=len(set(overlap)), first_overlap_cycle=min(overlap) if overlap else None,
            summary=summary, source=trace['log']))
        with (HERE / f"trace_depth{trace['depth']}_events.csv").open('w', newline='') as out:
            writer = csv.writer(out)
            writer.writerow(['event', 'start_cycle', 'end_cycle', 'inside_dxa_interval'])
            for a, b in intervals:
                writer.writerow(['DXA_active', a, b, ''])
            for tick in compute:
                writer.writerow(['WGMMA_compute_uop', tick, tick,
                                 int(any(a <= tick < b for a, b in intervals))])

    old_single = {case['k']: case for case in old['cases'] if case['variant'] == 'single'}
    old_rows = []
    for case in sorted((c for c in old['cases'] if c['variant'] == 'double'), key=lambda c: c['k']):
        baseline = old_single[case['k']]
        old_rows.append([case['k'], int(baseline['summary'][1]), int(case['summary'][1]),
            f"{change(int(case['summary'][1]), int(baseline['summary'][1])):+.2f}%",
            f"{change(int(case['summary'][0]), int(baseline['summary'][0])):+.2f}%"])

    gemm_rows = []
    for k in (16, 32, 48, 64, 256):
        gemm_rows.append([f'64×32×{k}', cycles(f'single_small_k{k}'), cycles(f'double_small_k{k}'),
                          cycles(f'pc_d1_small_k{k}'), cycles(f'pc_d2_small_k{k}')])
    gemm_rows.append(['128×128×64', cycles('single_large_k64'), cycles('double_large_k64'),
                      cycles('pc_d1_large_k64'), cycles('pc_d2_large_k64')])
    micro_rows = [[work, cycles(f'perf_p0_w{work}'), cycles(f'control_pc_d1_w{work}'),
                   cycles(f'perf_p1_w{work}'),
                   f"{change(cycles(f'perf_p1_w{work}'), cycles(f'control_pc_d1_w{work}')):+.2f}%"]
                  for work in (0, 32)]
    control_rows = [[f'{m}×{n}×{k}', cycles(f'control5_m{m}_n{n}_k{k}'),
                     cycles(f'pc_d2_{size}_k{k}'),
                     f"{change(cycles(f'pc_d2_{size}_k{k}'), cycles(f'control5_m{m}_n{n}_k{k}')):+.2f}%"]
                    for m, n, size in ((64, 32, 'small'), (128, 128, 'large')) for k in (64, 256)]
    mask_rows = []
    for m, n, size, k in ((64, 32, 'small', 64), (64, 32, 'small', 256),
                           (128, 128, 'large', 64), (128, 128, 'large', 256)):
        before = cycles(f'pc_d2_{size}_k{k}')
        after = cycles(f'mask_d2_m{m}_n{n}_k{k}')
        mask_rows.append([f'{m}×{n}×{k}', before, after, f'{change(after, before):+.2f}%'])
    count = sum(len(run['cases']) for run in runs.values()) + len(trace_summary)
    summary = dict(source_commit=runs['gemm']['source_commit'], successful_executions=count,
        effective_config=runs['indexing']['effective_config'],
        old_buffer_comparison=old_rows, gemm_comparison=gemm_rows,
        micro_comparison=micro_rows, five_warp_controls=control_rows,
        indexing_comparison=mask_rows, trace_summary=trace_summary,
        provenance={phase: run['logs'] for phase, run in runs.items()},
        diagnostic_note='Control cases passed; first trace redirection failed on a space in path. Trace phase recovered both runs.')
    (HERE / 'analysis.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    report = f'''# Initial intra-core producer–consumer experiments

This record corresponds to the first batch of experiments that have progressed from the proposal stage to implementation. The conclusions are only applicable to the fixed v3.0 version and the current configuration. This batch has completed the software phase prototype, but no complete WASP compiler, RFQ, activation phase, or cross-core queue has been implemented.

## Configuration, code, and validation scope

- Vortex commit `{runs['gemm']['source_commit']}`, RV32, toolchain v3.0.1.
- 1 core, 8 hardware warps, 32 lanes/warp, issue width=4, 4 TCU blocks; FP16 input, FP32 output, RS WGMMA.
- Effective configuration: `{json.dumps(runs['indexing']['effective_config'], sort_keys=True)}`. L2 and L3 are disabled, matching the cache settings of the original baseline.
- New build directory: `/root/cs254a/project20/vortex/build32-pipeline`, retaining the old baseline build.
- New applications: `dxa_pc`, `sgemm_tcu_wg_pc`, `sgemm_tcu_wg_control5`, `sgemm_tcu_wg_pc_mask`. All of them have been placed in separate directories under `tests/regression/`. No modifications have been made to the upstream RTL, SimX, or existing GEMM applications that are under version control.
- **{count} runs passed** with the final protocol, including correctness and counter tests and two debug traces. GEMM uses the upstream CPU reference and K-dependent ULP bounds. The microbenchmark checks exact equality for every uint32 element.
- The first version also passed the tests, but its release barrier has not yet been emptied. The final version was measured again after completing the release of all slots. The logs from the first version were retained and not mixed in with the following comparisons.

## 2. Analysis of Existing Small Tests

The following is the old record for M=N=128; the change is “double buffering / single buffering − 1”.

{table(['K', 'Single-buffer cycles', 'Double-buffered cycles', 'Cyclic Variation', 'Change in the number of instructions'], old_rows)}

In this set of inputs, the additional dynamic number of instructions with double buffering increases linearly with the number of K tiles: `728 × (K/16) − 432`. This indicates that the management overhead persists, but it is not possible to directly convert each additional instruction into a fixed cycle cost.

The double-buffered shared-memory banks experience decreases in stalls at K=32/128/256, and increases at K=64; at K=256, the stalls decrease while the total number of cycles increases. The improvement in IPC also includes more management instructions. Therefore, neither individual stalls nor IPC can replace the end-to-end cycle.

The original configuration uses 4 warps and 3/6 KiB of shared memory per CTA. The LMEM, on the other hand, is 64 KiB. Both buffer capacities can accommodate two CTA's. It cannot be simply assumed that the degradation in old results is due to a “doubled shared memory leading to reduced CTA residency.” Changing K will also affect the footprint and access span. The old experiments did not account for these factors.

## 3. New Prototype and Synchronization Protocols

`dxa_pc` uses two warps within the same CTA: one sends DXA, and the other consumes tiles from the shared memory and writes back the results. The consuming operation includes a configurable number of uint32 recursive calls, used to create a controllable amount of computation, and does not represent an AI kernel.

Each slot uses a `ready` and `free` barrier. Producers first register their expected DXA completion time, then send requests without blocking. Consumers wait for the `ready` status before reading tiles, and finally arrive when the slot becomes `free`. Producers wait for the slot to become `free` before reusing it. The last round also completely empties the `free` generation, preventing any unfinished release counts from remaining when CTA retirement occurs.

The GEMM prototype retains 4 computing warps, with an additional 5th loading warp added; the M-dimensional computing tile is still determined by 4 computing warps, while the barrier is handled by 5 warps. After adjusting the number of host launches, tile indices, and barriers, this configuration can correctly run in this batch of SimX experiments. The original 4-warp configuration used in the host example does not match the configuration that the proven hardware cannot accommodate with an additional loader.

## 4. Micro-testing: Distinguishing between pipeline depth and protocol overhead

64 tiles, with 64 uint32 elements per tile. All versions use two CTA warps; the “serial” version waits synchronously per tile, while the “PC” version employs the aforementioned independent phase protocol.

{table(['Number of Recursion Calls per Element', 'Serial Depth2 Cycles', 'PC depth1 cycles', 'PC depth2 cycles', 'PC depth2 is relative to depth1.'], micro_rows)}

The improvement in PC relative to seriality includes differences in synchronization structures and instruction overhead; PC depth1/depth2 is a more direct comparison of buffer depths. As the number of recursive calls increases, the gap between the two decreases, and the benefits of micro-testing cannot be extrapolated to GEMM.

## 5. GEMM: Can overlap, but has not yet exceeded the original double buffering

The 64×32 output corresponds exactly to one CTA; 128×128 corresponds to 8 CTA. The following table shows the device cycles for the latest, same batch of builds, including filling, emptying, and synchronization within the kernel. This does not represent the wall clock time of the host simulation.

{table(['M×N×K', 'Upstream Single Buffer 4 Warps', 'Upstream double buffering with 4 warps', 'PC depth1 5 warp', 'PC depth2 5 warp'], gemm_rows)}

In the K=64 scenario, dual buffering upstream of a single CTA is superior to single buffering. However, the 8-CTA case still replicated the slower results of dual buffering seen in the old records. This indicates that workload/scheduling conditions can alter the effectiveness of buffering.

PC depth2 is superior to PC depth1, but the current prototype has not yet surpassed the upstream 4-warp double buffering. It is necessary to consider protocol management, instruction selection, and CTA concurrency simultaneously. It cannot be inferred that the final performance will be faster just based on the presence of overlaps.

### 5-warp Resource Mapping

In the regular double-buffer architecture, an additional warp is added that only participates in the barrier operation and does not perform the GEMM operation. The computational cost and the number of output tiles remain unchanged. The CTA also occupies 5 warps.

{table(['M×N×K', '5-warp ordinary double-buffer cycles', '5-warp PC depth2 cycles', 'Relative Control of PC'], control_rows)}

Under 8 hardware warps, the maximum warp capacity of a 4-warp CTA is 2 CTAs, and for a 5-warp CTA, it is 1 CTA. In a 128×128×64 configuration, 4-warp double buffering requires 41,970 cycles, while 5-warp normal double buffering requires 52,810 cycles, with a PC of 47,940. The cost associated with additional warp/synchronization participation is quite evident; it also changes the barrier overhead, and cannot be considered merely a comparison that changes only the occupancy.

## 6. Timing Evidence

From the existing SimX debug event pairs for the DXA worker's start/complete, obtain the semi-open interval `[start,end)`; check whether the execution time of the uop calculated in the WGMMA floating-point destination register falls within this interval. No modifications were made to the simulator to add idealized overlap.

{table(['PC Buffer Depth', 'DXA transfers', 'WGMMA computational events', 'Events that occur within the DXA active interval', 'The number of different cycles for these events'], [[x['depth'], len(x['dxa_intervals']), x['wgmma_compute_events'], x['events_inside_dxa_interval'], x['distinct_overlap_cycles']] for x in trace_summary])}

In depth2, the DXA activity interval for the next A tile is 1725–2217, and the first WGMMA calculation event that overlaps occurs at cycle 2086. There are no such overlapping events in depth1. The number of execution instructions and cycles for debug and non-debug modes are consistent.

This is evidence that the loading and computation processes overlap in reality. The aforementioned event counts cannot be directly used as TCU or memory bandwidth utilization. The original log paths from `trace_depth1_events.csv`, `trace_depth2_events.csv`, and `analysis.json` can be reviewed.

## 7. Single-variable experiment on buffer indices

The prototype reverse-engineering exists for `remu`. Since the host only allows depth=1/2, replace the three occurrences of `i % depth` with equivalent `i & (depth-1)`. Other protocols and hardware configurations remain unchanged. Create a separate mask application. Cover depth1/2, single tile, odd tile, multiple slot reuse, and multiple CTA.

{table(['M×N×K', 'Original PC depth2 cycles', 'Mask Index Cycles', 'The mask relative to the original PC'], mask_rows)}

Presence of `remu` in the mask variant's kernel text: `{runs['indexing']['kernel_text_has_remu']}`. This comparison isolates indexing costs in the hand-written prototype. It does not reproduce WASP's compiler optimization.

## 8. Conclusions and Next Steps

The process has now progressed from “upstream single/double buffering comparison” to “correct independent loader/compute prototypes, with evidence of temporal overlap”. The current performance bottleneck is more worthy of further investigation regarding CTA resource allocation, buffering management, and the differences between the existing double buffering approach. It is not sufficient to simply increase the queue depth.

Next suggestion: Starting with the best verified version of the index, first integrate ReLU into GEMM, and create a separate ReLU kernel comparison. Then evaluate whether it is worth adding an independent activation phase. The upstream test inputs should be non-negative; when verifying ReLU, add mixed positive and negative inputs and independent CPU references to avoid ReLU degenerating into identity operations. Cross-core/L2 queues will be carried out thereafter.

This batch of results only verifies the normal timing SimX. No RTL parity, XRT integration, PPA, or FPGA verification has been performed. Nor has a complete performance conclusion for the load–GEMM–activation operator chain been established. The input/output workload of GEMM itself remains unchanged. Therefore, this batch does not advocate for off-chip round trips that have already reduced the intermediate results of the entire chain.

## 9. Reproduction and Documentation

Executed in the root environment of Ubuntu-22.04; source and build files remain in a spaceless Linux path:

```bash
python3 'experiments/pc_pipeline/run.py' --phase micro
python3 'experiments/pc_pipeline/run.py' --phase gemm
python3 'experiments/pc_pipeline/run.py' --phase diagnostic
python3 'experiments/pc_pipeline/run.py' --phase indexing
python3 'experiments/pc_pipeline/analyze.py'
```

`diagnostic` includes resource comparisons and two traces; `trace` can only rerun the trace. The script records commands, exit codes, configurations, source file snapshots or hashes, and individual results. For complete traceability, refer to `analysis.json`.

Six control cases for the initial diagnostic passed, but the shell log redirection in the trace failed due to a space in the path. It has been changed to use Linux temporary logs without spaces, which are then copied back to the shared directory. Two cases in the trace phase were successful, while the failed logs are retained. The configuration metadata reading supplements the RV32 XLEN parameters used in the build; this does not change the hardware configuration of the already executed cases.
'''
    (HERE / 'RESULTS.md').write_text(report, encoding='utf-8')
    print(json.dumps(dict(successful_executions=count, indexing=mask_rows,
                          traces=[{k: x[k] for k in ('depth', 'events_inside_dxa_interval')} for x in trace_summary]),
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
