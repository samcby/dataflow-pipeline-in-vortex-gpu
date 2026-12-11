#!/usr/bin/env python3
"""Validate chain counter accounting and summarize the signed-input experiments."""

import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import result_path

HERE = Path(__file__).resolve().parent


def main():
    runs = {phase: json.loads(result_path(f'relu_{phase}_results.json').read_text())
            for phase in ('matrix', 'activation', 'validation')}
    cases = {}
    launches = 0
    for phase, run in runs.items():
        if run['status'] != 'complete' or run.get('counter_semantics') != 'core-delta_uncore-per-launch_v2':
            raise RuntimeError('Incomplete or obsolete counter accounting: ' + phase)
        if run['source_hashes'] != runs['matrix']['source_hashes']:
            raise RuntimeError('Comparisons require the same device application sources')
        for case in run['cases']:
            if not case['passed'] or min(case['coverage'].values()) <= 0:
                raise RuntimeError('Missing correctness or activation coverage')
            for metric in ('cycles', 'instructions', 'reads', 'writes'):
                if sum(stage[metric] for stage in case['stages']) != case['chain'][metric]:
                    raise RuntimeError('Incorrect stage aggregation')
            for metric in ('cycles', 'instructions'):
                if case['chain'][metric] != case['snapshots'][-1]['cumulative_' + metric]:
                    raise RuntimeError('Core counter was double counted')
            key = tuple(case[x] for x in ('m', 'n', 'k', 'seed', 'mode', 'activation_stride'))
            if key in cases:
                raise RuntimeError('Duplicate case')
            cases[key] = case
            launches += case['chain']['launches']

    groups = sorted({key[:4] for key in cases})
    for group in groups:
        relu_cases = [cases[group + tail] for tail in ((1, 0), (1, 1), (2, 0), (3, 0))]
        if len({case['output_hash'] for case in relu_cases}) != 1:
            raise RuntimeError('ReLU outputs differ across execution methods')

    def case(m, n, k, mode, stride=0, seed=1):
        return cases[(m, n, k, seed, mode, stride)]

    def delta(a, b):
        return 100 * (a / b - 1)

    def table(headers, rows):
        return '\n'.join(['| ' + ' | '.join(headers) + ' |',
            '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
            ['| ' + ' | '.join(str(x) for x in row) + ' |' for row in rows])

    shapes = [(64, 32, k) for k in (16, 48, 64, 256)] + [(128, 128, k) for k in (64, 256)]
    performance, traffic, activation = [], [], []
    for m, n, k in shapes:
        raw = case(m, n, k, 0)
        separate = case(m, n, k, 1)
        tuned = case(m, n, k, 1, 1)
        fused = case(m, n, k, 2)
        pc = case(m, n, k, 3)
        performance.append([f'{m}×{n}×{k}', separate['chain']['cycles'], tuned['chain']['cycles'],
            fused['chain']['cycles'], pc['chain']['cycles'],
            f"{delta(fused['chain']['cycles'], tuned['chain']['cycles']):+.2f}%",
            f"{delta(pc['chain']['cycles'], fused['chain']['cycles']):+.2f}%"])
        traffic.append([f'{m}×{n}×{k}', tuned['chain']['reads'], tuned['chain']['writes'],
            fused['chain']['reads'], fused['chain']['writes'],
            pc['chain']['reads'], pc['chain']['writes'], 2 * m * n * 4])
        activation.append([f'{m}×{n}×{k}', raw['chain']['cycles'],
            fused['chain']['cycles'] - raw['chain']['cycles'],
            fused['chain']['instructions'] - raw['chain']['instructions'],
            separate['stages'][1]['cycles'], tuned['stages'][1]['cycles']])

    summary = dict(successful_host_runs=len(cases), successful_kernel_launches=launches,
        input_groups=len(groups), performance=performance, memory_requests=traffic,
        activation_costs=activation, provenance={p: r['logs'] for p, r in runs.items()},
        effective_config=runs['matrix']['effective_config'], source_hashes=runs['matrix']['source_hashes'],
        metric='cumulative core cycle/instruction deltas, plus per-launch uncore memory counts',
        limitations=['cache state resets on each SimX launch', 'host scheduling gaps excluded',
                     'exact dyadic finite inputs, not arbitrary real-valued numerical stress',
                     'activation fused in compute warps; no separate activation warp yet'])
    (HERE / 'analysis.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    with (HERE / 'measurements.csv').open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['M', 'N', 'K', 'seed', 'mode', 'activation_stride', 'launches',
                         'cycles', 'instructions', 'dram_read_requests', 'dram_write_requests',
                         'positive', 'negative', 'zero', 'output_hash'])
        for key in sorted(cases):
            c = cases[key]
            writer.writerow(list(key) + [c['chain'][x] for x in ('launches', 'cycles', 'instructions', 'reads', 'writes')]
                            + [c['coverage'][x] for x in ('positive', 'negative', 'zero')] + [c['output_hash']])

    report = f'''# GEMM followed by ReLU: separate kernels and fusion

## Scope and findings

This round of experiments focuses on the GEMM→ReLU process under both positive and negative mixed inputs. It compares the fusion version with independent ReLU and conventional fusion after the standard double-buffer GEMM, as well as the version with independent loader/compute. Additionally, grid-stride ReLU is introduced to reduce the CTA management overhead of independent activations.

All **{len(cases)} host runs and {launches} kernel launches passed**. Conventional fusion beat separate execution with grid-stride ReLU in all six primary configurations. Producer–consumer (PC) fusion used about 8.77% fewer cycles than conventional fusion on a single CTA at 64×32×256. A second input seed reproduced the cycle count. PC fusion was slower in the remaining primary configurations, illustrating the dependence on workload and CTA resources.

## 1. Hardware configuration and implementation

- Vortex v3.0 commit `{runs['matrix']['source_commit']}`, toolchain v3.0.1, standard timing SimX.
- 1 core, 8 hardware warps, 32 lanes/warp, issue width=4, 4 TCU blocks, 64 KiB LMEM; L2/L3 disabled. The hardware configuration follows the previous batch.
- The new application uses `tests/regression/gemm_relu`, leveraging the existing `build32-pipeline`; the old application and the original baseline remain unchanged. The RTL/SimX implementations are not modified.
- The same device module contains `gemm_base`, `gemm_pc`, `relu_k`, and `relu_grid_stride`. Each execution method uses the same binary, the same input, and the same buffer allocation order.
- The ordinary GEMM has 4 warps per CTA, with a PC of 4 compute + 1 loader. Both use two sets of A/B shared memory buffers. The PC follows the bitwise indexing and ready/free emptying protocols used in the previous validated batch.
- `mode=0` represents the non-activated GEMM control; `mode=1` represents the separate execution; `mode=2` represents the conventional fusion; `mode=3` represents the PC plus activated fusion. Both conventional fusion and PC fusion perform fmax on the accumulator after completing the entire K reduction, and then store the final result. This batch does not have an independent activation warp.
- The independent ReLU operation is performed out-of-place, from C→Y. With 128 threads per CTA, the default version has one element per thread. The grid-stride version limits it to two CTA, but all elements are covered through loops.

## 2. Correctness checks using mixed-sign inputs

The A/B elements are taken from `[-16,16]/16`, while the zero rows and columns are fixed. The input can be precisely represented in FP16, and the summation of products with K≤256 can also be precisely represented in FP32. The CPU uses integer dot products divided by 256 to obtain the reference value. Therefore, all outputs are compared using precise numerical comparisons, without the need to relax the floating-point tolerance. Positive and negative zeros are treated as equal in value.

Each case includes positive output, negative output, and zero output. Separate versions are downloaded additionally to verify the intermediate C, ensuring that GEMM itself is correct; the fused version checks the final ReLU output. The output hashes of all ReLU versions are completely consistent under the same shape/seed. A NaN sentinel is set as a pre-set value; elements that are not written back will trigger a check failure.

The M×N×K architecture covers resolutions of 64×32×16/48/64/256, 128×128×64/256. For 64×32×48, 64×32×256, and 128×128×64, a seed of 2026 is added, with a main seed of 1.

## 3. Measurement windows for core and uncore counters

Source code confirmation: The MPM counters in `sim/simx/core.cpp` are accumulated across launches; the global memory statistics in `sim/simx/processor.cpp` are cleared at each run/reset. The cache tags are also cleared during launch reset. The start/end_ns for event profiling are derived from the host clock.

Therefore, after each kernel is completed, the core cycle/instructions and global memory read/write requests are read first, and then the next kernel is started:

- The core count in the first stage starts at 0. In the second stage, the core count is calculated by subtracting the value of the previous snapshot from the value of the current snapshot.
- The number of memory requests is added together for each launch.
- The entire chain core cycle must equal the last cumulative snapshot of the core; the analysis script checks this invariant for each core individually.

The report presented here is for **Sum of simulation device execution cycles**. It includes the startup and cleanup of each kernel, but does not include the host submission intervals. The cache states of the kernels are not retained across launches, so these results cannot be directly used as the end-to-end latency of the warm-cache on the actual GPU.

In the initial statistics, the cumulative core snapshots were directly added together, with repeated calculations using GEMM. After discovery, the corrections were made according to the source code semantics, and all formal comparisons were re-performed. `counter_semantics=core-delta_uncore-per-launch_v2` is the final record identifier. The old smoke and the first matrix logs were only used for debugging purposes and were not included in the table below.

## 4. Device Cycle Comparison

The primary seed value in the table is 1. The lower the cycle, the better. The last two columns represent periodic changes; negative values indicate improvement.

{table(['M×N×K', 'Separate ReLU', 'Separate grid-stride', 'Conventional fusion', 'PC fusion', 'conventional fusion vs. Optimized Separation', 'PC vs. conventional fusion'], performance)}

The 64×32×256 CTA has an average fusion time of 20,825 cycles, with a PC of 18,999. The second seed also results in 20,825/18,999 cycles. This case involves longer K cycles, allowing for overlapping loading and computation. There is no chance of the second CTA's concurrency being occupied by an additional loader. This is consistent with observations, and independent causal decomposition has not yet been completed.

The 128×128 corresponds to 8 CTA's. The 5-warp CTA of the PC has a maximum warp capacity of 1 CTA on the current 8-warp cores, while a regular 4-warp CTA has a capacity of 2 CTA's. The PC still lags behind with multiple CTA's, which is consistent with the previous round of resource comparisons.

## 5. Activation overhead and conventional fusion

{table(['M×N×K', 'Pure GEMM cycles', 'Newly added cycles in fusion', 'New Fusion Instructions', 'Independent ReLU cycles', 'grid-stride ReLU cycles'], activation)}

In a single CTA, conventional fusion performs an additional 64 warp instructions. In an 8-CTA configuration, this increases to 512 warp instructions, meaning that each of the 16 accumulator elements of each computational warp is executed once, with fmax being applied. Independent ReLU operations require an additional round of scheduling, load/store, and kernel/CTA management. The grid-stride approach significantly reduces these management costs, but it is still necessary to read intermediate matrices and write the final output.

Here, pure GEMM operations and conventional fusion operations produce results that are written to the same final output address. When executing the instructions separately, write C first, then Y. The additional buffer address may affect the memory access timing; All methods allocate C/Y resources proportionally. No adjustments are made to the layout to account for the reduction in the number of buffers required during the fusion process.

## 6. Memory Traffic

The numbers represent the number of requests to the SimX global memory counter, including instructions, stack, and data requests. The total difference should not be directly interpreted as intermediate tensor bytes, nor should it be used to calculate energy consumption.

{table(['M×N×K', 'Optimized Separate Read', 'Optimized Separation Write', 'conventional fusion', 'conventional fusion', 'PC read', 'PC write', 'Eliminated Logic C Write+Read Bytes'], traffic)}

The fusion eliminates the need for single writes and reads of the entire intermediate C: 16 KiB for 64×32, and 128 KiB for 128×128. The actual physical requests are also affected by cache, code, and stack access.

In a 128×128×64 configuration, the read and write requests for the PC are fewer than those in a conventional fusion, but the cycle is longer. Data transfer, computational overlap, and CTA concurrency need to be evaluated together.

## 7. Questions for follow-up experiments

Priority research on warp resource allocation: Maintain the issue width, TCU/FPU/LSU quantities, and LMEM unchanged. Compare the changes in both execution methods under 8/16 hardware warp configurations. Check whether the differences due to multiple CTAs converge. This experiment requires the separate construction and reconfirmation of all valid configurations; it has not yet been executed.

The independent activation warp is not currently considered a source of benefit: the current ReLU is very lightweight, and conventional fusion is already cost-effective. If a true activation phase is added in the future, the transfer costs should be clearly measured. A heavier operator chain, such as GEMM→activation→GEMM, might provide more hidden opportunities for optimization. Cross-core/L2 and RTL parity remain to be addressed in the future.

## 8. Files and Reproduction

```bash
python3 'experiments/gemm_relu/run_relu.py' --phase matrix
python3 'experiments/gemm_relu/run_relu.py' --phase activation
python3 'experiments/gemm_relu/run_relu.py' --phase validation
python3 'experiments/gemm_relu/analyze_relu.py'
```

The source code images are located in this directory: `gemm_relu/`. `analysis.json` contains the log paths and summaries. `measurements.csv` stores the data for each individual case. The official batch log directories are as follows:

{chr(10).join('- [`' + Path(run['logs']).name + '`](../../archive/logs/gemm_relu/' + Path(run['logs']).name + '/)' for run in runs.values())}

This round of experiments is conducted at the kernel software/run-time API layer; the validation scope is SimX. It is not claimed to have been validated through RTL, XRT, FPGA, or PPA methods.
'''
    (HERE / 'RESULTS.md').write_text(report, encoding='utf-8')
    print(json.dumps(dict(host_runs=len(cases), kernel_launches=launches, performance=performance), ensure_ascii=False))


if __name__ == '__main__':
    main()
