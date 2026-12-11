# Evaluating a frozen configuration selector on held-out shapes

All 214 timing SimX numerical checks passed. We froze the historical configuration table and six held-out shapes before selecting configurations and measuring the candidate grid. The new grid results were excluded from this version of the rule.

Across 12 shape/hardware combinations, the rule reached the grid minimum in 6 cases and was within 5% in 10 cases. The geometric mean of the cycle ratio to the optimum was 1.0160. The worst excess was 7.88%.

## 1. Research question

In the previous round, CTA numbers were scanned for each shape individually. Conditions that are better than the conventional fusion/two-stage method were found for a three-stage approach. In this round, we will only use historical points to determine the execution method, activation warp number, and CTA number for new shapes, instead of running a full scan for each new shape.

Continuing to reuse the fixed Vortex v3.0 submission, `7fe19369587c087f902c3e2bc2add612aa910a95`, the toolchain v3.0.1, as well as the same `activation_balance` application/device binary. Configuration details include: 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, LSU pending=16, AMO RS=8, and disabled L2/L3. The complete configuration is consistent with the 8/16 hardware warp setting.

The standard fusion/two-stage architecture requires 4/5 warps, 6 KiB of SMEM. The three-stage A1/U4 and A2/U4 architectures require 6/7 warps, 14 KiB of SMEM. The third-stage C queue has a fixed depth of 1. No changes have been made to the kernel or simulator to adapt to the new test.

## 2. Frozen Rules and Training Data

policy v1 SHA256:`e8958a4000df35b8ce4493d878f4f77975ed4e0295a83e0a9061383f04714d9b`.

Training used four earlier records: the 16-warp activation matrix, the 8-warp capacity sweep, and the 8/16-warp multi-CTA matrices. Filtering gave 92 measurements and 11 anchors of the form `(hardware warps, tile count T, K)`.

The rules are as follows: Uncoverable `policy.json` and `holdout_manifest.json` must be written before the first new shape runs:

1. Only search for anchors in the same hardware warp configuration, with a distance of `abs(log2(T/Ta)) + abs(log2(K/Ka))`. When the distances are the same, select the smaller values of Ta and Ka in order.
2. In each anchor point, candidates whose cycle is within 1% of the fastest value are considered for selection. These candidates are prioritized based on fewer CTA warps, fewer SMEMs, lower cycles, and fewer CTA numbers.
3. Activation warp/CTA count; if the CTA count exceeds the number of tiles for the new shape, it is limited down to a legal 1/2/4/8.

1% is a pre-set threshold for resource trade-offs, not a statistical significance threshold, and it does not equal the measured PPA benefits. The rules do not have M/N or A/B footprint characteristics; their use still requires verification in subsequent versions.

| hardware warps | T | K | Measured Candidates | Selected Configuration | Selected Cycle | Fastest cycle for anchoring points |
| --- | --- | --- | --- | --- | --- | --- |
| 8 | 5 | 64 | 4 | Two-stage, g=1 | 26782 | 26782 |
| 8 | 16 | 64 | 16 | Three-stage A2/U4, g=1 | 80797 | 80797 |
| 8 | 16 | 256 | 16 | Fusion, g=4 | 242342 | 242342 |
| 16 | 1 | 16 | 4 | Fusion, g=1 | 3512 | 3512 |
| 16 | 1 | 64 | 4 | Fusion, g=1 | 6701 | 6701 |
| 16 | 2 | 16 | 4 | Two-stage, g=1 | 5958 | 5958 |
| 16 | 2 | 64 | 4 | Two-stage, g=1 | 11605 | 11605 |
| 16 | 5 | 16 | 4 | Two-stage, g=1 | 12065 | 12065 |
| 16 | 5 | 64 | 4 | Two-stage, g=1 | 26660 | 26660 |
| 16 | 16 | 64 | 16 | Three-stage A1/U4, g=2 | 80423 | 80423 |
| 16 | 16 | 256 | 16 | Two-stage, g=2 | 237088 | 236663 |

The small-shaped anchors have only been measured for g=1 in history, while the large-shaped anchors cover g=1/2/4/8. Therefore, the coverage of anchor candidates is not balanced. The current rules inherit this limitation, and it cannot be considered a fully trained general-purpose cost model.

