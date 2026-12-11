# Per-tile and paired publication in a two-slot GEMM–ReLU queue

The question is whether four GEMM warps can synchronize the visibility of two tiles together to perform operations. In the reference version, each warp performs a memory barrier after writing one tile. After all four warps have completed, the leader releases the `ready` of that tile. In the paired release version, each warp first writes two tiles and then performs another memory barrier. After all four warps have completed, the leader releases the respective `ready` of these two tiles. The consumer cores still poll each tile in turn, perform ReLU operations, write back, and release the `ack`. The producer still checks the `ack` of the slot before reusing it each time. Finally, the [producer core Changes](publish_pair.patch) is released.

Both versions use M=64, N=128, K=16, and seed=1. Four 64×32 tiles are generated. The four warps of core 0 perform GEMM, and one warp of core 1 performs ReLU. Two 8 KiB slots are located in the shared L2. The dot product in the dual-core Verilator model uses DPI. Cache, LSU, DXA, and tensor instructions are emitted from the RTL. Both versions are run in new processes using `split 16 1 0,1`. The host program, RTL model, and observer for both measurements are the same. The measurement window is from device startup to device returning idle status. [System Configuration and Original Baseline](../SYSTEM.md) · [Image Verification Value](results/images.sha256)

## correctness

Both release strategies are validated through CPU element-by-element checks in both SimX and RTL. All 8,192 output hashes are equal to `8943531074603557669`; the last 4,096 original FP32 GEMM values retained in both slots match the reference results. The final ready and ack values are 3 in slot 0 and 4 in slot 1. Both versions have four tensor microoperations transferred from core 0 to core 1, and all 512 tensor microoperations are initiated by core 0. [Block-by-block RTL Log](results/rtl_single.log) · [Paired RTL Logs](results/rtl_pair.log) · [Block-by-block SimX](results/simx_single.log) · [Paired SimX](results/simx_pair.log)

The independent RTL LSU observer matches the 64 SIMD floating-point store instructions for each tile using disassembly. It then uses L2 atomic events to align the slots and generations. In the paired version, the producer core successfully reads the old ack from slot 0 at cycle 57,383, and issues the first overwrite for that slot at cycle 57,856. Slot 1 corresponds to 74,290 and 74,762. There is a difference of 473 and 472 cycles between the two occurrences. In the two batches of data, the second batch has already issued the last slot write instruction, and the producer core releases the first ready of that batch. [Strip-writing and Generation-order](results/slot_stores.csv)

## RTL Comparison

All moments are initialized to zero using their respective devices. The moment when the atomic operation to fetch the producer core is written is recorded in L2. The moment when the consumer core is successfully read for the first time is recorded in L2 at the corresponding index. The scanning cycle is counted based on "at least one bank being scanned"; the same operation is only counted once.

| Metric | Per-tile publish | Paired publish | Paired minus per-tile |
| --- | ---: | ---: | ---: |
| The first ready release | 38,687 | 40,893 | +2,206 |
| The consumer core reads the first ready for the first time | 38,707 | 40,959 | +2,252 |
| The first ready version has been released on the device, and it now returns idle status. | 164,701 | 96,707 | −67,994 |
| Number of producer core Fence Cycles | 16 | 8 | −8 |
| Number of Consumer Core Fences | 8 | 8 | 0 |
| Number of Scans Starting with Each L2 Bank | 78 | 45 | −33 |
| At least one L2 bank during the scanning cycle | 162,731 | 93,886 | −68,845 |
| All L2 banks that have not been scanned | 40,657 | 43,714 | +3,057 |
| **End-to-end cycle on the device side** | **203,388** | **137,600** | **−65,788** |

The paired releases reduced the end-to-end cycle by 32.35%, with an acceleration ratio of 1.48×. Split by cache status, the scanning reduced by 68,845 cycles (42.31%), while the non-scanning time increased by 3,057 cycles. By release division, the first release was delayed by 2,206 cycles, and the subsequent releases reduced the time by 67,994 cycles. These are two different decompositions of the same net gain of 65,788 cycles. [Two-Version Counter](results/summary.csv) · [Individual Differences](results/comparison.csv)

## Why the first tile is published later but completes earlier

In the block-based version, when the consumer processes tile 0, the producer is about to release tile 1 separately. Within the 46,128 cycles from when the consumer first reads the ready state of tile 0 to when it receives an ack, the producer waits for the fence for 30,270 cycles, and the L2 cache scans for 37,580 cycles. In the paired version, the two ready states are only 113 cycles apart. During the consumer's processing of tile 0, the producer's waiting time for the fence drops to 0, the L2 cache scans reduce to 8,342 cycles, and the consumer's own waiting time for the fence changes from 8,447 to 8,453 cycles. As a result, the first ack is delayed from 84,835 to 57,368 cycles. The last processing window for both versions is exactly 16,041 cycles. [Four blocks of ready, ack, and scanning windows](results/handoffs.csv)

This measurement demonstrates the effect of paired releases on short K, four tiles, and one ReLU warp. The standard fusion took 10,859 cycles at the same configuration from the previous round; this baseline was not rerun in this round. [Conventional fusion under the same configuration](../gemm_trace/README.md)

After releasing both components together, the subsequent [Consumer Core Confirmation Granularity Experiment](../batched_ack/README.md) measurements examined the impact of combining ack pairs on scanning, slot matching, and end-to-end time.

## Reproduction

From the root directory of the repository, execute the following command in an environment with Python 3.10 or higher. This command can be used to review the timing and correctness of the archived logs. The second analysis will also read the LSU tracking from the last block-by-block image, and compare each L2 atomic event with the current block-by-block rerun.

```bash
p=experiments/kmu_placement/rtl/batched_publish
python3 "$p/analyze.py" "$p/results"
python3 "$p/slot_reuse.py" "$p/results"
```

To rerun the simulation, you need to prepare the Vortex v3.0 dual-core environment and the toolchain corresponding to the repository using [System Construction Instructions](../SYSTEM.md). The following command runs the simulation in WSL, with the results written to a separate directory.

```bash
p=experiments/kmu_placement/rtl/batched_publish
out="$PWD/reproduced-batched-publish"
base="${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}/kmu-placement-rtl/vortex/build32-rtl-placement-system/tests/regression"
bash "$p/build.sh" "$out"
python3 "$p/check_runs.py" simx "$out"
python3 "$p/run_rtl.py" prepare
python3 "$p/run_rtl.py" single --out "$out"
python3 "$p/run_rtl.py" pair --kernel "$base/spatial_gemm_publish_pair/kernel.vxbin" --out "$out"
python3 "$p/check_runs.py" prepare-lsu
python3 "$p/check_runs.py" pair-lsu "$out"
python3 "$p/analyze.py" "$out"
python3 "$p/slot_reuse.py" "$out"
```

To re-collect the block-by-block version of the LSU tracking, you can run `python3 experiments/kmu_placement/rtl/gemm_trace/core_run.py split "$out"` after completing `prepare-lsu`, and then add `--single-core-trace "$out/rtl_core_split.log.gz"` to `slot_reuse.py`.
