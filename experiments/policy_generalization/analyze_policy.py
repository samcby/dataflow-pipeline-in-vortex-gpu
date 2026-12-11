#!/usr/bin/env python3
"""Evaluate the frozen table against diagnostic holdout grids without updating it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import result_path
import csv
import json
from statistics import geometric_mean,median

from freeze_policy import HERE,CONFIG_FIELDS,predict,sha


def name(c):
    stage={2:'Fusion',3:'Two-stage'}.get(c['mode'],f"Three-stage A{c['activation_warps']}/U{c['unroll']}")
    return f"{stage}, g={c['ctas']}"


def table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']
        +['| '+' | '.join(map(str,row))+' |' for row in rows])


def percentage(ratio):
    return f'{100*(ratio-1):+.2f}%'


def config_id(c):
    return tuple(c[f] for f in CONFIG_FIELDS)


def main():
    policy=json.loads((HERE/'policy.json').read_text(encoding='utf-8'))
    manifest=json.loads((HERE/'holdout_manifest.json').read_text(encoding='utf-8'))
    assert sha(HERE/'policy.json')==manifest['policy_sha256']
    assert all(sha(result_path(n))==h for n,h in policy['training_sources'].items())
    specs=[(w,p) for w in (8,16) for p in ('policy','oracle','validate')]
    runs={(w,p):json.loads(result_path(f'policy_w{w}_{p}_results.json').read_text()) for w,p in specs}
    groups,hashes={},{}
    for (w,p),run in runs.items():
        assert run['status']=='complete'
        assert run['policy_sha256']==manifest['policy_sha256'] and run['manifest_sha256']==sha(HERE/'holdout_manifest.json')
        assert run['source_hashes']==policy['source_hashes'] and run['binary_sha256']==policy['binary_sha256']
        assert run['effective_config']==dict(policy['effective_config_16'],VX_CFG_NUM_WARPS=str(w))
        for c in run['cases']:
            assert c['passed'] and min(c['coverage'].values())>0 and c['hardware_warps']==w
            assert c['cta_warps']==(5+c['activation_warps'] if c['mode']==4 else c['mode']+2)
            assert c['smem']==(14336 if c['mode']==4 else 6144)
            key=(w,c['m'],c['n'],c['k'],c['seed'])+config_id(c)
            groups.setdefault(key,[]).append(c)
            hashes.setdefault((c['m'],c['n'],c['k'],c['seed']),set()).add(c['output_hash'])
    assert all(len(h)==1 for h in hashes.values()), 'Output mismatch'
    assert all(len({tuple(sorted(c['chain'].items())) for c in cs})==1 for cs in groups.values()), 'Repeated configuration changed counters'
    evaluation=[]
    validation=[]
    for w in (8,16):
        for shape in manifest['shapes']:
            m,n,k=(shape[f] for f in ('m','n','k'))
            selected=next(c for c in runs[(w,'policy')]['cases'] if (c['m'],c['n'],c['k'])==(m,n,k))
            expected=next(c for c in manifest['predictions'] if (c['hardware_warps'],c['m'],c['n'],c['k'])==(w,m,n,k))
            assert config_id(selected)==config_id(expected)==config_id(predict(policy,m,n,k,w))
            oracle_cases=[c for c in runs[(w,'oracle')]['cases'] if (c['m'],c['n'],c['k'])==(m,n,k)]
            expected_grid={config_id(c) for c in manifest['oracle_candidates'] if c['ctas']<=shape['tiles']}
            assert len(oracle_cases)==len(expected_grid) and {config_id(c) for c in oracle_cases}==expected_grid
            global_best=min(oracle_cases,key=lambda c:c['chain']['cycles'])
            fused=min((c for c in oracle_cases if c['mode']==2),key=lambda c:c['chain']['cycles'])
            two=min((c for c in oracle_cases if c['mode']==3),key=lambda c:c['chain']['cycles'])
            family=min((c for c in oracle_cases if (c['mode'],c['activation_warps'],c['unroll'])==(selected['mode'],selected['activation_warps'],selected['unroll'])),key=lambda c:c['chain']['cycles'])
            cyc=selected['chain']['cycles']
            item=dict(hardware_warps=w,m=m,n=n,k=k,tiles=shape['tiles'],choice=selected,best=global_best,
                fused=fused,two=two,family_best=family,policy_ratio_to_best=cyc/global_best['chain']['cycles'],
                policy_ratio_to_fused=cyc/fused['chain']['cycles'],
                cta_selection_ratio=cyc/family['chain']['cycles'],
                family_selection_ratio=family['chain']['cycles']/global_best['chain']['cycles'])
            evaluation.append(item)
            choices={config_id(c):c for c in (selected,global_best,fused)}
            for identity,c in choices.items():
                repeat=next(x for x in runs[(w,'validate')]['cases'] if (x['m'],x['n'],x['k'])==(m,n,k) and config_id(x)==identity)
                validation.append([w,f'{m}×{n}×{k}',name(c),c['chain']['cycles'],repeat['chain']['cycles']])
    def aggregate(items):
        ratios=[i['policy_ratio_to_best'] for i in items]
        fused=[i['policy_ratio_to_fused'] for i in items]
        return dict(cases=len(items),within_1pct=sum(r<=1.01 for r in ratios),within_5pct=sum(r<=1.05 for r in ratios),
            exact_grid_best=sum(r==1 for r in ratios),faster_than_best_fused=sum(r<1 for r in fused),
            geometric_ratio_to_best=geometric_mean(ratios),median_ratio_to_best=median(ratios),worst_ratio_to_best=max(ratios),
            geometric_ratio_to_best_fused=geometric_mean(fused))
    metrics={str(w):aggregate([i for i in evaluation if i['hardware_warps']==w]) for w in (8,16)}
    metrics['all']=aggregate(evaluation)
    summary=dict(successful_simx_executions=sum(len(r['cases']) for r in runs.values()),
        phases={f'w{w}_{p}':len(r['cases']) for (w,p),r in runs.items()},policy_sha256=manifest['policy_sha256'],
        manifest_sha256=sha(HERE/'holdout_manifest.json'),metrics=metrics,evaluation=evaluation,
        validation=validation,provenance={f'w{w}_{p}':r['logs'] for (w,p),r in runs.items()},
        note='Frozen v1 policy is not changed using holdout grid results; grid best is restricted to declared candidates.')
    (HERE/'analysis.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    with (HERE/'measurements.csv').open('w',newline='') as out:
        writer=csv.writer(out)
        writer.writerow(['hardware_warps','phase','M','N','K','seed']+list(CONFIG_FIELDS)+['cycles','instructions','reads','writes','output_hash'])
        for (w,p),run in runs.items():
            for c in run['cases']:
                writer.writerow([w,p]+[c[f] for f in ('m','n','k','seed')]+[c[f] for f in CONFIG_FIELDS]
                    +[c['chain'][f] for f in ('cycles','instructions','reads','writes')]+[c['output_hash']])
    with (HERE/'evaluation.csv').open('w',newline='') as out:
        fields=['hardware_warps','M','N','K','policy','policy_cycles','grid_best','grid_best_cycles',
                'tuned_fused_cycles','policy_regret_pct','cta_selection_penalty_pct','family_selection_penalty_pct']
        writer=csv.writer(out);writer.writerow(fields)
        for i in evaluation:
            writer.writerow([i['hardware_warps'],i['m'],i['n'],i['k'],name(i['choice']),i['choice']['chain']['cycles'],
                name(i['best']),i['best']['chain']['cycles'],i['fused']['chain']['cycles'],
                100*(i['policy_ratio_to_best']-1),100*(i['cta_selection_ratio']-1),100*(i['family_selection_ratio']-1)])
    write_report(policy,manifest,summary)
    print(json.dumps(dict(runs=summary['successful_simx_executions'],metrics=metrics,
        rows=[[i['hardware_warps'],i['m'],i['n'],i['k'],name(i['choice']),i['choice']['chain']['cycles'],name(i['best']),
               i['best']['chain']['cycles'],percentage(i['policy_ratio_to_best'])] for i in evaluation]),ensure_ascii=True))


def write_report(policy,manifest,summary):
    evaluation=summary['evaluation']
    metrics=summary['metrics']
    anchors=[[a['hardware_warps'],a['tiles'],a['k'],a['candidates'],name(a['choice']),
              a['choice']['cycles'],a['fastest_cycles']] for a in policy['anchors']]
    rows=[[i['hardware_warps'],f"{i['m']}×{i['n']}×{i['k']}",name(i['choice']),i['choice']['chain']['cycles'],
           name(i['best']),i['best']['chain']['cycles'],percentage(i['policy_ratio_to_best'])] for i in evaluation]
    fused_rows=[[i['hardware_warps'],f"{i['m']}×{i['n']}×{i['k']}",i['choice']['chain']['cycles'],
                 name(i['fused']),i['fused']['chain']['cycles'],percentage(i['policy_ratio_to_fused'])] for i in evaluation]
    metric_rows=[[w,m['cases'],m['exact_grid_best'],m['within_1pct'],m['within_5pct'],
                  percentage(m['geometric_ratio_to_best']),percentage(m['worst_ratio_to_best']),
                  m['faster_than_best_fused'],percentage(m['geometric_ratio_to_best_fused'])]
                 for w,m in metrics.items()]
    diagnostics=[[i['hardware_warps'],f"{i['m']}×{i['n']}×{i['k']}",name(i['family_best']),
                  percentage(i['cta_selection_ratio']),percentage(i['family_selection_ratio'])] for i in evaluation]
    worst=sorted(evaluation,key=lambda i:i['policy_ratio_to_best'],reverse=True)[:3]
    observations='\n'.join(f"- {i['hardware_warps']} warp slots, {i['m']}×{i['n']}×{i['k']}: the rule chose {name(i['choice'])}, "
        f"using {100*(i['policy_ratio_to_best']-1):.2f}% more cycles than the grid optimum. "
        f"With the family fixed, its CTA-count penalty was {100*(i['cta_selection_ratio']-1):.2f}%. "
        f"At its best CTA count, that family still used {100*(i['family_selection_ratio']-1):.2f}% more cycles than the best grid candidate."
        for i in worst)
    report=f'''# Evaluating a frozen configuration selector on held-out shapes

All {summary['successful_simx_executions']} timing SimX numerical checks passed. We froze the historical configuration table and six held-out shapes before selecting configurations and measuring the candidate grid. The new grid results were excluded from this version of the rule.

Across 12 shape/hardware combinations, the rule reached the grid minimum in {metrics['all']['exact_grid_best']} cases and was within 5% in {metrics['all']['within_5pct']} cases. The geometric mean of the cycle ratio to the optimum was {metrics['all']['geometric_ratio_to_best']:.4f}. The worst excess was {100*(metrics['all']['worst_ratio_to_best']-1):.2f}%.

## 1. Research question

In the previous round, CTA numbers were scanned for each shape individually. Conditions that are better than the conventional fusion/two-stage method were found for a three-stage approach. In this round, we will only use historical points to determine the execution method, activation warp number, and CTA number for new shapes, instead of running a full scan for each new shape.

Continuing to reuse the fixed Vortex v3.0 submission, `7fe19369587c087f902c3e2bc2add612aa910a95`, the toolchain v3.0.1, as well as the same `activation_balance` application/device binary. Configuration details include: 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, LSU pending=16, AMO RS=8, and disabled L2/L3. The complete configuration is consistent with the 8/16 hardware warp setting.

The standard fusion/two-stage architecture requires 4/5 warps, 6 KiB of SMEM. The three-stage A1/U4 and A2/U4 architectures require 6/7 warps, 14 KiB of SMEM. The third-stage C queue has a fixed depth of 1. No changes have been made to the kernel or simulator to adapt to the new test.

## 2. Frozen Rules and Training Data

policy v1 SHA256:`{summary['policy_sha256']}`.

Training used four earlier records: the 16-warp activation matrix, the 8-warp capacity sweep, and the 8/16-warp multi-CTA matrices. Filtering gave {len(policy['training_rows'])} measurements and {len(policy['anchors'])} anchors of the form `(hardware warps, tile count T, K)`.

The rules are as follows: Uncoverable `policy.json` and `holdout_manifest.json` must be written before the first new shape runs:

1. Only search for anchors in the same hardware warp configuration, with a distance of `abs(log2(T/Ta)) + abs(log2(K/Ka))`. When the distances are the same, select the smaller values of Ta and Ka in order.
2. In each anchor point, candidates whose cycle is within 1% of the fastest value are considered for selection. These candidates are prioritized based on fewer CTA warps, fewer SMEMs, lower cycles, and fewer CTA numbers.
3. Activation warp/CTA count; if the CTA count exceeds the number of tiles for the new shape, it is limited down to a legal 1/2/4/8.

1% is a pre-set threshold for resource trade-offs, not a statistical significance threshold, and it does not equal the measured PPA benefits. The rules do not have M/N or A/B footprint characteristics; their use still requires verification in subsequent versions.

{table(['hardware warps','T','K','Measured Candidates','Selected Configuration','Selected Cycle','Fastest cycle for anchoring points'],anchors)}

The small-shaped anchors have only been measured for g=1 in history, while the large-shaped anchors cover g=1/2/4/8. Therefore, the coverage of anchor candidates is not balanced. The current rules inherit this limitation, and it cannot be considered a fully trained general-purpose cost model.

## 3. Held-out shapes and candidate grid

Six shapes, denoted as `64×128×64`, `256×32×64`, `256×64×128`, `192×128×64`, `384×128×256`, and `320×128×192`, were evaluated under an 8/16 hardware warp configuration.

They include a smaller number of tiles, different M/Ns with the same T/K, and out-of-range extensions for K=128/192, as well as T=20/24. All dimensions are still aligned with the computational tiles. The term “out-of-range” here refers to those that were not included in the version selection table construction, not a generalization on the actual application dataset.

The diagnostic grid is pre-designated in the frozen list: conventional fusion, two-stage, three-stage A1/U4, A2/U4. Each has a scanning range of g=1/2/4/8, and illegal configurations with g>T are filtered out. There are 176 grid measurements in total; its minimum value is referred to as the oracle in this report, representing the fastest value among this limited set of candidates.

Both sets of hardware rule selections are executed first, followed by the start of grid scanning. The selection table and its training records are verified using SHA256 before each batch of runs; grid data does not become part of the rule input. Subsequently, the rule selection, the fastest grid, and the optimization configuration for the conventional fusion are rechecked using a second seed.

## 4. Frozen selector versus the best measured candidate

The lower the cycle, the better; the additional cycle is `Rule Period / Fastest Grid Period - 1`.

{table(['hardware warps','M×N×K','Frozen Rule Configuration','Rule cycles','Fastest configuration for the grid','Fastest cycles','Additional Rules Cycles'],rows)}

## 5. Comparison with conventional fusion using adjusted CTA numbers

The conventional fusion baseline also selects the minimum cycle from the same CTA candidates, without using a fixed and unfavorable number of CTA's as a comparison.

{table(['hardware warps','M×N×K','Rule cycles','Best conventional fusion Configuration','Fusion cycles','Rules vs. Fusion'],fused_rows)}

The following values represent the geometric mean of the cycle times, calculated based on the weight associated with each shape/hardware combination. It isn’t a weighted average over the entire cycle, nor does it represent the overall performance of the benchmark suite.

{table(['hardware warps','Combinatorial Numbers',"It's the fastest.",'1% of the time','5% within','Relatively Optimal Geometric Additional Cycles','Maximum Additional Cycles','Faster than the optimal fusion number','Relative Fusion Geometry Period Variation'],metric_rows)}

The rules are selected from the table in the host experiment script, based on the existing kernel entries and CTA numbers. Only the simulation device cycles for a single kernel are counted here. The costs associated with Python table lookups, file reading, or host submission are not included. Additionally, the 176 oracle tuning costs are not considered part of the deployable rules.

## 6. Separating mapping-family and CTA-count penalties

Diagnosis One: The selected execution method and activation warp are maintained, and the optimal g is re-selected only within the test grid. Diagnosis Two: This execution method is still slower than the fastest method across the entire grid, even when the optimal g is selected. These are explanations after testing, and v1 will not be restored.

{table(['hardware warps','M×N×K','Best g for this mapping','CTA selects additional cycles','Choose the execution method for additional cycles.'],diagnostics)}

The two ratios satisfy a multiplication relationship: `Rules/Optimum = (Rules/Optimum in the same method) × (Optimum/Optimum in the same method)`. Percentages cannot be directly added together.

`256×64×128` is a major flaw shared by both hardware setups, but the sources of the losses are different: in 8-warp configuration, simply re-selecting g can only improve by approximately 0.59%, and there is also a need to change the execution method. In 16-warp configuration, re-selecting g for the same two-stage organization corresponds to a relative overhead of approximately 7.38%, and this organization is approximately 0.47% away from the fully grid-optimal solution with the optimal g. The same simple rule flaw may require different resource-related corrections.

The three-phase optimization results were also replicated on the non-table-built `192×128×64`: for an 8-warp grid, the optimal three-phase configuration required 61,301 cycles, while the optimal conventional fusion configuration required 63,759 cycles. For a 16-warp grid, these values were 61,179 and 65,236, respectively. The frozen rule selected a slightly slower three-phase configuration of 62,330 cycles for the 16-warp grid, but this still resulted in approximately 4.45% fewer cycles than optimizing the conventional fusion configuration. This supports further research on applicable conditions, but it is not yet sufficient to consider the three-phase configuration as the default solution.

The three combinations with the greatest differences in this group:

{observations}

## 7. Correctness, Repetition, and Boundaries

All outputs are checked for accurate CPU reference values, as well as for compliance with positive/negative/zero coverage requirements and NaN sentinel conditions. Additionally, output hashes with the same shape/seed values must be consistent across different methods and hardware configurations. The selected rules are re-run in the Oracle Grid. Their core cycles, instructions, and overall number of requests remain unchanged. The second seed’s verification is as follows:

{table(['hardware warps','M×N×K','Configuration','seed1 cycles','seed2026 cycles'],summary['validation'])}

The current rules are still a very small-scale historical lookup-based heuristic. Limited grids, anchor point distributions, fixed tile/data types, no partial boundary tiles, single-core configurations, and two specific warp configurations all limit the conclusions that can be drawn. The global request count includes instructions/data/stacks, and energy consumption cannot be directly converted from this count.

The next version can fill in training candidates or add cost features for the identified gaps, and then select a new validation shape. If these six shapes are used to modify the rules, they should no longer be used as an independent test set for the same new version. The current v1 remains frozen.

This round of experiments did not include any new CTA trace, RTL/XRT, FPGA, or PPA verifications. It also did not implement WASP automatic phase splitting, RFQ, or cross-core queue/KMU placement.

## 8. Files and Reproduction

```bash
python3 'experiments/policy_generalization/freeze_policy.py'
python3 'experiments/policy_generalization/run_policy.py' --phase policy --warps 8
python3 'experiments/policy_generalization/run_policy.py' --phase policy --warps 16
python3 'experiments/policy_generalization/run_policy.py' --phase oracle --warps 8
python3 'experiments/policy_generalization/run_policy.py' --phase oracle --warps 16
python3 'experiments/policy_generalization/run_policy.py' --phase validate --warps 8
python3 'experiments/policy_generalization/run_policy.py' --phase validate --warps 16
python3 'experiments/policy_generalization/analyze_policy.py'
```

`policy.json` and `holdout_manifest.json` are frozen contents; the freeze script refuses to overwrite different versions. `evaluation.csv` is the quality of selection for each combination. `measurements.csv` refers to all runs. `analysis.json` stores the summary and log paths. Each batch of logs retains the source code, device binary/dump, complete and valid configuration, policies, and test lists.
'''
    (HERE/'RESULTS.md').write_text(report,encoding='utf-8')


if __name__=='__main__':
    main()