## 3. Held-out shapes and candidate grid

Six shapes, denoted as `64×128×64`, `256×32×64`, `256×64×128`, `192×128×64`, `384×128×256`, and `320×128×192`, were evaluated under an 8/16 hardware warp configuration.

They include a smaller number of tiles, different M/Ns with the same T/K, and out-of-range extensions for K=128/192, as well as T=20/24. All dimensions are still aligned with the computational tiles. The term “out-of-range” here refers to those that were not included in the version selection table construction, not a generalization on the actual application dataset.

The diagnostic grid is pre-designated in the frozen list: conventional fusion, two-stage, three-stage A1/U4, A2/U4. Each has a scanning range of g=1/2/4/8, and illegal configurations with g>T are filtered out. There are 176 grid measurements in total; its minimum value is referred to as the oracle in this report, representing the fastest value among this limited set of candidates.

Both sets of hardware rule selections are executed first, followed by the start of grid scanning. The selection table and its training records are verified using SHA256 before each batch of runs; grid data does not become part of the rule input. Subsequently, the rule selection, the fastest grid, and the optimization configuration for the conventional fusion are rechecked using a second seed.

## 4. Frozen selector versus the best measured candidate

The lower the cycle, the better; the additional cycle is `Rule Period / Fastest Grid Period - 1`.

| hardware warps | M×N×K | Frozen Rule Configuration | Rule cycles | Fastest configuration for the grid | Fastest cycles | Additional Rules Cycles |
| --- | --- | --- | --- | --- | --- | --- |
| 8 | 64×128×64 | Two-stage, g=1 | 22248 | Two-stage, g=1 | 22248 | +0.00% |
| 8 | 256×32×64 | Two-stage, g=1 | 22056 | Two-stage, g=1 | 22056 | +0.00% |
| 8 | 256×64×128 | Two-stage, g=1 | 77599 | Fusion, g=4 | 72613 | +6.87% |
| 8 | 192×128×64 | Three-stage A2/U4, g=1 | 61301 | Three-stage A2/U4, g=1 | 61301 | +0.00% |
| 8 | 384×128×256 | Fusion, g=4 | 360549 | Fusion, g=4 | 360549 | +0.00% |
| 8 | 320×128×192 | Fusion, g=4 | 234559 | Fusion, g=4 | 234559 | +0.00% |
| 16 | 64×128×64 | Two-stage, g=1 | 22234 | Two-stage, g=2 | 21970 | +1.20% |
| 16 | 256×32×64 | Two-stage, g=1 | 22162 | Two-stage, g=1 | 22162 | +0.00% |
| 16 | 256×64×128 | Two-stage, g=1 | 77566 | Fusion, g=2 | 71899 | +7.88% |
| 16 | 192×128×64 | Three-stage A1/U4, g=2 | 62330 | Three-stage A2/U4, g=1 | 61179 | +1.88% |
| 16 | 384×128×256 | Two-stage, g=2 | 354152 | Three-stage A1/U4, g=2 | 350899 | +0.93% |
| 16 | 320×128×192 | Two-stage, g=2 | 231467 | Three-stage A1/U4, g=2 | 229466 | +0.87% |

## 5. Comparison with conventional fusion using adjusted CTA numbers

The conventional fusion baseline also selects the minimum cycle from the same CTA candidates, without using a fixed and unfavorable number of CTA's as a comparison.

