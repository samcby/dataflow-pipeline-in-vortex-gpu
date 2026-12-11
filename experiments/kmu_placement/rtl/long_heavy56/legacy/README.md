# Replaying the cross-core pipeline in RTL with the original SimX device image

This set of experiments specifically tests the performance near the 96 tiles in [Original 56 FMA Length Scanning](../../../../unified_evaluation/tile_stream/dense/RESULTS.md). Kernel 0 sends a "ready" signal to Kernel 1 after each GEMM operation. Kernel 1's eight warps perform ReLU operations and 56 FP32 FMA operations per element. After each operation, an "ack" is sent back. The standard fusion method allows the two kernels to alternate responsibility for the entire tile. The matrix size is M = 16 × number of tiles, N = 128, K = 256. The random seed is set to 1. 64, 92, 96, and 128 tiles are run independently.

Two backends and full length use original device images `80fed97a5da60018996715431ce8ed0824c47ba57f2357679a1c8daa898ebc7e` The host program only adds two environment variables, which convey the allocated output address and the number of tiles to the passive RTL observer. The configuration corresponds to dual-core, eight warps per core, 32 lanes, DXA, TCU, shared L2, and a bypass private D-cache, all corresponding to the original working point. The scalar floating-point and tensor dot products in the RTL are performed using DPI arithmetic post-processing. Instruction issue, synchronization, and memory access are executed by the Verilated RTL.

### The backends favor different mappings at 96 tiles

| Output tiles | SimX fusion | SimX cross-core | RTL fusion | RTL cross-core | RTL cross-core / fusion |
|---:|---:|---:|---:|---:|---:|
| 64 | 1,270,000 | 1,279,183 | 1,286,040 | 9,275,402 | 7.21× |
| 92 | 1,825,839 | 1,829,582 | 1,844,516 | 13,106,941 | 7.11× |
| 96 | 1,911,586 | 1,905,265 | 1,931,573 | 13,899,960 | 7.20× |
| 128 | 2,555,415 | 2,531,015 | 2,574,889 | 18,524,524 | 7.19× |

At 96 blocks, the same image on the stock timing SimX platform shows a cross-core pipeline that leads by 6,321 cycles compared to the conventional fusion. With the same inputs and placement, the conventional fusion on the RTL takes 1,931,573 cycles, while the cross-core fusion takes 13,899,960 cycles, which is 7.20 times longer. Both mappings use a CPU comparison of 196,608 elements. The conventional fusion is executed by 98,304 tensor micro-operations per core, while the cross-core fusion is executed by 196,608 elements alone. The total cycle difference between the two backends is only 1.05%.

In the RTL, there is a difference of 11,968,387 cycles. Of these, 11,947,970 cycles are within the L2 bank scanning window, accounting for 99.83%. The remaining 20,417 cycles represent the difference between the two mappings that are not being scanned. The last output write requests to the device are delayed by 1,673 and 14,750 cycles, respectively, indicating that this only accounts for a small portion of the total difference. The cycles are broken down according to actual operating conditions; it remains to be determined how removing the scanning would affect the overlap of other operations. This requires further experimentation.

Increasing from 64 blocks to 128 blocks, the difference in total cycles between two independent RTL starts divided by the additional 64 blocks. For conventional fusion, the average cycle per additional block is 20,138 cycles, while the cross-core pipeline of the original block-by-block protocol uses 144,518 cycles. Both mappings include startup and emptying phases. At 128 blocks, the cross-core delay is still 15,949,635 cycles, of which 15,929,821 cycles (99.88%) correspond to the L2 scan difference. Within these four measured scales, the original startup method did not result in a cross-core match to conventional fusion in RTL terms. [Total Cycles](results/comparison.csv) · [Scan activity and drain](results/metrics.csv) · [760 Block-by-Block RTL Records](results/tile_events.csv)

### Verification and Timing

The original host compares each element with the CPU, checking the actual core numbers of the two CTA's and the number of tiles processed. In cross-core mode, the GEMM values and ready/ack status of the last two slots are examined. For conventional fusion, both slots retain the initial NaN and zero flags. Each line of VERIFY in the RTL must be consistent with the SimX archive of the same scale. Independent reruns of the stock timing SimX will further compare all counts and cycles in STAGE and BALANCE. [SimX Original Log](../../../../unified_evaluation/tile_stream/dense/results/)

The RTL end-to-end cycle starts with the first phase until the device returns to idle state. SimX follows the historical MCYCLE difference, which includes finalization and cache flush. Compare the cross-core/fusion time ratios within each backend. For each tile, record the last SIMD output write request accepted by LSU at the edge of the corresponding output range, until the final idle distance is recorded separately. Each tile requires exactly 64 requests, with the observed cores matching the expected mapping, and each target PC being a store in the same device disassembly. The L2 metrics are the union of the scanning cycles for the four banks. The table uses the same O1 build for all eight RTLs, and the generated hardware model and observers are the same as [Eight pairs of beats](../results/o1_controls/README.md).

### Reproduction

Run `python3 experiments/kmu_placement/rtl/long_heavy56/legacy/analyze.py` from the root directory of the repository. The available archived logs can be used to recalculate three CSV tables. The 64 blocks of conventional fusion were independently and completely executed on the original O0 model. The start, idle, scan, and write requests for all 64 blocks in both runs are completely consistent with the host results. [O0 Log](results/n64_s1_fused_rtl.log) · [O1 Log](results/rtl/n64_s1_fused_rtl.log)

To simulate from scratch, first prepare the [Original 56 FMA SimX Construction](../../../../unified_evaluation/tile_stream/dense/RESULTS.md) and [Dual-core RTL construction](../../SYSTEM.md). In the Linux shell, select a new output directory. Place the host and original image in separate directories. After generation, verify the device binary SHA-256 and the host build configuration.

```bash
p=experiments/kmu_placement/rtl/long_heavy56
out="$PWD/reproduced-long-legacy"
python3 "$p/prepare_model.py"
bash "$p/legacy/build_host.sh" "$out"
python3 "$p/legacy/check_simx.py" --out "$out" --tiles 64 92 96 128 --jobs 2
python3 "$p/legacy/run.py" --out "$out/rtl" --tiles 64 92 96 128 --jobs 4
python3 "$p/legacy/analyze.py" --out "$out"
```

The script accepts output files from an independent directory. For projects that already have the same configuration built, `build_host.sh "$out"` will be used to write the reverse engineering files to that directory. SimX and analysis scripts use `--out "$out"`, while RTL-based scripts use `--out "$out/rtl"`. The default timeout for each RTL child process is 86,400 seconds. `--jobs 1` can run in serial mode. `results/comparison.csv`: Summarized by length. `metrics.csv`: Records scanning and output progress, as well as the process of emptying space. `tile_events.csv`: Reserved for storing information related to each tile.
