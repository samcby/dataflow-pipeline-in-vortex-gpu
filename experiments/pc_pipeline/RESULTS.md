# Initial intra-core producer–consumer experiments

This record corresponds to the first batch of experiments that have progressed from the proposal stage to implementation. The conclusions are only applicable to the fixed v3.0 version and the current configuration. This batch has completed the software phase prototype, but no complete WASP compiler, RFQ, activation phase, or cross-core queue has been implemented.

## Configuration, code, and validation scope

- Vortex commit `7fe19369587c087f902c3e2bc2add612aa910a95`, RV32, toolchain v3.0.1.
- 1 core, 8 hardware warps, 32 lanes/warp, issue width=4, 4 TCU blocks; FP16 input, FP32 output, RS WGMMA.
- Effective configuration: `{"VX_CFG_ISSUE_WIDTH": "4", "VX_CFG_L2_ENABLED": "0", "VX_CFG_L3_ENABLED": "0", "VX_CFG_LMEM_LOG_SIZE": "16", "VX_CFG_NUM_BARRIERS": "8", "VX_CFG_NUM_CORES": "1", "VX_CFG_NUM_TCU_BLOCKS": "4", "VX_CFG_NUM_THREADS": "32", "VX_CFG_NUM_WARPS": "8"}`. L2 and L3 are disabled, matching the cache settings of the original baseline.
- New build directory: `/root/cs254a/project20/vortex/build32-pipeline`, retaining the old baseline build.
- New applications: `dxa_pc`, `sgemm_tcu_wg_pc`, `sgemm_tcu_wg_control5`, `sgemm_tcu_wg_pc_mask`. All of them have been placed in separate directories under `tests/regression/`. No modifications have been made to the upstream RTL, SimX, or existing GEMM applications that are under version control.
- **59 runs passed** with the final protocol, including correctness and counter tests and two debug traces. GEMM uses the upstream CPU reference and K-dependent ULP bounds. The microbenchmark checks exact equality for every uint32 element.
- The first version also passed the tests, but its release barrier has not yet been emptied. The final version was measured again after completing the release of all slots. The logs from the first version were retained and not mixed in with the following comparisons.

## 2. Analysis of Existing Small Tests

The following is the old record for M=N=128; the change is “double buffering / single buffering − 1”.

| K | Single-buffer cycles | Double-buffered cycles | Cyclic Variation | Change in the number of instructions |
| --- | --- | --- | --- | --- |
| 32 | 27147 | 25878 | -4.67% | +16.43% |
| 64 | 39932 | 41970 | +5.10% | +27.07% |
| 128 | 69488 | 68974 | -0.74% | +35.91% |
| 256 | 119311 | 121628 | +1.94% | +41.96% |

In this set of inputs, the additional dynamic number of instructions with double buffering increases linearly with the number of K tiles: `728 × (K/16) − 432`. This indicates that the management overhead persists, but it is not possible to directly convert each additional instruction into a fixed cycle cost.

The double-buffered shared-memory banks experience decreases in stalls at K=32/128/256, and increases at K=64; at K=256, the stalls decrease while the total number of cycles increases. The improvement in IPC also includes more management instructions. Therefore, neither individual stalls nor IPC can replace the end-to-end cycle.

The original configuration uses 4 warps and 3/6 KiB of shared memory per CTA. The LMEM, on the other hand, is 64 KiB. Both buffer capacities can accommodate two CTA's. It cannot be simply assumed that the degradation in old results is due to a “doubled shared memory leading to reduced CTA residency.” Changing K will also affect the footprint and access span. The old experiments did not account for these factors.

## 3. New Prototype and Synchronization Protocols

`dxa_pc` uses two warps within the same CTA: one sends DXA, and the other consumes tiles from the shared memory and writes back the results. The consuming operation includes a configurable number of uint32 recursive calls, used to create a controllable amount of computation, and does not represent an AI kernel.

Each slot uses a `ready` and `free` barrier. Producers first register their expected DXA completion time, then send requests without blocking. Consumers wait for the `ready` status before reading tiles, and finally arrive when the slot becomes `free`. Producers wait for the slot to become `free` before reusing it. The last round also completely empties the `free` generation, preventing any unfinished release counts from remaining when CTA retirement occurs.

