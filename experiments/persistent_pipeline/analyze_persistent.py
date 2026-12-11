#!/usr/bin/env python3
"""Validate persistent stage results and reconstruct per-output compute/activation activity."""

import csv
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import log_path, result_path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'warp_capacity'))
from run_sweep import parse_case


def local(path):
    return log_path(path)


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
        '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
        ['| ' + ' | '.join(str(x) for x in row) + ' |' for row in rows])


def rtl_evidence(run, reference):
    if not run:
        return [], 'No RTL batch records available.'
    status = run['status']
    steps = {s['name']: s for s in run['steps']}
    completed = {c['name']: c for c in run['cases']}
    simx = run.get('simx_reference', {})
    if (status == 'complete' or run.get('source_hashes')) and run.get('source_hashes') != reference['source_hashes']:
        raise ValueError('RTL source differs from the final SimX source')
    if run.get('effective_config') != reference['effective_config'] or run.get('source_commit') != reference['source_commit']:
        raise ValueError('RTL configuration or source commit differs from the SimX experiment')

    pairs = []
    for tiles, mode in ((1, 2), (1, 4), (2, 4)):
        name = f't{tiles}_k16_v{mode}_q1_g1_s1'
        pair = dict(name=name, tiles=tiles, k=16, mode=mode)
        for backend, item in (('simx', simx.get(name)), ('rtlsim', completed.get(name))):
            step = steps.get(f'{name}_{backend}')
            if step and item is None:
                # A failed or interrupted batch can save a backend log before saving its pair.
                try:
                    item = parse_case(local(step['log']).read_text(errors='replace'))
                except FileNotFoundError:
                    pass
            pair[backend] = item
            valid = bool(item and item.get('passed') and
                         (not step or step['exit_code'] == 0) and
                         item.get('hardware_warps') == 16 and item.get('compute_warps') == 4 and
                         item.get('cta_warps') == mode + 2 and
                         item.get('chain', {}).get('cycles', 0) > 0 and item.get('output_hash'))
            coverage = (item or {}).get('coverage', {})
            pair[backend + '_valid'] = (valid and all(coverage.get(key, 0) > 0 for key in ('positive', 'negative', 'zero'))
                                        and sum(coverage.values()) == tiles * 64 * 32)
        a, b = pair['simx'], pair['rtlsim']
        pair['match'] = (a['output_hash'] == b['output_hash'] and a['coverage'] == b['coverage']
                         if pair['simx_valid'] and pair['rtlsim_valid'] else None)
        pairs.append(pair)
    verified_pairs = sum(p['match'] is True for p in pairs)
    if status == 'complete':
        if set(completed) != {p['name'] for p in pairs} or not all(p['rtlsim_valid'] for p in pairs):
            raise ValueError('Completed RTL batch lacks passing RTL results for all three cases')
        if ('kernel_sha256' in run or simx) and (
                not re.fullmatch(r'[0-9a-f]{64}', run.get('kernel_sha256', ''))
                or verified_pairs != len(pairs) or run.get('case_errors')):
            raise ValueError('Completed paired RTL batch lacks a kernel hash or matching outputs')
    note = [f'Output hashes matched for {verified_pairs}/3 paired SimX/RTL inputs, and both backends reported the same CPU-reference sample distribution.']
    if run.get('kernel_sha256'):
        note.append(f"All runs in this batch used kernel image SHA-256 `{run['kernel_sha256']}`.")
    if status == 'running':
        note.append('The batch is running, and only the saved verification results are counted in the table.')
    if status == 'failed':
        for step in (s for s in steps.values() if s['exit_code'] != 0):
            name, code = step['name'], step['exit_code']
            if name.startswith('build_') or name in ('configure', 'software'):
                phase = 'Build'
            elif name.endswith(('_rtlsim', '_simx')):
                phase = 'Kernel Testing'
            else:
                # Older blackbox runs built the RTL runtime inside the test step.
                phase = 'Build/Run Combination'
                try:
                    text = local(step['log']).read_text(errors='replace')
                    last_command = re.findall(r'^Running: (.*)$', text, re.MULTILINE)
                    if last_command and 'runtime-rtlsim' in last_command[-1]:
                        phase = 'RTL runtime construction'
                except FileNotFoundError:
                    pass
            note.append(f"{phase} step `{name}` {'timed out' if code == 124 else 'failed'} (exit={code}).")
        for name, message in run.get('case_errors', {}).items():
            note.append(f"`{name}`:{message.splitlines()[0]}.")
        if run.get('error') and not run.get('case_errors') and all(s['exit_code'] == 0 for s in steps.values()):
            note.append('Batch Error:' + run['error'].splitlines()[0] + '.')
    return pairs, ' '.join(note)