| hardware warps | M×N×K | Rule cycles | Best conventional fusion Configuration | Fusion cycles | Rules vs. Fusion |
| --- | --- | --- | --- | --- | --- |
| 8 | 64×128×64 | 22248 | Fusion, g=2 | 22664 | -1.84% |
| 8 | 256×32×64 | 22056 | Fusion, g=2 | 23020 | -4.19% |
| 8 | 256×64×128 | 77599 | Fusion, g=4 | 72613 | +6.87% |
| 8 | 192×128×64 | 61301 | Fusion, g=2 | 63759 | -3.86% |
| 8 | 384×128×256 | 360549 | Fusion, g=4 | 360549 | +0.00% |
| 8 | 320×128×192 | 234559 | Fusion, g=4 | 234559 | +0.00% |
| 16 | 64×128×64 | 22234 | Fusion, g=2 | 22600 | -1.62% |
| 16 | 256×32×64 | 22162 | Fusion, g=2 | 23509 | -5.73% |
| 16 | 256×64×128 | 77566 | Fusion, g=2 | 71899 | +7.88% |
| 16 | 192×128×64 | 62330 | Fusion, g=2 | 65236 | -4.45% |
| 16 | 384×128×256 | 354152 | Fusion, g=4 | 360552 | -1.78% |
| 16 | 320×128×192 | 231467 | Fusion, g=2 | 234580 | -1.33% |

The following values represent the geometric mean of the cycle times, calculated based on the weight associated with each shape/hardware combination. It isn’t a weighted average over the entire cycle, nor does it represent the overall performance of the benchmark suite.

| hardware warps | Combinatorial Numbers | It's the fastest. | 1% of the time | 5% within | Relatively Optimal Geometric Additional Cycles | Maximum Additional Cycles | Faster than the optimal fusion number | Relative Fusion Geometry Period Variation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 6 | 5 | 5 | 5 | +1.11% | +6.87% | 3 | -0.57% |
| 16 | 6 | 1 | 3 | 5 | +2.09% | +7.88% | 5 | -1.26% |
| all | 12 | 6 | 8 | 10 | +1.60% | +7.88% | 8 | -0.92% |

The rules are selected from the table in the host experiment script, based on the existing kernel entries and CTA numbers. Only the simulation device cycles for a single kernel are counted here. The costs associated with Python table lookups, file reading, or host submission are not included. Additionally, the 176 oracle tuning costs are not considered part of the deployable rules.

## 6. Separating mapping-family and CTA-count penalties

Diagnosis One: The selected execution method and activation warp are maintained, and the optimal g is re-selected only within the test grid. Diagnosis Two: This execution method is still slower than the fastest method across the entire grid, even when the optimal g is selected. These are explanations after testing, and v1 will not be restored.

| hardware warps | M×N×K | Best g for this mapping | CTA selects additional cycles | Choose the execution method for additional cycles. |
| --- | --- | --- | --- | --- |
| 8 | 64×128×64 | Two-stage, g=1 | +0.00% | +0.00% |
| 8 | 256×32×64 | Two-stage, g=1 | +0.00% | +0.00% |
| 8 | 256×64×128 | Two-stage, g=2 | +0.59% | +6.24% |
| 8 | 192×128×64 | Three-stage A2/U4, g=1 | +0.00% | +0.00% |
| 8 | 384×128×256 | Fusion, g=4 | +0.00% | +0.00% |
| 8 | 320×128×192 | Fusion, g=4 | +0.00% | +0.00% |
| 16 | 64×128×64 | Two-stage, g=2 | +1.20% | +0.00% |
| 16 | 256×32×64 | Two-stage, g=1 | +0.00% | +0.00% |
| 16 | 256×64×128 | Two-stage, g=8 | +7.38% | +0.47% |
| 16 | 192×128×64 | Three-stage A1/U4, g=2 | +0.00% | +1.88% |
| 16 | 384×128×256 | Two-stage, g=2 | +0.00% | +0.93% |
| 16 | 320×128×192 | Two-stage, g=2 | +0.00% | +0.87% |

The two ratios satisfy a multiplication relationship: `Rules/Optimum = (Rules/Optimum in the same method) × (Optimum/Optimum in the same method)`. Percentages cannot be directly added together.

`256×64×128` is a major flaw shared by both hardware setups, but the sources of the losses are different: in 8-warp configuration, simply re-selecting g can only improve by approximately 0.59%, and there is also a need to change the execution method. In 16-warp configuration, re-selecting g for the same two-stage organization corresponds to a relative overhead of approximately 7.38%, and this organization is approximately 0.47% away from the fully grid-optimal solution with the optimal g. The same simple rule flaw may require different resource-related corrections.

