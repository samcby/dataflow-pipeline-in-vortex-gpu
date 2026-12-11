# Additional training and geometry features for the v2 selector (2026-11-02)

All 323 timing SimX checks passed. The frozen v1 rule and the v2-TK and v2-MNK rules were evaluated on the same new shapes. Both v2 rules used the same expanded training data, with no per-shape choice of winner after testing.

- v2_tk: mean excess cycles changed from 3.03% to 0.94%, and worst-case excess cycles changed from 7.77% to 2.73%.
- v2_mnk: mean excess cycles changed from 3.03% to 1.30%, and worst-case excess cycles changed from 7.77% to 4.37%.

These are comparisons of the same set of 12 new shape/hardware combinations. It is not possible to directly compare the 1.60% and 7.88% from the previous batch of v1 with this batch of v2.

## 1. Experimental Control and Data Separation

- Reuse the Vortex v3.0 commit `7fe19369587c087f902c3e2bc2add612aa910a95`, the toolchain v3.0.1, the `activation_balance` application, and the device binary as is.
- 1 core, 32 lanes, issue width=4, 4 TCU blocks, 1 block each for ALU/LSU/FPU, 64 KiB LMEM, LSU pending=16, AMO RS=8, L2/L3 disabled; 8/16 hardware warps are the only changes in the complete configuration.
- The standard fusion/two-stage architecture requires 4/5 warps, 6 KiB of SMEM. The three-stage A1/U4 and A2/U4 architectures require 6/7 warps, 14 KiB of SMEM. Maintain a depth of 2 for A/B, 1 for C, along with cross-output prefetching, ready/free, and tail emptying protocols.
- The new training points and new validation shapes are written into `experiment_plan.json` before the first new training run. After the training is completed, the two v2 rules and all predictions are frozen, and then a new validation is run. The v1 file and results are retained.

Plan SHA256: `d1e159010da6701f2166a882b9118d17bd67e8689ea8a71e269c445d8ac494fd`. v2 SHA256: `9ae4a5e4fdb3972572bf2d7896c8f5f54e53fb95810068b82b4493133e037314`. v1 SHA256: `e8958a4000df35b8ce4493d878f4f77975ed4e0295a83e0a9061383f04714d9b`.

The v2 training set combines 92 historical v1 measurements, 176 grid measurements from the previous six shapes and 96 new training runs: 364 rows and 29 exact `(hardware warps,M,N,K)` anchors. The previous test shapes now belong to the training set and are excluded from independent v2 validation.

Supplementary training was conducted for sizes of 128×128×96, 128×128×128, and 256×128×128. Comparisons were made between four execution methods under 8/warp and 16/warp configurations, with g values of 1/2/4/8.

| hardware warps | Training Shape | Candidate Numbers | Configuration after 1% resource trade-off | Configuration Cycle | Fastest Cycle |
| --- | --- | --- | --- | --- | --- |
| 8 | 128×128×96 | 16 | Two-stage, g=1 | 58222 | 58222 |
| 8 | 128×128×128 | 16 | Fusion, g=2 | 69747 | 69747 |
| 8 | 256×128×128 | 16 | Fusion, g=2 | 136165 | 136165 |
| 16 | 128×128×96 | 16 | Two-stage, g=1 | 57925 | 57792 |
| 16 | 128×128×128 | 16 | Fusion, g=2 | 69983 | 69327 |
| 16 | 256×128×128 | 16 | Fusion, g=2 | 136777 | 135740 |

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

| rules | hardware warps | It's the fastest. | Within 1% | Within 5% | Geometric Average Additional Cycle | Worst Additional Cycles | Relative Optimal conventional fusion Geometry Cycle Variation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | 8 | 0 | 1 | 5 | +2.81% | +6.77% | +2.81% |
| v1 | 16 | 0 | 2 | 4 | +3.25% | +7.77% | +1.34% |
| v1 | all | 0 | 3 | 9 | +3.03% | +7.77% | +2.07% |
| v2_tk | 8 | 4 | 5 | 6 | +0.37% | +1.58% | +0.37% |
| v2_tk | 16 | 1 | 2 | 6 | +1.52% | +2.73% | -0.36% |
| v2_tk | all | 5 | 7 | 12 | +0.94% | +2.73% | +0.01% |
| v2_mnk | 8 | 3 | 4 | 6 | +1.09% | +4.37% | +1.09% |
| v2_mnk | 16 | 1 | 2 | 6 | +1.52% | +2.73% | -0.36% |
| v2_mnk | all | 4 | 6 | 12 | +1.30% | +4.37% | +0.36% |

The combined results of the three rules, with the additional cycles that are optimal for the relative grid in parentheses:

