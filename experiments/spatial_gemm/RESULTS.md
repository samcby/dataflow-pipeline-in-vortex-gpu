# Two-core GEMM–ReLU: tile placement and stage placement

In this setup using Vortex v3.0 and SimX, when both matrix shapes are utilized, the two cores can evenly divide the workload among themselves. Additionally, when using GEMM-ReLU, the performance is maximized when each core performs its own calculations. When M=256 and N=128 are fixed, using K=64 results in a performance improvement of 2.29 times compared to using a single-core GEMM or single-core ReLU. When K=256 is used, the performance improvement is 1.90 times.

## Queue Re-testing and Hardware Configuration

Upstream submission: `7fe19369587c087f902c3e2bc2add612aa910a95`, RV32, toolchain v3.0.1. 1 cluster, 2 cores; each core has 8 warps, 32 lanes, issue width of 4, and 4 TCU blocks. DXA, TCU, WGMMA, atomic operations, and shared L2 are enabled; private D-cache and L3 are disabled. Compared to the previous queue configuration, the issue width has been increased from 1 to 4, to run the existing four-warp WGMMA cores. The queue and matrix experiments use the same effective hardware configuration.

First, run the existing 32-lane producer and consumer, transmitting 8 KiB of tiles with a depth of 2. Both seeds have completed 32 rounds, with core numbers 0 and 1, respectively. The content of each word, the number of tiles covered by each lane, the round-by-round checksums, and the final slot numbers are all correct. The first round took 19,740 cycles, and the average for the subsequent 24 rounds was 10,738.625 cycles/tile. The previous round took 10,527.417 cycles. This difference reflects the changes in the entire configuration. The micro-benchmark includes the costs of generation and word-level checksums; therefore, the GEMM cycles below are measured separately.

## Mapping and Timing

Each workload has 16 64×32 output tiles, with FP16 input, FP32 accumulation, and output. The three mappings use the same device binary, the same DXA descriptors, input double buffering, K-direction prefetching, and WGMMA microkernel. The core number is recorded by the device side. Timings are taken as the difference between the SimX MCYCLE before and after each kernel start. SimX advances the MCYCLE unconditionally at each core tick, and the difference between the two cores is consistent. Data upload, download, and CPU reference calculations are performed outside the timing interval.

| Mapping | core 0 | core 1 | K=64 cycles | K=256 cycles |
|---|---|---|---:|---:|
| Dual-core division, intra-core fusion | Even-numbered tiles, ReLU operations directly in the register after GEMM | Odd-tile, doing the same work | 55,248 | 168,770 |
| Dual-core division of labor, dual-trough handover | The GEMM for all 16 tiles, outputting the original FP32 to the slots | A warp tile-wise read, ReLU, write-back | 126,284 | 321,151 |
| Single CTA Fusion Comparison | One CTA completes all 16 tiles | Idle State | 100,985 | 319,495 |

Each party sends out two four-warp CTA instances, continuing with the existing KMU allocation—one CTA per core. Under this division, the consumer has only one active warp, while the other three directly exit. The producer core uses four computational warps to complete the tile, which is then released after passing through the fence and CTA barrier by the leader. The consumer reads and completes the tile before releasing an ack. Each slot uses atomic flags with inter-generation serial numbers. Each intermediate tile writes and reads 8 KiB of data through the shared L2 path in the global address space. This is the logical data volume; the actual DRAM transfer volume was not measured in this round.

## Why is Fusion Faster?

- **K=64**: Changing from a single CTA fusion to two cores sharing the work, resulting in a 1.83-fold increase in throughput. If the second core only performs ReLU operations, the overall usage is actually 25,299 cycles (25.05%) more than with a single CTA fusion. The cumulative waiting time for the producer leader's slots is 20,812 cycles, indicating significant waiting at the handover point. This count includes polling instructions and timing overhead. Other warps or another core may also be working at the same time.
- **K=256**: Changing from a single CTA fusion to two cores sharing the work, resulting in a 1.89-fold increase in throughput. The division of work uses only 1,656 more cycles (0.52%) than the single CTA fusion, but 152,381 more cycles than the dual-core fusion. The ReLU core's ready polling accounts for 204,420 cycles, which is approximately 63.7% of the total time; the reuse of producer wait slots only takes 2,998 cycles. At this point, the main factor is the loss of parallelism due to concentrating GEMM on one core.
- The total number of TCU instructions executed is the same for each group. When K=64, it is divided into 4,096 + 4,096, with 8,192 assigned to one group and 0 assigned to the other. When K=256, it is divided into 16,384 + 16,384 and 32,768 + 0, respectively.

## Validation and reproduction

Each mapping and K uses two different seeds. Seed 1 is started independently 18 times using GEMM, with an additional 2 runs in the queue. All 32,768 outputs are checked each time, including positive, negative, and zero values. The partitioning mode also checks all 4,096 FP32 values before activation in the last two slots, as well as the final sequence numbers. All pass; the outputs of the three mappings are consistent under the same input, and the repetition cycles, TCU counts, and waiting counts are consistent. This applies to these two Ks, fixed tiles, and the current one-core-one-CTA mapping.

In the WSL/Linux environment where the fixed version of the repository and toolchain have been deployed, run from this experiment directory:

```bash
bash run.sh queue /tmp/project20-spatial
bash run.sh gemm /tmp/project20-spatial
python3 summarize.py /tmp/project20-spatial
```

Using `python3 summarize.py results` allows for the direct reconstruction of comparison tables based on archived logs. [All GEMM measurements](results/measurements.csv)  ·  [Queue Re-test 1](results/queue_s1.log)  ·  [Queue Re-test 2](results/queue_s2026.log)  ·  [Implementation on the device side](spatial_gemm/kernel.cpp)
