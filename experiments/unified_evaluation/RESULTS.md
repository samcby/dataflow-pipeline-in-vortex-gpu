# Matched evaluation of the three-kernel baseline and GEMM–ReLU mappings

On the same dual-core SimX platform, conventional fusion is the fastest when K=64, while the three-stage intra-core method is the fastest when K=256. In both shapes, the off-chip block flow of the intra-core pipeline is the least. Full records can be found in [Chain-level metrics](results/chains.csv) and [Stage-by-Stage Original Count](results/stages.csv).

## Workload and mappings

Fix the upstream Vortex v component 3.0 `7fe19369587c087f902c3e2bc2add612aa910a95`, Using the arrangements made in the previous round for those two CTA KMUs. M=256, N=128, K=64 or 256. Each output tile has dimensions of 64×32. The input is a FP16 matrix, and both the addition process and the final output are performed using FP32 format. Each core has 8 warps; each warp contains 32 lanes. The issue width is 4. There are 4 TCU blocks per unit. Each single-core socket supports 1 DXA worker. Both cores are located in the same cluster, sharing 1 MiB of write-back capacity to L2. Private D-cache and L3 are disabled. All devices are allocated and initialized at the same location within each group. The same GEMM operation microkernel and binary format is used across all groups.

| Mapping | Stages and placement |
|---|---|
| Three-core separation | The independent load kernel packs A and B into a global buffer using conventional memory access. A is grouped by output row block with K blocks, and B is grouped by output column block with K blocks. Each input is packed only once. The dual-core GEMM sends these blocks to the local shared memory via DXA, and computes and writes the complete FP32 C using WGMMA. The third kernel reads C, performs ReLU on it, and writes Y. All three kernels use two CTA units. |
| Conventional fusion | Each of the two cores processes 8 output tiles, using 4 computing warps each. Double-buffer prefetching is initiated directly from the original matrix, and the ReLU operation is completed in the register after GEMM. |
| intra-core three-stage architecture | The two cores equally divide the output tiles. Each CTA uses 1 DXA loader warp, 4 computing warps, and 1 ReLU warp; A/B double buffering is used, and the internal C communicates through a single shared memory slot. |
| Cross-core pipeline | The host explicitly requires that the KMU place the GEMM CTA on core 0, and the ReLU CTA on core 1. On the producer side, there are 4 computing warps; on the consumer side, there is 1 work warp. The tiles are transferred through the shared L2 path and two 8 KiB slots. |

The independent load is a type of input layout transformation chosen for this baseline. The differences compared to the three-kernel baseline include the packaging and the intermediate C write-back/read-back. The comparison of conventional fusion with both pipelines starts from the original A and B.

## Whole-chain measurement

The values in the following table for the two input seeds are the same. The traffic is calculated based on 64 B request blocks, with each KiB being 1,024 B. The read and write columns represent off-chip block traffic, and the CSV file also provides the actual write bytes measured by byte-enable.

| K | Mapping | Device cycles | Off-chip reads (KiB) | Off-chip writes (KiB) | Total (KiB) | DXA utilization | TCU compute issue rate |
|---:|---|---:|---:|---:|---:|---:|---:|
| 64 | Three-core separation | 104,137 | 539.63 | 313.25 | 852.88 | 24.28% | 0.98% |
| 64 | Conventional fusion | 55,216 | 187.69 | 138.25 | 325.94 | 45.04% | 1.85% |
| 64 | intra-core three-stage architecture | 70,522 | 182.63 | 133.00 | 315.63 | 35.46% | 1.45% |
| 64 | Cross-core pipeline | 126,301 | 200.81 | 150.63 | 351.44 | 18.26% | 0.81% |
| 256 | Three-core separation | 298,846 | 971.63 | 457.25 | 1,428.88 | 33.00% | 1.37% |
| 256 | Conventional fusion | 168,908 | 331.69 | 138.25 | 469.94 | 57.77% | 2.42% |
| 256 | intra-core three-stage architecture | 136,185 | 326.63 | 133.00 | 459.63 | 72.70% | 3.01% |
| 256 | Cross-core pipeline | 321,160 | 344.81 | 150.63 | 495.44 | 28.61% | 1.28% |