The three-phase optimization results were also replicated on the non-table-built `192×128×64`: for an 8-warp grid, the optimal three-phase configuration required 61,301 cycles, while the optimal conventional fusion configuration required 63,759 cycles. For a 16-warp grid, these values were 61,179 and 65,236, respectively. The frozen rule selected a slightly slower three-phase configuration of 62,330 cycles for the 16-warp grid, but this still resulted in approximately 4.45% fewer cycles than optimizing the conventional fusion configuration. This supports further research on applicable conditions, but it is not yet sufficient to consider the three-phase configuration as the default solution.

The three combinations with the greatest differences in this group:

- 16 warp slots, 256×64×128: the rule chose Two-stage, g=1, using 7.88% more cycles than the grid optimum. With the family fixed, its CTA-count penalty was 7.38%. At its best CTA count, that family still used 0.47% more cycles than the best grid candidate.
- 8 warp slots, 256×64×128: the rule chose Two-stage, g=1, using 6.87% more cycles than the grid optimum. With the family fixed, its CTA-count penalty was 0.59%. At its best CTA count, that family still used 6.24% more cycles than the best grid candidate.
- 16 warp slots, 192×128×64: the rule chose Three-stage A1/U4, g=2, using 1.88% more cycles than the grid optimum. With the family fixed, its CTA-count penalty was 0.00%. At its best CTA count, that family still used 1.88% more cycles than the best grid candidate.

## 7. Correctness, Repetition, and Boundaries

All outputs are checked for accurate CPU reference values, as well as for compliance with positive/negative/zero coverage requirements and NaN sentinel conditions. Additionally, output hashes with the same shape/seed values must be consistent across different methods and hardware configurations. The selected rules are re-run in the Oracle Grid. Their core cycles, instructions, and overall number of requests remain unchanged. The second seed’s verification is as follows:

| hardware warps | M×N×K | Configuration | seed1 cycles | seed2026 cycles |
| --- | --- | --- | --- | --- |
| 8 | 64×128×64 | Two-stage, g=1 | 22248 | 22248 |
| 8 | 64×128×64 | Fusion, g=2 | 22664 | 22664 |
| 8 | 256×32×64 | Two-stage, g=1 | 22056 | 22056 |
| 8 | 256×32×64 | Fusion, g=2 | 23020 | 23020 |
| 8 | 256×64×128 | Two-stage, g=1 | 77599 | 77599 |
| 8 | 256×64×128 | Fusion, g=4 | 72613 | 72613 |
| 8 | 192×128×64 | Three-stage A2/U4, g=1 | 61301 | 61301 |
| 8 | 192×128×64 | Fusion, g=2 | 63759 | 63759 |
| 8 | 384×128×256 | Fusion, g=4 | 360549 | 360549 |
| 8 | 320×128×192 | Fusion, g=4 | 234559 | 234559 |
| 16 | 64×128×64 | Two-stage, g=1 | 22234 | 22234 |
| 16 | 64×128×64 | Two-stage, g=2 | 21970 | 21970 |
| 16 | 64×128×64 | Fusion, g=2 | 22600 | 22600 |
| 16 | 256×32×64 | Two-stage, g=1 | 22162 | 22162 |
| 16 | 256×32×64 | Fusion, g=2 | 23509 | 23509 |
| 16 | 256×64×128 | Two-stage, g=1 | 77566 | 77566 |
| 16 | 256×64×128 | Fusion, g=2 | 71899 | 71899 |
| 16 | 192×128×64 | Three-stage A1/U4, g=2 | 62330 | 62330 |
| 16 | 192×128×64 | Three-stage A2/U4, g=1 | 61179 | 61179 |
| 16 | 192×128×64 | Fusion, g=2 | 65236 | 65236 |
| 16 | 384×128×256 | Two-stage, g=2 | 354152 | 354152 |
| 16 | 384×128×256 | Three-stage A1/U4, g=2 | 350899 | 350899 |
| 16 | 384×128×256 | Fusion, g=4 | 360552 | 360552 |
| 16 | 320×128×192 | Two-stage, g=2 | 231467 | 231467 |
| 16 | 320×128×192 | Three-stage A1/U4, g=2 | 229466 | 229466 |
| 16 | 320×128×192 | Fusion, g=2 | 234580 | 234580 |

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
