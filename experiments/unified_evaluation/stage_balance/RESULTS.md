# Stage balance in the two-core L2 queue and conventional fusion

Fixed M=256, N=128, FP16 input, FP32 accumulation and output, 16 64×32 output tiles. K=64 and 256 represent the lighter and heavier GEMM, respectively. conventional fusion involves 8 tiles per core on two cores, with post-processing in the register. Cross-core, KMU is used to place all GEMMs on core 0, and they are passed to core 1 through two L2 queue slots, each with 8 KiB. The original dual-core configuration is maintained, with 8 hardware warps per core, shared L2, no private D-cache, and the original arbitration rules.

Each output element first goes through ReLU, followed by R data-dependent FP32 FMA operations, recursively calculated as `y = fma(y, 0.984375, 0.03125)`. R=0 represents the ReLU baseline. This composite load makes the post-processing computation manageable; increasing R does not introduce new input tensors. The same recursive process is performed for each element in conventional fusion and cross-checking. Each element's natural register grouping is preserved, and explicit fmadd.s and independent CPU std::fma are used for verification. The consumption path for R=0 retains direct ReLU storage, while the positive iteration path processes elements in groups of four.

## The point closest to conventional fusion in the measured results

In each row of the table, the maximum value of “conventional fusion cycle / cross-core cycle” is taken at the sampling points of the same mapping and K. Each point is paired using the same compiled device binary. The four GEMM warps always perform WGMMA. Post-processing is increased from one warp to four or eight on the same core; in the eight-warp version, eight warps are reserved for producing CTA, but only the first four perform GEMM.

| K | Post-processing warps | Extra FMAs per element | Fusion cycles | Cross-core cycles | Excess cross-core cycles |
|---:|---:|---:|---:|---:|---:|
| 64 | 1 | 1 | 57,304 | 122,838 | 114.36% |
| 64 | 4 | 9 | 80,314 | 108,880 | 35.57% |
| 64 | 8 | 13 | 91,186 | 104,957 | 15.10% |
| 256 | 1 | 8 | 190,709 | 332,330 | 74.26% |
| 256 | 4 | 52 | 310,329 | 339,334 | 9.35% |
| 256 | 8 | 56 | 321,201 | 339,286 | 5.63% |

[Each end-to-end acceleration ratio](results/stage_balance.png) uses 1 as the standard fusion level. In the settings tested in this round, no net benefit was obtained across the cores.

## How does the bottleneck move?

For K=256, eight queues with post-processing of warps are measured as follows. Producers can only overwrite old tiles after receiving an ACK from the server. Consumers can only read new tiles after becoming ready. The recorded value represents the cumulative number of cycles spent by the leader during the polling process. This includes the overhead associated with reading clocks and performing at least one atomic query. It also includes any delays that occur during the initialization phase of the pipeline. The time spent on both cores will overlap.

| Extra FMAs | Producer waiting for ACK | Consumer waiting for READY | Fusion cycles | Cross-core cycles |
|---:|---:|---:|---:|---:|
| 0 | 2,940 | 272,887 | 168,840 | 319,214 |
| 32 | 2,940 | 141,623 | 255,969 | 328,433 |
| 56 | 2,940 | 25,573 | 321,201 | 339,286 |
| 64 | 23,350 | 24,413 | 342,945 | 379,334 |
| 128 | 316,305 | 24,413 | 516,897 | 714,867 |

Initially, the post-processing cores like GEMM utilized this idle time for additional calculations. By the 56th round, cross-core usage still increased by 18,085 cycles. Subsequently, the slots for producers became longer; conventional fusion could still be distributed across two cores for all tile post-processing, saving work from writing and reading intermediate results of GEMM through the queue. The current comparison allows us to identify bottlenecks in production/consumption, but we cannot attribute the 18,085 cycles individually to queue memory access, synchronization, single-core GEMM, or startup cleanup. The numerical limitations are limited to the current 16 output tiles, two types of K, and this type of register post-processing. These may change on other chains or longer input streams.

## Validation and reproduction

The original series selects R=0, 1, 4, 8, 16, 32, 64, compared to conventional fusion, one, and four consuming warps. The second series compares conventional fusion, four, and eight consuming warps on the same hardware, with 14 levels covering from 0 to 128. The third series fills in missing integers between 8–16 rounds at K=64 and 46–64 rounds at K=256. All three series are compiled using the conventional fusion baseline of their respective series; new kernels and loops may change the code layout, and historical cycles are for reference only. The end-to-end device cycle includes kernels and cache flushes, excluding host compilation, data uploading, and verification.

Three series each had 84, 168, and 132 runs, for a total of 384 runs. Both seeds checked 32,768 outputs per element, paired output hashes, the final queue sequence numbers, the original GEMM results for the last two slots, the actual core numbers, and the number of processing tiles. The two seeds with the same parameters had consistent timing. The TCUs for each K and the DXA transfer counts remained consistent across all mappings, and the distribution of calculations was consistent with the actual placement.

Run from the unified_evaluation directory:

```bash
bash run.sh stage_balance /tmp/project20-balance/base
BALANCE_SERIES=wide bash run.sh stage_balance /tmp/project20-balance/wide
BALANCE_SERIES=fine bash run.sh stage_balance /tmp/project20-balance/fine
python3 -B stage_balance/analyze.py /tmp/project20-balance/base /tmp/project20-balance/wide /tmp/project20-balance/fine
python3 -B stage_balance/plot.py /tmp/project20-balance/base
```

When performing direct audit of archived logs, the `python3 -B stage_balance/analyze.py` is executed. The [Iterative Measurements](results/comparisons.csv) includes the corresponding binary hash, queue wait counts for dual-core processors, and off-chip request counts.