def rtl_table(pairs):
    rows = []
    for pair in pairs:
        row = [pair['tiles'], pair['k'], 'Conventional fusion' if pair['mode'] == 2 else 'Three-stage']
        for backend in ('simx', 'rtlsim'):
            item = pair[backend] or {}
            row += [item.get('chain', {}).get('cycles', '—'), item.get('output_hash', '—'),
                    ('Through' if pair[backend + '_valid'] else 'Not passed') if pair[backend] else 'No results found.']
        row.append({True: 'Match', False: 'Mismatch', None: 'Pending'}[pair['match']])
        rows.append(row)
    return table(['Number of output tiles', 'K', 'Method', 'SimX Cycle', 'SimX Output Hash', 'SimX Inspection',
                  'RTL Cycle', 'RTL Output Hash', 'RTL Inspection', 'Both ends of the output'], rows) if rows else ''


def parse_activity(case):
    ranks = {}
    compute = {rank: [] for rank in range(4)}
    activation = {rank: [] for rank in (range(4) if case['mode'] == 3 else [5])}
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
                rank = ranks[int(m[2])]
                if rank not in activation:
                    raise RuntimeError('Unexpected activation warp')
                activation[rank].append(int(m[1]))
            if re.search(r'dxa-core\[\d+\] start:', line):
                transfers += 1
    outputs = case['tiles']
    per_warp = (case['k'] // 16) * 32
    per_activation = 16 if case['mode'] == 3 else 64
    if any(len(events) != outputs * per_warp for events in compute.values()):
        raise RuntimeError('Unexpected WGMMA event count')
    if any(len(events) != outputs * per_activation for events in activation.values()):
        raise RuntimeError('Unexpected activation event count')
    if transfers != outputs * (case['k'] // 16) * 2:
        raise RuntimeError('Unexpected DXA work count')
    groups = []
    for q in range(outputs):
        c_events = [t for events in compute.values() for t in events[q * per_warp:(q + 1) * per_warp]]
        a_events = [t for events in activation.values() for t in events[q * per_activation:(q + 1) * per_activation]]
        if case['mode'] == 4:
            if min(a_events) <= max(c_events):
                raise RuntimeError('Separate activation began before the complete output tile was computed')
        else:
            # Fused epilogues consume each warp's own completed accumulator;
            # they need not wait for the other warps' independent output rows.
            for rank in range(4):
                c_rank = compute[rank][q * per_warp:(q + 1) * per_warp]
                a_rank = activation[rank][q * per_activation:(q + 1) * per_activation]
                if min(a_rank) <= max(c_rank):
                    raise RuntimeError('Fused activation began before its warp completed K')
        groups.append(dict(output=q, compute_start=min(c_events), compute_end=max(c_events),
                           activation_start=min(a_events), activation_end=max(a_events),
                           compute_events=c_events, activation_events=a_events))
    for q, group in enumerate(groups):
        later = groups[q + 1] if q + 1 < outputs else None
        group['activation_events_during_next_compute_window'] = (
            sum(later['compute_start'] <= t <= later['compute_end'] for t in group['activation_events']) if later else 0)
        group['same_cycle_activation_and_next_compute'] = (
            len(set(group['activation_events']) & set(later['compute_events'])) if later else 0)
    rows = [{k: v for k, v in group.items() if not k.endswith('_events')} for group in groups]
    summary = dict(mode=case['mode'], output_tiles=outputs, dxa_transfers=transfers,
                   wgmma_compute_events=sum(map(len, compute.values())),
                   activation_events=sum(map(len, activation.values())),
                   activation_events_during_next_compute_window=sum(g['activation_events_during_next_compute_window'] for g in groups),
                   same_cycle_activation_and_next_compute=sum(g['same_cycle_activation_and_next_compute'] for g in groups),
                   rows=rows, trace=case['trace'])
    return summary


def main():
    specs = [(16, 'matrix'), (16, 'depth'), (8, 'depth'), (16, 'trace'), (16, 'repeat')]
    runs = {(w, p): json.loads(result_path(f'persistent_w{w}_{p}_results.json').read_text()) for w, p in specs}
    reference = runs[(16, 'matrix')]
    cases = {}
    for key, run in runs.items():
        if run['status'] != 'complete' or run.get('ordinary_prefetch') != 'cross-output-tile':
            raise RuntimeError('Incomplete or obsolete baseline')
        if run['source_hashes'] != reference['source_hashes'] or not all(c['passed'] for c in run['cases']):
            raise RuntimeError('Source or correctness mismatch')
        expected_config = dict(reference['effective_config'], VX_CFG_NUM_WARPS=str(key[0]))
        if run['effective_config'] != expected_config:
            raise RuntimeError('Unexpected hardware configuration change')
        for c in run['cases']:
            if c['driver'] != 'simx' or min(c['coverage'].values()) <= 0 or c['cta_warps'] != c['mode'] + 2:
                raise RuntimeError('Unexpected test configuration')
            identity = tuple(c[x] for x in ('tiles', 'k', 'mode', 'c_depth', 'seed'))
            if key[1] not in ('trace', 'repeat'):
                cases[(key[0],) + identity] = c
    by_input = {}
    for (w, tiles, k, mode, depth, seed), c in cases.items():
        by_input.setdefault((tiles, k, seed), set()).add(c['output_hash'])
    if any(len(hashes) != 1 for hashes in by_input.values()):
        raise RuntimeError('Output mismatch across execution methods')
    for c in runs[(16, 'trace')]['cases']:
        key = (16,) + tuple(c[x] for x in ('tiles', 'k', 'mode', 'c_depth', 'seed'))
        if c['chain'] != cases[key]['chain']:
            raise RuntimeError('Debug execution changed counters')
    activities = [parse_activity(c) for c in runs[(16, 'trace')]['cases']]
    for activity in activities:
        with (HERE / f"activity_v{activity['mode']}.csv").open('w', newline='') as out:
            writer = csv.DictWriter(out, fieldnames=activity['rows'][0].keys())
            writer.writeheader()
            writer.writerows(activity['rows'])
    matrix_rows = []
    for tiles in (1, 2, 5):
        for k in (16, 64):
            values = [cases[(16, tiles, k, mode, 1, 1)]['chain']['cycles'] for mode in (2, 3, 4)]
            matrix_rows.append([tiles, k] + values + [f'{100 * (values[2] / values[1] - 1):+.2f}%'])
    depth_rows = []
    for k in (16, 64):
        d1 = cases[(16, 5, k, 4, 1, 1)]
        d2 = cases[(16, 5, k, 4, 2, 1)]
        depth_rows.append([k, d1['chain']['cycles'], d1['smem'], d2['chain']['cycles'], d2['smem'],
                           f"{100 * (d2['chain']['cycles'] / d1['chain']['cycles'] - 1):+.2f}%"])
    repeats = []
    for mode, depth in ((2, 1), (3, 1), (4, 1), (4, 2)):
        values = [c['chain']['cycles'] for c in runs[(16, 'repeat')]['cases']
                  if c['mode'] == mode and c['c_depth'] == depth]
        repeats.append([mode, depth, min(values), median(values), max(values)])
    rtl_path = result_path('persistent_w16_rtl_results.json')
    rtl = json.loads(rtl_path.read_text()) if rtl_path.exists() else None
    rtl_cases = rtl.get('cases', []) if rtl else []
    rtl_pairs, rtl_note = rtl_evidence(rtl, reference)
    summary = dict(simx_successful_executions=sum(len(run['cases']) for run in runs.values()),
        rtl_status=rtl['status'] if rtl else 'not-run', rtl_cases=rtl_cases,
        rtl_error=rtl.get('error') if rtl else None, rtl_note=rtl_note, rtl_pairs=rtl_pairs,
        rtl_kernel_sha256=rtl.get('kernel_sha256') if rtl else None,
        matrix=matrix_rows, output_queue_depth=depth_rows, repeats=repeats,
        activities=activities, source_hashes=reference['source_hashes'],
        provenance={f'w{w}_{p}': run['logs'] for (w, p), run in runs.items()},
        limitations=['single persistent CTA only', 'activation uses one SIMT warp',
                     'ordinary baseline prefetches across output tiles',
                     'new kernel layouts: do not directly compare absolute cycles with earlier apps'])
    (HERE / 'analysis.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    with (HERE / 'measurements.csv').open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['hardware_warps', 'phase', 'output_tiles', 'K', 'mode', 'C_depth', 'seed',
                         'cycles', 'instructions', 'reads', 'writes', 'smem_bytes', 'output_hash'])
        for (w, p), run in runs.items():
            for c in run['cases']:
                writer.writerow([w, p] + [c[x] for x in ('tiles', 'k', 'mode', 'c_depth', 'seed')]
                                + [c['chain'][x] for x in ('cycles', 'instructions', 'reads', 'writes')]
                                + [c['smem'], c['output_hash']])

    report = f'''# A three-stage intra-core pipeline for consecutive output tiles

## Results at a glance

The conventional fusion, two-stage and three-stage kernels each use one CTA to process consecutive output tiles. All {summary['simx_successful_executions']} SimX runs passed exact numerical checks on mixed-sign inputs. The three-stage shared-memory output queue supports one or two slots and a final drain. Traces show compute on tile j+1 overlapping activation on tile j.

The current three-stage process is significantly slower compared to the two-stage or conventional integration methods. The main observation is that the processing time for individual activations is quite long. Increasing the depth of the output queue only results in minor improvements. At this stage, only functional and data flow verifications have been completed. No conclusion regarding the three-stage acceleration process has been reached yet.

## 1. Platform and Fair Comparison

- Vortex v3.0 commit `{reference['source_commit']}`, toolchain v3.0.1.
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

{table(['Number of output tiles', 'K', 'Conventional fusion', 'Two-stage', 'Three-stage', 'Three-stage vs Two-stage'], matrix_rows)}

It is not possible to directly compare the absolute cycle with applications that use different binary/scheduling methods from the previous rounds. Here, we mainly compare three organizational methods within the same new application, including filling, emptying, synchronization, and storage costs.

## 5. Output Queue Depth

5 output tiles, 16 hardware warps:

{table(['K', 'depth1 cycles', 'depth1 SMEM bytes', 'depth2 cycles', 'depth2 SMEM bytes', 'depth2 cycle variation'], depth_rows)}

depth2 occupies 8 KiB of shared memory, but the variation in this group's cycles is very small. Therefore, treating deepening the output queue as an effective method to solve the current bottleneck is not feasible.

The key 5-tile, K=64 case is repeated three times, with the following ranges. There may be slight differences in cycles between different seeds/batches, but these minor differences are not considered to be significant.

{table(['Mode: 2 Normal/3 Two-Stage/4 Three-Stage', 'C depth', 'min cycles', 'median cycles', 'max cycles'], repeats)}

## 6. Actual Phase Overlap

Use existing SimX debug events without inserted kernel timestamps. Under the current configuration, each tile output and each warp calculation involves `(K/16)×32` WGMMA operations to process uops; in two-stage calculations, each warp involves 16 FMIN_MAX operations, and in three-stage independent activation, each tile output involves 64 FMIN_MAX operations. Group by the order within each warp, and verify the total number of events.

{table(['mode', 'DXA transfers', 'WGMMA compute events', 'activation FMIN_MAX events', 'activation(j) is an event that occurs within the time window of compute(j+1).', 'Sum of different tick counts in the same cycle as the next tile TCU event'], [[a['mode'], a['dxa_transfers'], a['wgmma_compute_events'], a['activation_events'], a['activation_events_during_next_compute_window'], a['same_cycle_activation_and_next_compute']] for a in activities])}

In the three-stage architecture, the first execution event for each output tile's activation occurs later than all the WGMMA calculations for that tile. In the two-stage fusion epilogue, each warp processes its own K-reduction before processing its output rows, without waiting for the independent output rows of other warps. The three-stage architecture observes overlapping calculations/activations across output tiles. The window overlap count does not equal the hardware utilization rate, and the windows also include memory access and scheduling delays. For details on the output time windows, refer to `activity_v3.csv` and `activity_v4.csv`.

Currently, the activation process involves a step-by-step traversal of 2048 FP32 elements. This process includes operations such as shared memory reading, calculation of fmax, and final storage of results. Its activity range is significantly longer than that of the next tile in the WGMMA hierarchy. Therefore, even if there is any overlap between their activity ranges, the total throughput may still be limited by the capacity of the activation mechanism. The core-level LSU functions, queue management, and register/stack management involved in BAR may also contribute to the overall cost. However, the exact causal relationships between these factors and the total cost have not been fully analyzed yet.

## 7. RTL Small-Scale Inspection

RTL batch status: `{summary['rtl_status']}`. Each case uses one CTA, K=16 and seed 1. Device cycles come from each backend's `CHAIN cycles`. Before ReLU the CPU reference covers positive, negative and zero values. The numerical check compares the post-ReLU output element by element.

{rtl_table(rtl_pairs)}

{rtl_note}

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
'''
    (HERE / 'RESULTS.md').write_text(report, encoding='utf-8')
    print(json.dumps(dict(simx=summary['simx_successful_executions'], rtl=summary['rtl_status'],
                          matrix=matrix_rows, activity=[{k: a[k] for k in ('mode', 'activation_events_during_next_compute_window',
                                       'same_cycle_activation_and_next_compute')} for a in activities]), ensure_ascii=False))


if __name__ == '__main__':
    main()
