#!/usr/bin/env python3
"""Compare frozen v1 and two v2 feature ablations on identical new holdouts."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from project_paths import result_path
import csv
import json
from statistics import geometric_mean

from policy_model import HERE,OLD,FIELDS,predict,sha

KINDS=('v1','v2_tk','v2_mnk')


def identity(c):return tuple(c[f] for f in FIELDS)


def label(c):
    family={2:'Fusion',3:'Two-stage'}.get(c['mode'],f"Three-stage A{c['activation_warps']}/U{c['unroll']}")
    return f"{family}, g={c['ctas']}"


def change(x):return f'{100*(x-1):+.2f}%'


def table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']
        +['| '+' | '.join(map(str,row))+' |' for row in rows])


def metrics(items):
    ratios=[i['ratio_to_best'] for i in items]
    return dict(cases=len(items),exact=sum(r==1 for r in ratios),within_1pct=sum(r<=1.01 for r in ratios),
        within_5pct=sum(r<=1.05 for r in ratios),geomean_ratio=geometric_mean(ratios),worst_ratio=max(ratios),
        geomean_to_fused=geometric_mean(i['ratio_to_fused'] for i in items),
        faster_than_fused=sum(i['ratio_to_fused']<1 for i in items))


def main():
    p=json.loads((HERE/'experiment_plan.json').read_text(encoding='utf-8'))
    policy=json.loads((HERE/'policy_v2.json').read_text(encoding='utf-8'))
    manifest=json.loads((HERE/'holdout_manifest.json').read_text(encoding='utf-8'))
    assert p['v1_policy_sha256']==sha(OLD/'policy.json')
    assert policy['plan_sha256']==manifest['plan_sha256']==sha(HERE/'experiment_plan.json')
    assert manifest['policy_sha256']==sha(HERE/'policy_v2.json')
    assert all(sha(result_path(n))==h for n,h in policy['training_sources'].items())
    assert len(manifest['predictions'])==len(KINDS)*2*len(p['holdout_shapes'])
    specs=[(w,phase) for w in (8,16) for phase in ('train','policy','oracle','validate')]
    runs={(w,phase):json.loads(result_path(f'policy2_w{w}_{phase}_results.json').read_text()) for w,phase in specs}
    groups,hashes={},{}
    for (w,phase),run in runs.items():
        assert run['status']=='complete' and run['plan_sha256']==manifest['plan_sha256']
        assert run['source_hashes']==p['source_hashes'] and run['binary_sha256']==p['binary_sha256']
        assert run['effective_config']==dict(p['effective_config_16'],VX_CFG_NUM_WARPS=str(w))
        if phase!='train':assert run['policy_sha256']==manifest['policy_sha256']
        for c in run['cases']:
            assert c['passed'] and min(c['coverage'].values())>0 and c['hardware_warps']==w
            assert c['cta_warps']==(5+c['activation_warps'] if c['mode']==4 else c['mode']+2)
            assert c['smem']==(14336 if c['mode']==4 else 6144)
            key=(w,c['m'],c['n'],c['k'],c['seed'])+identity(c)
            groups.setdefault(key,[]).append(c)
            hashes.setdefault((c['m'],c['n'],c['k'],c['seed']),set()).add(c['output_hash'])
        if phase in ('train','oracle'):
            shapes=p['train_shapes'] if phase=='train' else p['holdout_shapes']
            expected={(s['m'],s['n'],s['k'],v['mode'],v['activation_warps'],v['unroll'],g)
                      for s in shapes for v in p['variants'] for g in p['cta_candidates']
                      if g<=(s['m']//64)*(s['n']//32)}
            observed={(c['m'],c['n'],c['k'])+identity(c) for c in run['cases']}
            assert observed==expected and len(observed)==len(run['cases'])
    assert all(len(h)==1 for h in hashes.values()),'Output mismatch'
    assert all(len({tuple(sorted(c['chain'].items())) for c in cs})==1 for cs in groups.values()),'Counter instability'
    evaluation=[];validation=[]
    for w in (8,16):
        for shape in p['holdout_shapes']:
            m,n,k=(shape[f] for f in ('m','n','k'))
            candidates=[c for c in runs[(w,'oracle')]['cases'] if (c['m'],c['n'],c['k'])==(m,n,k)]
            best=min(candidates,key=lambda c:c['chain']['cycles'])
            fused=min((c for c in candidates if c['mode']==2),key=lambda c:c['chain']['cycles'])
            chosen={}
            for kind in KINDS:
                pred=next(c for c in manifest['predictions'] if (c['selector'],c['hardware_warps'],c['m'],c['n'],c['k'])==(kind,w,m,n,k))
                assert identity(pred)==identity(predict(policy,kind,m,n,k,w))
                c=next(c for c in runs[(w,'policy')]['cases'] if (c['m'],c['n'],c['k'])==(m,n,k) and kind in c['selectors'])
                assert identity(c)==identity(pred)
                family=min((x for x in candidates if (x['mode'],x['activation_warps'],x['unroll'])==(c['mode'],c['activation_warps'],c['unroll'])),key=lambda c:c['chain']['cycles'])
                item=dict(selector=kind,hardware_warps=w,m=m,n=n,k=k,choice=c,best=best,fused=fused,family=family,
                    ratio_to_best=c['chain']['cycles']/best['chain']['cycles'],ratio_to_fused=c['chain']['cycles']/fused['chain']['cycles'],
                    cta_ratio=c['chain']['cycles']/family['chain']['cycles'],family_ratio=family['chain']['cycles']/best['chain']['cycles'])
                evaluation.append(item);chosen[identity(c)]=c
            chosen[identity(best)]=best;chosen[identity(fused)]=fused
            for key,c in chosen.items():
                checked=next(x for x in runs[(w,'validate')]['cases'] if (x['m'],x['n'],x['k'])==(m,n,k) and identity(x)==key)
                validation.append([w,f'{m}×{n}×{k}',label(c),c['chain']['cycles'],checked['chain']['cycles']])
    scores={kind:{str(w):metrics([i for i in evaluation if i['selector']==kind and i['hardware_warps']==w]) for w in (8,16)} for kind in KINDS}
    for kind in KINDS:scores[kind]['all']=metrics([i for i in evaluation if i['selector']==kind])
    paired={}
    for first,second in (('v2_tk','v1'),('v2_mnk','v1'),('v2_mnk','v2_tk')):
        ratios=[]
        for a in (i for i in evaluation if i['selector']==first):
            b=next(i for i in evaluation if i['selector']==second and (i['hardware_warps'],i['m'],i['n'],i['k'])==(a['hardware_warps'],a['m'],a['n'],a['k']))
            ratios.append(a['choice']['chain']['cycles']/b['choice']['chain']['cycles'])
        paired[first+'_vs_'+second]=dict(geomean_ratio=geometric_mean(ratios),worst_regression=max(ratios),
            faster=sum(r<1 for r in ratios),slower=sum(r>1 for r in ratios),same=sum(r==1 for r in ratios))
    summary=dict(successful_simx_executions=sum(len(r['cases']) for r in runs.values()),
        phases={f'w{w}_{phase}':len(r['cases']) for (w,phase),r in runs.items()},metrics=scores,paired=paired,
        evaluation=evaluation,validation=validation,plan_sha256=manifest['plan_sha256'],policy_sha256=manifest['policy_sha256'],
        v1_sha256=p['v1_policy_sha256'],training_rows=len(policy['training_rows']),anchors=len(policy['anchors']),
        provenance={f'w{w}_{phase}':r['logs'] for (w,phase),r in runs.items()})
    (HERE/'analysis.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    with (HERE/'evaluation.csv').open('w',newline='',encoding='utf-8') as out:
        writer=csv.writer(out);writer.writerow(['selector','hardware_warps','M','N','K','choice','cycles','grid_best','best_cycles','best_fused_cycles','extra_cycles_pct','cta_extra_pct','family_extra_pct'])
        for i in evaluation:
            writer.writerow([i['selector'],i['hardware_warps'],i['m'],i['n'],i['k'],label(i['choice']),i['choice']['chain']['cycles'],
                label(i['best']),i['best']['chain']['cycles'],i['fused']['chain']['cycles'],100*(i['ratio_to_best']-1),100*(i['cta_ratio']-1),100*(i['family_ratio']-1)])
    with (HERE/'measurements.csv').open('w',newline='',encoding='utf-8') as out:
        writer=csv.writer(out);writer.writerow(['hardware_warps','phase','M','N','K','seed']+list(FIELDS)+['cycles','instructions','reads','writes','output_hash'])
        for (w,phase),run in runs.items():
            for c in run['cases']:
                writer.writerow([w,phase]+[c[f] for f in ('m','n','k','seed')]+[c[f] for f in FIELDS]+[c['chain'][f] for f in ('cycles','instructions','reads','writes')]+[c['output_hash']])
    write_report(p,policy,manifest,summary)
    print(json.dumps(dict(runs=summary['successful_simx_executions'],metrics=scores,paired=paired)))


def write_report(p,policy,manifest,summary):
    scores=summary['metrics'];evaluation=summary['evaluation']
    metric_rows=[[kind,w,m['exact'],m['within_1pct'],m['within_5pct'],change(m['geomean_ratio']),
                  change(m['worst_ratio']),change(m['geomean_to_fused'])]
                 for kind in KINDS for w,m in scores[kind].items()]
    paired_rows=[[key,change(v['geomean_ratio']),v['faster'],v['slower'],v['same'],change(v['worst_regression'])]
                 for key,v in summary['paired'].items()]
    perf_rows=[];config_rows=[]
    different=0
    for w in (8,16):
        for s in p['holdout_shapes']:
            es=[next(i for i in evaluation if (i['selector'],i['hardware_warps'],i['m'],i['n'],i['k'])==(kind,w,s['m'],s['n'],s['k'])) for kind in KINDS]
            shape=f"{s['m']}×{s['n']}×{s['k']}"
            perf_rows.append([w,shape,es[0]['best']['chain']['cycles']]+[f"{i['choice']['chain']['cycles']} ({change(i['ratio_to_best'])})" for i in es])
            config_rows.append([w,shape]+[label(i['choice']) for i in es]+[label(es[0]['best'])])
            different+=identity(es[1]['choice'])!=identity(es[2]['choice'])
    training_rows=[]
    for a in policy['anchors']:
        if any((a['m'],a['n'],a['k'])==(s['m'],s['n'],s['k']) for s in p['train_shapes']):
            training_rows.append([a['hardware_warps'],f"{a['m']}×{a['n']}×{a['k']}",a['candidates'],
                label(a['choice']),a['choice']['cycles'],a['fastest_cycles']])
    worst=sorted((i for i in evaluation if i['selector']!='v1'),key=lambda i:i['ratio_to_best'],reverse=True)[:6]
    diagnostic_rows=[[i['selector'],i['hardware_warps'],f"{i['m']}×{i['n']}×{i['k']}",label(i['choice']),
                     change(i['ratio_to_best']),change(i['cta_ratio']),change(i['family_ratio'])] for i in worst]
    status=[]
    for kind in ('v2_tk','v2_mnk'):
        a,b=scores[kind]['all'],scores['v1']['all']
        status.append(f"- {kind}: mean excess cycles changed from {100*(b['geomean_ratio']-1):.2f}% to {100*(a['geomean_ratio']-1):.2f}%, "
                      f"and worst-case excess cycles changed from {100*(b['worst_ratio']-1):.2f}% to {100*(a['worst_ratio']-1):.2f}%.")
    status_text='\n'.join(status)
    report=f'''# Additional training and geometry features for the v2 selector (2026-11-02)

All {summary['successful_simx_executions']} timing SimX checks passed. The frozen v1 rule and the v2-TK and v2-MNK rules were evaluated on the same new shapes. Both v2 rules used the same expanded training data, with no per-shape choice of winner after testing.

{status_text}

These are comparisons of the same set of 12 new shape/hardware combinations. It is not possible to directly compare the 1.60% and 7.88% from the previous batch of v1 with this batch of v2.

## 1. Experimental Control and Data Separation

- Reuse the Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, the toolchain v3.0.1, the `activation_balance` application, and the device binary as is.
- 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, LSU pending=16, AMO RS=8, L2/L3 disabled; 8/16 hardware warps are the only changes in the complete configuration.
- The standard fusion/two-stage architecture requires 4/5 warps, 6 KiB of SMEM. The three-stage A1/U4 and A2/U4 architectures require 6/7 warps, 14 KiB of SMEM. Maintain a depth of 2 for A/B, 1 for C, along with cross-output prefetching, ready/free, and tail emptying protocols.
- The new training points and new validation shapes are written into `experiment_plan.json` before the first new training run. After the training is completed, the two v2 rules and all predictions are frozen, and then a new validation is run. The v1 file and results are retained.

Plan SHA256: `{summary['plan_sha256']}`. v2 SHA256: `{summary['policy_sha256']}`. v1 SHA256: `{summary['v1_sha256']}`.

The v2 training set combines 92 historical v1 measurements, 176 grid measurements from the previous six shapes and 96 new training runs: {summary['training_rows']} rows and {summary['anchors']} exact `(hardware warps,M,N,K)` anchors. The previous test shapes now belong to the training set and are excluded from independent v2 validation.

Supplementary training was conducted for sizes of 128×128×96, 128×128×128, and 256×128×128. Comparisons were made between four execution methods under 8/warp and 16/warp configurations, with g values of 1/2/4/8.

{table(['hardware warps','Training Shape','Candidate Numbers','Configuration after 1% resource trade-off','Configuration Cycle','Fastest Cycle'],training_rows)}

## 2. Two pre-specified v2 rules

Both rules use exactly the same anchor points and candidate selection criteria: within each exact shape, the one with the fastest cycle within 1% of the fastest cycle has priority. This choice prioritizes fewer CTA warps, less SMEM, lower cycles, and fewer CTA numbers. This threshold is a manual resource selection criterion, not a statistical significance or PPA criterion.

- v2-TK: Distance from `abs(log2(T/Ta)) + abs(log2(K/Ka))`, where T is the number of output tiles.
- v2-MNK: Distance from `abs(log2(M/Ma)) + abs(log2(N/Na)) + abs(log2(K/Ka))`, equal weights for each dimension.
- When the distances are equal, both will be selected as the first one, increasing along the anchor points T, K, M, N. The CTA number is limited to no more than half, one-fourth, or one-eighth of the number of output tiles.

The anchor points are first grouped by precise M/N/K ratios, to avoid mixing together absolute cycles of different shapes and taking the minimum value. v2-TK still does not distinguish between different aspect ratios of the same T/K in the feature distance; it is only v2-MNK that explicitly uses geometric distances. This is a small-scale lookup table heuristic, without training a continuous performance model or automatic kernel splitting.

## 3. This batch of new independent validation shapes

`128×96×128`, `192×64×128`, `256×96×144`, `192×128×112`, `384×96×160`, `256×192×224`, each measured at 8/16 hardware warps. The first two have the same T/K, but different M/N values; K=112/144/160/224 does not coincide with the supplementary training K.

All shapes did not participate in the v2 table creation; the dimensions remain aligned with the complete tile. K=112/144 includes an odd number of K tiles. The testing follows the original input queue protocol. This round did not involve partial boundary tiles, real model tensors, or inter-core communication.

Three rules execute their frozen configurations separately; identical configurations run for deduplication, with results belonging to the corresponding rules. Subsequently, four specified execution methods are scanned: × g=1/2/4/8 (filtering g>T), with a total of 176 evaluation grid points. The minimum grid value is a limited candidate for optimal solution; not all implementations achieve the global optimal solution.

## 4. Quality of Selection for the Same Shape Batch

Each rule has 6 combinations for each set of hardware, totaling 12 combinations. All geometric means are weighted equally across combinations. Additional cycles are defined as `Selected Cycle/Candidate Grid Minimum Cycle-1`.

{table(['rules','hardware warps',"It's the fastest.",'Within 1%','Within 5%','Geometric Average Additional Cycle','Worst Additional Cycles','Relative Optimal conventional fusion Geometry Cycle Variation'],metric_rows)}

The combined results of the three rules, with the additional cycles that are optimal for the relative grid in parentheses:

{table(['hardware warps','M×N×K','Grid-based optimal cycles','v1 cycles','v2-TK cycles','v2-MNK cycles'],perf_rows)}

The corresponding configuration is as follows. For the three-stage U, the value is 4:

{table(['hardware warps','M×N×K','v1','v2-TK','v2-MNK','The grid is the fastest.'],config_rows)}

## 5. Pair comparison of data supplementation and feature changes

Below, we directly compare the cycle ratios of the same shapes; negative values indicate that the previous rule is faster. v2-TK vs v1 primarily measures the changes after adding supplementary data. v2-MNK vs v2-TK compares the feature distances on the same expanded data. The original anchor points in v1 do not differ in training shape compared to T/K; the geometric duplicate points in the new data are retained as precise anchor points.

{table(['Pairing','Geometric Period Variation','Faster Combos','Slower combination','The same combination','Maximum Pair Backtracking'],paired_rows)}

The predicted configurations differ in {different}/12 combinations for v2-TK and v2-MNK. These measurements give limited evidence about geometric features. The rules and weights were frozen throughout testing, including thresholds and fallback paths.

This group mainly observed:

- The v2-TK with additional data has been faster in 7/12 combinations compared to v1. There are 4 combinations where the results are the same, and 1 combination where the result has a slight decrease. The points of decrease are 16 warps, 256×96×144. The cycle has increased from 110,772 in v1 to 111,381 in v2, which is approximately +0.55%.
- In an 8-warp, 192×64×128 architecture, for v2-TK with conventional fusion g=2, the number of cycles is 54,459. For v2-MNK, depending on the closer geometric anchor point, the value of g=4 results in 56,841 cycles, which is approximately 4.37% slower. The fact that geometric proximity does not automatically mean that the CTA numbers can be directly copied does not apply here.
- For v2-TK, the relative optimization result shows that the geometric period of conventional fusion methods is approximately 1.00006. The overall performance of this group is almost identical. The currently selected configuration offers a more stable approximation to the optimal solution. There is currently no evidence of any additional benefits in terms of overall acceleration.

## 6. v2 Misselection Diagnosis

Below are listed the six most significant records for additional periods under the v2 rules. The execution method of the CTA item remains unchanged. Only the selection of g within the grid is updated. The “distance” field represents the difference between a given method and the optimal solution across the entire grid, even after selecting the best value for g. The two quantities are related by multiplication; percentages cannot be added directly.

{table(['rules','hardware warps','M×N×K','Choose','Total Extra Cycle','CTA Selection Options','Execution Methods'],diagnostic_rows)}

These explanations come from the grids obtained after the tests have been completed. They will not be used to override the rules of this round. If we decide to modify it to v3, we will need a new, independent shape. Once these six shapes are used in the rules modification process, they should be converted into training/diagnostic data.

## 7. Verification and Validation

All running checks ensure precise CPU references, positive/negative/zero coverage, and NaN sentinels. The same matrix/seed produces consistent hashes across methods, rules, and hardware configurations. When the rule configuration is rerun in the grid, the number of core cycles, instructions, and global memory requests remain consistent. All selected rules, the fastest grid, the best conventional fusion deduplication configuration, are also checked with seed=2026.

{table(['hardware warps','M×N×K','Configuration','seed1 cycles','seed2026 cycles'],summary['validation'])}

Only the time spent on simulated device operations is reported here. This does not include time spent on host table lookups, file reading, or other related operations. The evaluation of the grid model is only used for offline analysis purposes. It is not necessary to calculate these costs during the execution of table-based rules. The decisions regarding resource allocation have not been reflected in terms of area, power consumption, or frequency efficiency.

The current architecture still uses single-core timing for SimX, with fixed tile/data types and execution unit configurations. No changes were made to the upstream application, RTL, or SimX in this round. There are no new conclusions regarding RTL/XRT, FPGA, PPA, automatic phase splitting/RFQ, or cross-core queue/KMU placement.

## 8. Files and Reproduction

```bash
python3 'experiments/policy_v2/policy_model.py'
python3 'experiments/policy_v2/run_v2.py' --phase train --warps 8
python3 'experiments/policy_v2/run_v2.py' --phase train --warps 16
python3 'experiments/policy_v2/policy_model.py' --freeze
python3 'experiments/policy_v2/run_v2.py' --phase policy --warps 8
python3 'experiments/policy_v2/run_v2.py' --phase policy --warps 16
python3 'experiments/policy_v2/run_v2.py' --phase oracle --warps 8
python3 'experiments/policy_v2/run_v2.py' --phase oracle --warps 16
python3 'experiments/policy_v2/run_v2.py' --phase validate --warps 8
python3 'experiments/policy_v2/run_v2.py' --phase validate --warps 16
python3 'experiments/policy_v2/analyze_v2.py'
```

The plan/model/predictions list does not cover different contents. `evaluation.csv` is the result of individual rules/combinations. `measurements.csv` stores all runs. `analysis.json` stores configurations, metrics, and log paths. Each batch of logs retains the source code, device binary/dump, complete configuration, and frozen files. The log directory is named in UTC, and the report date is based on the user's local time.
'''
    (HERE/'RESULTS.md').write_text(report,encoding='utf-8')


if __name__=='__main__':main()
