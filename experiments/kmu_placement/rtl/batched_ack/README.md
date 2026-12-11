# Consumer acknowledgments: per tile or per pair

The same GEMM–ReLU input (M=64, N=128, K=16, seed=1) produces four 64×32 output tiles. The four computing warps of core 0 release two ready signals after completing two blocks of calculations each. The one warp of core 1 reads data block by block, performs ReLU, and writes back the results. Intermediate results are stored in two slots in the shared L2 memory, each with 8 KiB of storage. Each slot is reused exactly once. [Dual-core RTL Configuration](../SYSTEM.md) · [Paired-publish producer baseline](../batched_publish/README.md)

During block confirmation, the consumer executes a release barrier after writing each tile and sends an ack for that block. During merge confirmation, the consumer reads the ready status of each block one by one and executes a fetch barrier. Only after processing the second block does the consumer execute the release barrier for this group. Then, the two independent acks are written out in sequence. Each of the two slots has its own sequence number. This change retains the consumer's four fetch barriers, reducing the release barriers from four to two. [Consumer Core Patches](pair_ack.patch)

## correctness

Both block confirmation and pair confirmation were verified against the CPU reference checks using SimX and the dual-core RTL. Each check involved examining 8,192 ReLU outputs, 4,096 original GEMM values stored in two slots, as well as the final ready/ack sequences. All output hashes were of the form `8943531074603557669`. Each core processed four blocks, and 512 tensor micro-operations were dispatched by core 0. [RTL Block-by-Block Log](results/rtl_single_ack.log) · [RTL Pair Log](results/rtl_pair_ack.log)

In the main experiment using the new consumer cores, 64 SIMD write instructions and 64 SIMD read instructions per tile were tracked. The producer core read the old ack from slot 0 and waited 472 cycles before issuing the first overwrite, with slot 1 corresponding to 403 cycles. The last read from the second block in each group occurred before the first ack. [Measurements taken per slot](results/slot_lifetimes.csv)

## Direct comparison with the previous round of implementations

| RTL metric | Per-tile ACK | Paired ACK | Paired minus per-tile |
| --- | ---: | ---: | ---: |
| The first ready was released in L2. | 40,893 | 36,982 | −3,911 |
| The first ack was released in L2. | 57,368 | 65,476 | +8,108 |
| producer core and slot 0 (MCYCLE) | 11,901 | 23,998 | +12,097 |
| producer core Slots 1 (MCYCLE) | 10,796 | 271 | −10,525 |
| Total producer waiting for a free slot | 22,697 | 24,269 | +1,572 |
| Number of Consumer Core Fences | 8 | 6 | −2 |
| Number of Scans per L2 Bank | 45 | 39 | −6 |
| Any L2 bank during the scanning period | 93,886 | 81,473 | −12,413 |
| All L2 banks that have not been scanned | 43,714 | 45,178 | +1,464 |
| **End-to-End Cycle** | **137,600** | **126,651** | **−10,949(−7.96%)** |

Although the first ack was delayed, the paired version has already released the second ack when the producer core is taking the slot 1. The polling for slot 1 has changed from 68 times to 1 time. The combined effect of the two `wait_seq` operations only increases by 1,572 cycles. Waiting and scanning can occur at the same time; it is not appropriate to add the differences between the two to calculate the total number of cycles. [Internal Waiting Details](results/core_ack_waits.csv) · [L2 Polling Records](results/l2_ack_waits.csv)

In the original implementation, each bank underwent 45 scans. Of these, 29 scans began when the producer core held the fence, and 16 scans began when the consumer core held the fence. For the paired version, this corresponds to 27 and 12 scans respectively. It is particularly noteworthy that the first ready state for the paired version occurred 3,911 cycles earlier, before the consumer even sent any acknowledgments. After that, it took another 7,038 cycles for the device to return to an idle state. To test the impact of changing the code layout on the measurements, we allowed both confirmation strategies to use the same code layout as described below. [Each barrier](results/fence_intervals.csv) · [Duration Decomposition](results/layout_comparison.csv)

## Fixed Machine Code Layout, Separate Comparison and Confirmation Strategy

The two versions of the 7,397-byte device image differ by just one byte. They set the policy register to 0 or 1 in the same consumer core function, with all other instructions and addresses being the same. When the policy register is involved in a decision for the first time, the consumer has already processed the first ReLU. Both versions are consistent at the time of device startup, the release of the first two ready values, the first read of the ready value, and the first consumer core obtaining the barrier. The first difference occurs in the recorded event flow, where the release barrier at the end of the first block is executed differently in the two versions. [Device Image and Machine Code Verification](layout_control/results/layout.txt) · [Shared Consumer Core Code](layout_control/consumer.patch)

| RTL metric | Per-tile ACK | Paired ACK | Paired minus per-tile |
| --- | ---: | ---: | ---: |
| The first ready release | 38,975 | 38,975 | 0 |
| First ack release for Slot 0 | 55,928 | 68,106 | +12,178 |
| First ack release for Slot 1 | 73,274 | 68,219 | −5,055 |
| producer core Waiting Slot 0 (MCYCLE) | 12,390 | 24,600 | +12,210 |
| producer core Waiting Slot 1 (MCYCLE) | 11,251 | 271 | −10,980 |
| **Total producer waiting for a free slot** | **23,641** | **24,871** | **+1,230** |
| Number of Scans per L2 Bank | 46 | 42 | −4 |
| At least one L2 bank during the scanning cycle | 96,044 | 87,797 | −8,247(−8.59%) |
| All cycles that have not been scanned by any bank | 45,676 | 46,272 | +596 |
| **End-to-end cycle on the device side** | **141,720** | **134,069** | **−7,651(−5.40%)** |

