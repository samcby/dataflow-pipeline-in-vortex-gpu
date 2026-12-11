# Cross-core handoff for four GEMM–ReLU tiles

Both mappings compute the same four GEMM–ReLU output tiles on two Vortex cores. Conventional fusion assigns two tiles to each core, which performs both GEMM and ReLU locally. In the cross-core mapping, Core 0 performs GEMM, writes the intermediate FP32 tile to one of two alternating slots via shared L2, and publishes `ready`. Core 1 waits for the matching sequence, reads the tile, applies ReLU, stores the output and publishes `ack` so the producer can reuse the slot.

Both mappings use the same device binary and the same input. M=64, N=128, K=16, with a random seed of 1. A 64×32 intermediate result occupies 8 KiB. Each core has 8 hardware warps, with 32 threads per warp. DXA, TCU, and shared L2 are enabled; private data caches are disabled. The cross-core solution uses 4 GEMM warps and 1 ReLU warp. The two-core RTL model computes dot products using DPI. Instruction issue, operand supply, LSU, KMU, and caches are all implemented in RTL. [Configuration and Correctness Check](../SYSTEM.md) · [kernel](../../../spatial_gemm/spatial_gemm/kernel.cpp)

## Measurement definitions

- The end-to-end cycle includes everything from when the kernel starts execution, all the way until the device returns to an idle state. It encompasses both the initial setup and final cleanup processes. The results of the host’s write operations and verification are outside this range. The “busy cycles” for each core are recorded separately.
- The fence cycle indicates that at least one core's LSU is waiting for the memory barrier to end. The scan cycle indicates that at least one L2 bank is in a row-by-row scanning state. The two counts can cover the same beat.
- Tile is numbered from 0. The consumer's window reads the `ready` number of this tile for the first time from L2, and then submits the corresponding `ack` number to L2. This includes reading intermediate results, executing ReLU, writing output, and performing barriers. Each GEMM tile has 128 microoperations that actually participate in the dot product calculation. The number of events received per microoperation is used when comparing different models. In the RTL, it is also possible to check each clock cycle to see if there is valid data in the five-stage dot product pipeline. [RTL Barrier Observer](rtl_fence.md) · [RTL Dot Product Observer](rtl_tcu.md) · [SimX Observer](simx.md)

## How long did it take for the same kernel under two different mappings?

| Backend | Mapping | End-to-end device cycles | Cycles with a core waiting on a fence | Cycles with an L2 bank scanning | Cycles accepting a dot-product micro-op |
| --- | --- | ---: | ---: | ---: | ---: |
| SimX | Dual-core divides the tiles equally; conventional fusion process. | 10,448 | 0 | 0 | 249 |
| SimX | Core 0 performs GEMM, Core 1 performs ReLU | 34,934 | 24 | 0 | 205 |
| Dual-core RTL | Dual-core divides the tiles equally; conventional fusion process. | 10,859 | 0 | 0 | 222 |
| Dual-core RTL | Core 0 performs GEMM, Core 1 performs ReLU | 203,388 | 167,313 | 162,731 | 320 |

All four groups completed 512 dot products. 8,192 FP32 outputs were verified element by element through the CPU, and all output hashes were `8943531074603557669`. Two cross-core runs also passed intermediate data, two-bank reuse, and final ready/ack checks. Three independent RTL observers recorded the same 155 L2 atomic transactions, checking clocks, addresses, operations, and values item by item. The SimX observer's host logs were byte-for-byte identical to the original library's logs. [Mapping Summary](results/mapping_comparison.csv) · [L2 Transactions](results/rtl_queue_transactions.csv)

The average time difference between the two models is 411 cycles. After switching to cross-core queues, the RTL implementation requires 168,454 more cycles compared to the SimX approach. The difference between the two scenarios can be broken down as follows: In the first case, there is a difference of 167,289 cycles, which accounts for 99.31% of the total difference. In the second case, the difference is 1,165 cycles. This decomposition helps to determine under which conditions the model provides different time estimates. After the change in the transfer method, the time required for another node to launch and wait for the request will also change. Therefore, the benefits should be measured based on the altered end-to-end time. [Barrier and Cache Status](results/rtl_fence_windows.csv)  ·  [SimX Comparison](results/simx_summary.csv)