| hardware warps | M×N×K | Grid-based optimal cycles | v1 cycles | v2-TK cycles | v2-MNK cycles |
| --- | --- | --- | --- | --- | --- |
| 8 | 128×96×128 | 52925 | 56507 (+6.77%) | 52925 (+0.00%) | 52925 (+0.00%) |
| 8 | 192×64×128 | 54459 | 56960 (+4.59%) | 54459 (+0.00%) | 56841 (+4.37%) |
| 8 | 256×96×144 | 111673 | 113796 (+1.90%) | 111673 (+0.00%) | 111673 (+0.00%) |
| 8 | 192×128×112 | 92250 | 93609 (+1.47%) | 92250 (+0.00%) | 92250 (+0.00%) |
| 8 | 384×96×160 | 183120 | 186007 (+1.58%) | 186007 (+1.58%) | 186007 (+1.58%) |
| 8 | 256×192×224 | 323768 | 325907 (+0.66%) | 325907 (+0.66%) | 325907 (+0.66%) |
| 16 | 128×96×128 | 52452 | 56525 (+7.77%) | 53160 (+1.35%) | 53160 (+1.35%) |
| 16 | 192×64×128 | 53492 | 57026 (+6.61%) | 54950 (+2.73%) | 54950 (+2.73%) |
| 16 | 256×96×144 | 109212 | 110772 (+1.43%) | 111381 (+1.99%) | 111381 (+1.99%) |
| 16 | 192×128×112 | 91124 | 91873 (+0.82%) | 91124 (+0.00%) | 91124 (+0.00%) |
| 16 | 384×96×160 | 178016 | 182380 (+2.45%) | 182380 (+2.45%) | 182380 (+2.45%) |
| 16 | 256×192×224 | 316546 | 318538 (+0.63%) | 318538 (+0.63%) | 318538 (+0.63%) |

The corresponding configuration is as follows. For the three-stage U, the value is 4:

| hardware warps | M×N×K | v1 | v2-TK | v2-MNK | The grid is the fastest. |
| --- | --- | --- | --- | --- | --- |
| 8 | 128×96×128 | Two-stage, g=1 | Fusion, g=2 | Fusion, g=2 | Fusion, g=2 |
| 8 | 192×64×128 | Two-stage, g=1 | Fusion, g=2 | Fusion, g=4 | Fusion, g=2 |
| 8 | 256×96×144 | Fusion, g=4 | Fusion, g=2 | Fusion, g=2 | Fusion, g=2 |
| 8 | 192×128×112 | Three-stage A2/U4, g=1 | Fusion, g=2 | Fusion, g=2 | Fusion, g=2 |
| 8 | 384×96×160 | Fusion, g=4 | Fusion, g=4 | Fusion, g=4 | Fusion, g=2 |
| 8 | 256×192×224 | Fusion, g=4 | Fusion, g=4 | Fusion, g=4 | Fusion, g=2 |
| 16 | 128×96×128 | Two-stage, g=1 | Fusion, g=2 | Fusion, g=2 | Two-stage, g=2 |
| 16 | 192×64×128 | Two-stage, g=1 | Fusion, g=2 | Fusion, g=2 | Two-stage, g=2 |
| 16 | 256×96×144 | Two-stage, g=2 | Fusion, g=2 | Fusion, g=2 | Three-stage A2/U4, g=2 |
| 16 | 192×128×112 | Three-stage A1/U4, g=2 | Fusion, g=2 | Fusion, g=2 | Fusion, g=2 |
| 16 | 384×96×160 | Two-stage, g=2 | Two-stage, g=2 | Two-stage, g=2 | Three-stage A1/U4, g=2 |
| 16 | 256×192×224 | Two-stage, g=2 | Two-stage, g=2 | Two-stage, g=2 | Three-stage A1/U4, g=2 |

## 5. Pair comparison of data supplementation and feature changes

Below, we directly compare the cycle ratios of the same shapes; negative values indicate that the previous rule is faster. v2-TK vs v1 primarily measures the changes after adding supplementary data. v2-MNK vs v2-TK compares the feature distances on the same expanded data. The original anchor points in v1 do not differ in training shape compared to T/K; the geometric duplicate points in the new data are retained as precise anchor points.

| Pairing | Geometric Period Variation | Faster Combos | Slower combination | The same combination | Maximum Pair Backtracking |
| --- | --- | --- | --- | --- | --- |
| v2_tk_vs_v1 | -2.02% | 7 | 1 | 4 | +0.55% |
| v2_mnk_vs_v1 | -1.67% | 7 | 1 | 4 | +0.55% |
| v2_mnk_vs_v2_tk | +0.36% | 0 | 1 | 11 | +4.37% |

The predicted configurations differ in 1/12 combinations for v2-TK and v2-MNK. These measurements give limited evidence about geometric features. The rules and weights were frozen throughout testing, including thresholds and fallback paths.

This group mainly observed:

- The v2-TK with additional data has been faster in 7/12 combinations compared to v1. There are 4 combinations where the results are the same, and 1 combination where the result has a slight decrease. The points of decrease are 16 warps, 256×96×144. The cycle has increased from 110,772 in v1 to 111,381 in v2, which is approximately +0.55%.
- In an 8-warp, 192×64×128 architecture, for v2-TK with conventional fusion g=2, the number of cycles is 54,459. For v2-MNK, depending on the closer geometric anchor point, the value of g=4 results in 56,841 cycles, which is approximately 4.37% slower. The fact that geometric proximity does not automatically mean that the CTA numbers can be directly copied does not apply here.
- For v2-TK, the relative optimization result shows that the geometric period of conventional fusion methods is approximately 1.00006. The overall performance of this group is almost identical. The currently selected configuration offers a more stable approximation to the optimal solution. There is currently no evidence of any additional benefits in terms of overall acceleration.