The separate executions of load, GEMM, and ReLU consume 25,931, 56,794, and 21,412 cycles respectively at K=64; at K=256, these values are 100,105, 176,846, and 21,895 cycles. For the two kernels other than matrix multiplication, the measured counts of DXA transfers and TCU operations are all zero.

At K=64, the intra-core pipeline saves 10.31 KiB compared to conventional fusion, but uses 15,306 more cycles. At K=256, the intra-core pipeline still saves 10.31 KiB, but uses 32,723 fewer cycles (19.37%). The DXA occupancy increases simultaneously with the TCU issue density. The four methods with fixed K achieve the same number of DXA transmissions and effective WGMMA operations. Therefore, changes in issue density reflect the same amount of computation completed in different total cycles. The product of these two utilization counts cannot be used to infer the number of cycles that are simultaneously busy.

The cross-core pipeline consumes less off-chip traffic than the three-core baseline under both sets of K values, but it takes more time. At K=256, all 32,768 effective TCU calculations originate from core 0; within the core and fusion mappings, there are 16,384 calculations per core. In this lightweight activation workload, shared L2 transfer can avoid the need for off-chip transfers of the entire intermediate matrix, but this comes at the cost of sacrificing GEMM parallelism for ReLU calculations.

## Metric Boundaries and Validation

- **End-to-End Device Cycle** takes the difference between the MCYCLE at the end of each launch and the MCYCLE before the launch, and then sums this difference over the entire chain. At each stage, the launch and cache flushing performed by CP are used; the MCYCLE includes the SimX ticks caused by flushing. Host preparation, host intervals, readback, and CPU verification are not included. This version of SimX resets the cache model at the start of each launch, and the cold start and writeback behaviors of the simulator are followed between independent kernels.
- **Offboard Traffic** retrieves the top-level cache to memsim for the sent read and write requests. The read and write operations are each multiplied by 64 B, including instruction fetch, device-side data, and cache fill/drain. The internal transfers of shared L2 hits are not directly counted as DRAM traffic. The effective write bytes are calculated separately based on the byte-enables of write transactions. The overhead of host DMA and the simulator's external physical bus protocols is not included in this measurement.
- **DXA Worker Utilization** represents the cycle from the start to completion of each transfer from the worker, divided by the total number of available cycles for two workers. Cluster aggregation counting is used, with only one instance taken; it includes the memory waiting time after the worker has received the order, and the time waiting to be allocated is not included.
- **TCU Effective Computational Emissivity** represents the number of times the non-setup WGMMA operation micro-ops are executed for each two-core TCU block, divided by the total number of available cycles for 8 blocks (with a maximum of one operation per cycle per block). Backpressure attempts are not counted repeatedly. This metric describes the degree of utilization of the computational launch slots and should not be used to infer the internal idle levels of the pipeline, MAC switching rates, or power consumption.
- **Chain Utilization** uses the total chain cycle as a common denominator. The uncore and TCU observation values are read after each launch, before the next launch begins; the cumulative core MPM is taken as the difference. Each group verifies 32,768 final elements with historical output hashes. Separate verification is performed on all packaged inputs and inactive C, with cross-core groups also checking the last two slots and serial numbers. There are 2 K × 2 seeds × 4 types of mappings, with a total of 32 chain starts and 48 kernel starts on both with/without additional observers. The hardware configuration, device binaries, cycle of corresponding stages, read/write requests, DXA counts, and existing TCU counts are all consistent.

## Reproduction

In the pre-deployment WSL/Linux environment, execute from this experiment directory:

```bash
bash run.sh stock /tmp/project20-unified/stock
bash run.sh observed /tmp/project20-unified/observed
python3 summarize.py /tmp/project20-unified
```

Using `python3 summarize.py results`, it’s possible to directly audit archived logs and generate two sets of CSV files. [Core](unified_eval/kernel.cpp)  ·  [Host and Numerical Verification](unified_eval/main.cpp)  ·  [Read-Only Observation Counter](observer.py)