The GEMM prototype retains 4 computing warps, with an additional 5th loading warp added; the M-dimensional computing tile is still determined by 4 computing warps, while the barrier is handled by 5 warps. After adjusting the number of host launches, tile indices, and barriers, this configuration can correctly run in this batch of SimX experiments. The original 4-warp configuration used in the host example does not match the configuration that the proven hardware cannot accommodate with an additional loader.

## 4. Micro-testing: Distinguishing between pipeline depth and protocol overhead

64 tiles, with 64 uint32 elements per tile. All versions use two CTA warps; the “serial” version waits synchronously per tile, while the “PC” version employs the aforementioned independent phase protocol.

| Number of Recursion Calls per Element | Serial Depth2 Cycles | PC depth1 cycles | PC depth2 cycles | PC depth2 is relative to depth1. |
| --- | --- | --- | --- | --- |
| 0 | 55911 | 48049 | 47112 | -1.95% |
| 32 | 246759 | 238897 | 237962 | -0.39% |

The improvement in PC relative to seriality includes differences in synchronization structures and instruction overhead; PC depth1/depth2 is a more direct comparison of buffer depths. As the number of recursive calls increases, the gap between the two decreases, and the benefits of micro-testing cannot be extrapolated to GEMM.

## 5. GEMM: Can overlap, but has not yet exceeded the original double buffering

The 64×32 output corresponds exactly to one CTA; 128×128 corresponds to 8 CTA. The following table shows the device cycles for the latest, same batch of builds, including filling, emptying, and synchronization within the kernel. This does not represent the wall clock time of the host simulation.

| M×N×K | Upstream Single Buffer 4 Warps | Upstream double buffering with 4 warps | PC depth1 5 warp | PC depth2 5 warp |
| --- | --- | --- | --- | --- |
| 64×32×16 | 3209 | 3191 | 3378 | 3378 |
| 64×32×32 | 4763 | 4235 | 5015 | 4505 |
| 64×32×48 | 6058 | 5184 | 6553 | 5560 |
| 64×32×64 | 7403 | 6166 | 8127 | 6535 |
| 64×32×256 | 21242 | 16827 | 24804 | 19442 |
| 128×128×64 | 39932 | 41970 | 61771 | 47940 |

In the K=64 scenario, dual buffering upstream of a single CTA is superior to single buffering. However, the 8-CTA case still replicated the slower results of dual buffering seen in the old records. This indicates that workload/scheduling conditions can alter the effectiveness of buffering.

PC depth2 is superior to PC depth1, but the current prototype has not yet surpassed the upstream 4-warp double buffering. It is necessary to consider protocol management, instruction selection, and CTA concurrency simultaneously. It cannot be inferred that the final performance will be faster just based on the presence of overlaps.

### 5-warp Resource Mapping

In the regular double-buffer architecture, an additional warp is added that only participates in the barrier operation and does not perform the GEMM operation. The computational cost and the number of output tiles remain unchanged. The CTA also occupies 5 warps.

| M×N×K | 5-warp ordinary double-buffer cycles | 5-warp PC depth2 cycles | Relative Control of PC |
| --- | --- | --- | --- |
| 64×32×64 | 6477 | 6535 | +0.90% |
| 64×32×256 | 21641 | 19442 | -10.16% |
| 128×128×64 | 52810 | 47940 | -9.22% |
| 128×128×256 | 170268 | 150632 | -11.53% |

Under 8 hardware warps, the maximum warp capacity of a 4-warp CTA is 2 CTAs, and for a 5-warp CTA, it is 1 CTA. In a 128×128×64 configuration, 4-warp double buffering requires 41,970 cycles, while 5-warp normal double buffering requires 52,810 cycles, with a PC of 47,940. The cost associated with additional warp/synchronization participation is quite evident; it also changes the barrier overhead, and cannot be considered merely a comparison that changes only the occupancy.

## 6. Timing Evidence