## 6. v2 Misselection Diagnosis

Below are listed the six most significant records for additional periods under the v2 rules. The execution method of the CTA item remains unchanged. Only the selection of g within the grid is updated. The “distance” field represents the difference between a given method and the optimal solution across the entire grid, even after selecting the best value for g. The two quantities are related by multiplication; percentages cannot be added directly.

| rules | hardware warps | M×N×K | Choose | Total Extra Cycle | CTA Selection Options | Execution Methods |
| --- | --- | --- | --- | --- | --- | --- |
| v2_mnk | 8 | 192×64×128 | Fusion, g=4 | +4.37% | +4.37% | +0.00% |
| v2_tk | 16 | 192×64×128 | Fusion, g=2 | +2.73% | +0.00% | +2.73% |
| v2_mnk | 16 | 192×64×128 | Fusion, g=2 | +2.73% | +0.00% | +2.73% |
| v2_tk | 16 | 384×96×160 | Two-stage, g=2 | +2.45% | +0.00% | +2.45% |
| v2_mnk | 16 | 384×96×160 | Two-stage, g=2 | +2.45% | +0.00% | +2.45% |
| v2_tk | 16 | 256×96×144 | Fusion, g=2 | +1.99% | +0.00% | +1.99% |

These explanations come from the grids obtained after the tests have been completed. They will not be used to override the rules of this round. If we decide to modify it to v3, we will need a new, independent shape. Once these six shapes are used in the rules modification process, they should be converted into training/diagnostic data.

## 7. Verification and Validation

All running checks ensure precise CPU references, positive/negative/zero coverage, and NaN sentinels. The same matrix/seed produces consistent hashes across methods, rules, and hardware configurations. When the rule configuration is rerun in the grid, the number of core cycles, instructions, and global memory requests remain consistent. All selected rules, the fastest grid, the best conventional fusion deduplication configuration, are also checked with seed=2026.

| hardware warps | M×N×K | Configuration | seed1 cycles | seed2026 cycles |
| --- | --- | --- | --- | --- |
| 8 | 128×96×128 | Two-stage, g=1 | 56507 | 56507 |
| 8 | 128×96×128 | Fusion, g=2 | 52925 | 52925 |
| 8 | 192×64×128 | Two-stage, g=1 | 56960 | 56960 |
| 8 | 192×64×128 | Fusion, g=2 | 54459 | 54459 |
| 8 | 192×64×128 | Fusion, g=4 | 56841 | 56841 |
| 8 | 256×96×144 | Fusion, g=4 | 113796 | 113796 |
| 8 | 256×96×144 | Fusion, g=2 | 111673 | 111673 |
| 8 | 192×128×112 | Three-stage A2/U4, g=1 | 93609 | 93609 |
| 8 | 192×128×112 | Fusion, g=2 | 92250 | 92250 |
| 8 | 384×96×160 | Fusion, g=4 | 186007 | 186007 |
| 8 | 384×96×160 | Fusion, g=2 | 183120 | 183120 |
| 8 | 256×192×224 | Fusion, g=4 | 325907 | 325907 |
| 8 | 256×192×224 | Fusion, g=2 | 323768 | 323768 |
| 16 | 128×96×128 | Two-stage, g=1 | 56525 | 56525 |
| 16 | 128×96×128 | Fusion, g=2 | 53160 | 53160 |
| 16 | 128×96×128 | Two-stage, g=2 | 52452 | 52452 |
| 16 | 192×64×128 | Two-stage, g=1 | 57026 | 57026 |
| 16 | 192×64×128 | Fusion, g=2 | 54950 | 54950 |
| 16 | 192×64×128 | Two-stage, g=2 | 53492 | 53492 |
| 16 | 256×96×144 | Two-stage, g=2 | 110772 | 110772 |
| 16 | 256×96×144 | Fusion, g=2 | 111381 | 111381 |
| 16 | 256×96×144 | Three-stage A2/U4, g=2 | 109212 | 109212 |
| 16 | 192×128×112 | Three-stage A1/U4, g=2 | 91873 | 91873 |
| 16 | 192×128×112 | Fusion, g=2 | 91124 | 91124 |
| 16 | 384×96×160 | Two-stage, g=2 | 182380 | 182380 |
| 16 | 384×96×160 | Three-stage A1/U4, g=2 | 178016 | 178016 |
| 16 | 384×96×160 | Fusion, g=2 | 183633 | 183633 |
| 16 | 256×192×224 | Two-stage, g=2 | 318538 | 318538 |
| 16 | 256×192×224 | Three-stage A1/U4, g=2 | 316546 | 316546 |
| 16 | 256×192×224 | Fusion, g=2 | 323235 | 323235 |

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