In the cross-core RTL, each of the four tiles is written by four computing warps. Each writer performs one fence operation, followed by a CTA barrier, and then one thread publishes the ready state. The producer cores perform a total of 16 fence operations, for a total of 133,207 cycles. The consumer cores perform two fence operations per tile, for a total of 34,120 cycles. The time during which both cores hold the fences is only 14 cycles. 162,731 L2 scan cycles are spent in the window where at least one core is waiting for a fence, accounting for 80.01% of the entire operation. Just preparing the first release requires a total of 34,146 cycles for the fences of the four producer warps, while the conventional fusion process only takes 10,859 cycles to complete all four tiles. [The start and end times of the fences for each tile](results/rtl_fence_intervals.csv)

## Measured overlap

| Tile being consumed | First READY read to ACK submission (RTL cycles) | Tile the producer computes during that window | Cycles with valid dot-product data | Of those, cycles with the consumer waiting on a fence |
| --- | ---: | --- | ---: | ---: |
| 0 | 46,128 | GEMM tile 1 and 2 | 199 + 202 | 199 |
| 1 | 49,782 | GEMM tile 3 | 199 | 0 |
| 2 | 49,952 | The dot products for all tiles have been completed. | 0 | 0 |
| 3 | 16,041 | The dot products for all tiles have been completed. | 0 | 0 |

In both models, 384/512 GEMM micro-operations are issued when the consumer processes an earlier tile. 128 of these micro-operations belong to the immediately adjacent next tile, and 256 belong to the even further next tile. The code first performs the GEMM operation, then waits for the ack from the old slot. Thus, even if two slots are already occupied, the producer core can still calculate the dot product of the next tile into the registers. [RTL tile-by-tile intersection](results/rtl_mapping_overlap.csv) · [SimX tile-by-tile intersection](results/simx_overlap.csv)

The dot product pipeline in the RTL has a total of 665 active cycles, of which 600 occur within the consumer window. Only 199 cycles coincide with the consumer core fence and L2 scanning, all from GEMM tile 1. Even though three-quarters of the dot product microoperations are hidden within the consumer window, the overlap between arithmetic and barrier operations still covers only 0.12% of the 167,313 fence cycles. This explains why the pipeline does start, and why two cores can share the tile more efficiently. This result is specific to K=16, four tiles, and a single ReLU warp; for K=256 and more complex post-processing in SimX, corresponding RTL measurements are still needed. [Per-cycle Dot Product Activity](results/rtl_tcu_activity.csv) · [ReLU Instructions and Handover Moments](results/rtl_tile_handoffs.csv)

![Dual-Core Handover Timeline](results/split_timeline.png)

The two diagrams show the timing of the startup of their respective devices. The horizontal axis represents time, with each unit being 1,000 cycles. The ranges of time displayed on these diagrams are different. The blue diamonds represent the positions where point issues occur. The orange areas indicate the regions where fences are placed. The purple areas represent the L2 scanning zones.

## Subsequent Experiments

The next set of experiments retains the two-slot and block-by-block consumption protocol. The producer core is changed to execute a fence only after writing two blocks, and then release two ready states in sequence. The first ready state of both versions, the L2 scanning cycle, the end-to-end time, and the reuse check are as described in [Dual-block release experiment](../batched_publish/README.md).

## Reproduction

You can regenerate all the statistics using only the saved logs. Run the following command in the root directory of the repository using Python 3.10 or a later version. The final plotting requires Matplotlib.

```bash
p=experiments/kmu_placement/rtl/gemm_trace
python3 "$p/simx_decode.py" "$p/results"
python3 "$p/rtl_fence_decode.py" "$p/results"
python3 "$p/rtl_tcu_decode.py" "$p/results"
python3 "$p/core_overlap.py" "$p/results"
python3 "$p/compare.py" "$p/results"
python3 "$p/plot_timeline.py" "$p/results"
```

When rerunning from the beginning, first prepare the WSL project according to [Dual-Core Model and Application Construction Steps](../SYSTEM.md). The following command writes the new observations to a separate directory. Replace the second parameter of the above decoding command from `"$p/results"` to `"$out"` to analyze the results of the rerun.

```bash
p=experiments/kmu_placement/rtl/gemm_trace
out="$PWD/gemm-trace-rerun"
python3 "$p/simx_gemm.py" "$out"
python3 "$p/rtl_fence_trace.py" "$out"
python3 "$p/rtl_tcu_trace.py" "$out"
python3 "$p/core_run.py" prepare
python3 "$p/core_run.py" fused "$out"
python3 "$p/core_run.py" split "$out"
```