In all four bank's producer core fence windows, 30 scans are initiated each. In the consumer core fence windows, the number of scans is reduced from 16 to 12. Calculated per global cycle, the number of scans during the consumer core holding the fence is reduced by 8,311 cycles, while the number of scans during the producer core holding the fence is increased by 64 cycles. Overall, there is a reduction of 8,247 cycles. [Intersection of Scanning and Barrier](layout_control/results/comparison.csv)

In this comparison, all producer core first accessed slot 0 in L2 during cycle 43,996. The span from the first polling of slot 0 to the first successful read increased from 11,971 cycles to 24,181 cycles. When it was time for slot 1, the block version waited another 10,930 cycles before the paired version could read the target sequence. The total span of the two L2 poll cycles increased from 22,901 cycles to 24,181 cycles. [L2 Polling Records](layout_control/results/l2_ack_waits.csv) · [Intracore MCYCLE](layout_control/results/core_ack_waits.csv)

Therefore, in this short experiment, the consolidation confirmation reduces the actual cost for producer core, while also reducing the release barriers and scans for consumer cores. Even after maintaining the fixed machine code layout, a 5.40% end-to-end gain is still achieved, and this figure is more suitable for estimating the effectiveness of the confirmation strategy itself. Directly modifying the 7.96% obtained from the previous round of cores describes two separate compiled implementations. [Duration of startup and subsequent phases for two control groups](results/layout_comparison.csv)

## Measurement and Reproduction

The subsequent [Release and Confirmation of 2×2 Comparison](../factorial_queue/README.md) will place both strategies into the same code layout, and measure whether the benefits of the confirmation strategy change with the way the producer core are released.

- The moments of "ready" and "ack" are taken at the edge of the corresponding atomic writes submitted by the L2 bank. L2 scanning is performed over at least one bank during the global scanning cycle. The end-to-end cycle includes the time from device startup to return to idle status, including the final steps. Dot products use DPI, instruction issue, LSU, DXA, L2, and runtime control are all handled in RTL.
- The producer core execute the `wait_seq` operation before reusing the slot. In the main experiment, the difference between the two MCYCLE readings from the submission end is used to calculate the wait time for each slot. This difference is then compared with the `wait0` value read back by the host. The separately recorded polling interval goes from the first LSU being sent to the return of the matching serial number. When the first polling of the L2 layer is successful, there is zero cycle between the two L2 events. This read instruction still takes time within the core. [Trough Wait Records](results/core_ack_waits.csv)
- The block-by-block image confirmation uses the double-block release version from the previous round. This round reruns its RTL clock and atomic events, and matches each item with the archive. The collected LSU records include the lane 0 address and instruction address for each SIMD access, allowing reverse engineering to identify actual slot writes and consumption reads. [Data Access](results/slot_lifetimes.csv)

Just archive the logs and use Python 3.10 or later. The statistics can be regenerated in the root directory of the repository.

```bash
p=experiments/kmu_placement/rtl/batched_ack
python3 "$p/analyze.py" "$p/results"
python3 "$p/verify_reuse.py" "$p/results"
python3 "$p/analyze.py" "$p/layout_control/results" --matched-layout
python3 "$p/verify_reuse.py" "$p/layout_control/results" --single-trace "$p/layout_control/results/core_single_ack.log.gz"
python3 "$p/compare_layouts.py" "$p/results" "$p/layout_control/results"
```

To re-collect the main experiment from scratch, it is necessary to prepare the WSL/Linux environment according to the [System Construction Instructions](../SYSTEM.md) setup. The following command uses the new result directory. Check each block to ensure that LSU uses the archived version by default; you can also run `core_trace.py single_ack "$out"` to re-collect, passing `--single-trace "$out/core_single_ack.log.gz"` to the last command.

```bash
p=experiments/kmu_placement/rtl/batched_ack
out="$PWD/reproduced-batched-ack"
bash "$p/../batched_publish/build.sh" "$out/producer"
bash "$p/build.sh" "$out"
python3 "$p/run_simx.py" "$out"
python3 "$p/../batched_publish/run_rtl.py" prepare
python3 "$p/replay_rtl.py" single_ack "$out"
python3 "$p/replay_rtl.py" pair_ack "$out"
python3 "$p/../batched_publish/check_runs.py" prepare-lsu
python3 "$p/core_trace.py" single_ack "$out" --instructions-only
python3 "$p/core_trace.py" pair_ack "$out"
python3 "$p/analyze.py" "$out"
python3 "$p/verify_reuse.py" "$out"
```

In the same WSL environment, it is possible to continue generating two mirrors with the same layout and run the two confirmation strategies again. The control group construction script will also verify the differences in machine code and perform two SimX value checks.

```bash
layout="$out/layout"
bash "$p/layout_control/build.sh" "$layout"
for policy in single_ack pair_ack; do
    python3 "$p/replay_rtl.py" "$policy" "$layout" --layout-control
    python3 "$p/core_trace.py" "$policy" "$layout" --matched-layout
done
python3 "$p/analyze.py" "$layout" --matched-layout
python3 "$p/verify_reuse.py" "$layout" --single-trace "$layout/core_single_ack.log.gz"
python3 "$p/compare_layouts.py" "$out" "$layout"
```