From the existing SimX debug event pairs for the DXA worker's start/complete, obtain the semi-open interval `[start,end)`; check whether the execution time of the uop calculated in the WGMMA floating-point destination register falls within this interval. No modifications were made to the simulator to add idealized overlap.

| PC Buffer Depth | DXA transfers | WGMMA computational events | Events that occur within the DXA active interval | The number of different cycles for these events |
| --- | --- | --- | --- | --- |
| 1 | 8 | 512 | 0 | 0 |
| 2 | 8 | 512 | 356 | 288 |

In depth2, the DXA activity interval for the next A tile is 1725–2217, and the first WGMMA calculation event that overlaps occurs at cycle 2086. There are no such overlapping events in depth1. The number of execution instructions and cycles for debug and non-debug modes are consistent.

This is evidence that the loading and computation processes overlap in reality. The aforementioned event counts cannot be directly used as TCU or memory bandwidth utilization. The original log paths from `trace_depth1_events.csv`, `trace_depth2_events.csv`, and `analysis.json` can be reviewed.

## 7. Single-variable experiment on buffer indices

The prototype reverse-engineering exists for `remu`. Since the host only allows depth=1/2, replace the three occurrences of `i % depth` with equivalent `i & (depth-1)`. Other protocols and hardware configurations remain unchanged. Create a separate mask application. Cover depth1/2, single tile, odd tile, multiple slot reuse, and multiple CTA.

| M×N×K | Original PC depth2 cycles | Mask Index Cycles | The mask relative to the original PC |
| --- | --- | --- | --- |
| 64×32×64 | 6535 | 6322 | -3.26% |
| 64×32×256 | 19442 | 18659 | -4.03% |
| 128×128×64 | 47940 | 47699 | -0.50% |
| 128×128×256 | 150632 | 146351 | -2.84% |

Presence of `remu` in the mask variant's kernel text: `False`. This comparison isolates indexing costs in the hand-written prototype. It does not reproduce WASP's compiler optimization.

## 8. Conclusions and Next Steps

The process has now progressed from “upstream single/double buffering comparison” to “correct independent loader/compute prototypes, with evidence of temporal overlap”. The current performance bottleneck is more worthy of further investigation regarding CTA resource allocation, buffering management, and the differences between the existing double buffering approach. It is not sufficient to simply increase the queue depth.

Next suggestion: Starting with the best verified version of the index, first integrate ReLU into GEMM, and create a separate ReLU kernel comparison. Then evaluate whether it is worth adding an independent activation phase. The upstream test inputs should be non-negative; when verifying ReLU, add mixed positive and negative inputs and independent CPU references to avoid ReLU degenerating into identity operations. Cross-core/L2 queues will be carried out thereafter.

This batch of results only verifies the normal timing SimX. No RTL parity, XRT integration, PPA, or FPGA verification has been performed. Nor has a complete performance conclusion for the load–GEMM–activation operator chain been established. The input/output workload of GEMM itself remains unchanged. Therefore, this batch does not advocate for off-chip round trips that have already reduced the intermediate results of the entire chain.

## 9. Reproduction and Documentation

Executed in the root environment of Ubuntu-22.04; source and build files remain in a spaceless Linux path:

```bash
python3 'experiments/pc_pipeline/run.py' --phase micro
python3 'experiments/pc_pipeline/run.py' --phase gemm
python3 'experiments/pc_pipeline/run.py' --phase diagnostic
python3 'experiments/pc_pipeline/run.py' --phase indexing
python3 'experiments/pc_pipeline/analyze.py'
```

`diagnostic` includes resource comparisons and two traces; `trace` can only rerun the trace. The script records commands, exit codes, configurations, source file snapshots or hashes, and individual results. For complete traceability, refer to `analysis.json`.

Six control cases for the initial diagnostic passed, but the shell log redirection in the trace failed due to a space in the path. It has been changed to use Linux temporary logs without spaces, which are then copied back to the shared directory. Two cases in the trace phase were successful, while the failed logs are retained. The configuration metadata reading supplements the RV32 XLEN parameters used in the build; this does not change the hardware configuration of the already executed cases.
