# Cycle attribution for four zero-payload handshakes in a two-slot queue

The same device image drives a two-slot L2 queue through four rounds with zero payload words. Core 0 publishes and Core 1 consumes. All four publications and acknowledgments completed, and data, overwrite, sequence and timeout checks passed. The host report matched the preceding baseline field by field. Each of the two cores has eight warps of 32 lanes. They share L2 and bypass private data caches. The microbenchmark executes only integer and synchronization instructions. [Baseline case](../results/queue_control/README.md)

## Accounting for 48,100 cycles

The consumer reads its counter twice after round one. The baseline window starts at the **second** read and ends at the read after round four. Their PCs are `0x80000640` and `0x80000664`. RTL retires them at cycles 29,990 and 78,090 and returns MCYCLE values of 29,927 and 78,027. Both differences equal 48,100. SimX reads at 4,740 and 10,192. The table uses half-open intervals and counts a cycle once regardless of how many cores are locked or banks are scanning. [Clock anchors](results/rtl_core_mcycle.csv) · [Interval counts](results/fence_window.csv)

| Mutually exclusive cycle category | SimX | RTL | Extra RTL cycles |
| --- | ---: | ---: | ---: |
| At least one LSU is waiting for a fence, and at least one L2 bank is being scanned. | 0 | 41,548 | 41,548 |
| At least one core of the LSU is waiting for a fence, and all banks have not been scanned. | 8 | 449 | 441 |
| Neither core is locked, at least one L2 bank is being scanned | 0 | 0 | 0 |
| Neither core is locked, and none of the banks have been scanned. | 5,444 | 6,103 | 659 |
| **Total:** | **5,452** | **48,100** | **42,648** |

The difference between the two models in the fence window is 41,989 cycles, accounting for 98.45% of the total difference. The RTL producer core and the consumer core are locked for 8,275 and 37,811 cycles respectively, with 4,089 cycles being locked simultaneously. The cycles measured here refer to the attribution of cycles within the current implementation. The scheduling and overlap between the two cores will also change after the fence is modified. The actual cycles that can be saved need to be measured separately.

On RTL, `VX_lsu_slice` sets `is_flush` on the fence request and holds `fence_lock` until the response arrives. `VX_cache_init` starts the flush. Each bank’s `VX_cache_flush` enters `STATE_FLUSH` and scans cache lines and, in write-back mode, their ways. The observer samples all four banks directly. In SimX, `LsuUnit` waits for pending requests from the local LSU block to drain and for the output path. L2 does not enter `processFlush` in this measurement window. The same observer records flushes in all four SimX banks after the window ends. [RTL state transitions](results/rtl_flush.log) · [SimX instrumentation](simx.md)

## How each round is handed over

Timestamps use the global RTL simulation clock. Publication is the edge at which the producer LSU accepts `AMOSWAP`. L2 commit is the edge at which a bank accepts the atomic read-modify-write and latches the old value and operand. A successful `AMOADD(+0)` commits the requested generation value back to the reading core. The producer alternates slots, reading the round 1 and 2 `ack` values in rounds 3 and 4 before reuse. The host checks the round 3 and 4 `ack` values at the end. [Per-round backend comparison](results/round_comparison.csv) · [Matching RTL instructions to L2 events](rtl_core.md)

| Round | Slot | Producer issues READY | L2 commits READY | Consumer reads READY | Consumer issues ACK | L2 commits ACK | Producer reads ACK |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0 | 11,428 | 11,441 | 11,593 | 25,196 | 25,237 | 30,910 |
| 2 | 1 | 29,733 | 29,788 | 30,907 | 44,389 | 44,430 | 44,866 |
| 3 | 0 | 35,662 | 35,717 | 49,622 | 63,130 | 63,171 | — |
| 4 | 1 | 49,686 | 49,741 | 64,267 | 77,707 | 77,748 | — |

In RTL, the process from when the consumer node reads the data, until it becomes “ready” and sends an ack signal, takes between 13,440 and 13,603 cycles. Of these cycles, the two “fence” periods during which the consumer node operates itself account for 12,586 to 12,614 cycles. In SimX, using the same submission format, this segment consists of 782–901 cycles. With two “fences” per round, the total number of cycles for each round is 2. Even when no payload is transmitted, the consumer core still needs to write verification records and perform synchronization operations. [Per-round Interval](results/round_comparison.csv)

Round 3 can particularly distinguish between "data released" and "consumers have had time to read it". L2 had 35,717 submissions ready, while consumers were still processing Round 2. The consumer actually sent a successful query at 49,570, L2 processed the read at 49,611, and the core received the target value at 49,622. This read request itself took 52 cycles. When preparing this query, the consumer's normal stack read took 4,116 cycles, of which 4,095 cycles overlapped with the fence between the producer core and L2. Observations can pinpoint this waiting period, and changing the cache or fence strategy separately can measure its causal cost. [Long Instruction Word](results/rtl_core_long_gaps.csv)

## Reproduction

Run the following command from the root directory of the project repository, which will recalculate two tables using only the archived logs. The comparison program checks all 25 L2 atomic events of the independent RTL observer, including clocks, banks, operations, and operands, and then combines the two clock axes.

```bash
q=experiments/kmu_placement/rtl/queue_trace
python3 "$q/simx_decode.py" "$q/results"
python3 "$q/rtl_core_decode.py"
python3 "$q/compare_windows.py" "$q/results"
```

To re simulate, it is necessary to prepare the previous round's dual-core model and four rounds of mirrors. Run the following commands from the experiment repository copy to regenerate the original logs in this directory. The RTL observer reuses the generated Verilator objects, while the SimX observer uses a separate simulation library. Both models execute SHA-256 for the device images of `316a9419bce61300bc78c0d6eea84ea86b57cfadc284b88d1a7f13d9aeb32e5f`. [Dual-core Model Preparation](../SYSTEM.md) · [Four-wheel Mirror Preparation](../results/queue_control/README.md)

```bash
python3 "$q/simx_trace.py" "$q/results"
bash "$q/rtl_l2_run.sh" "$q/results"
python3 "$q/rtl_l2_decode.py" "$q/results/rtl_l2_run.log" > "$q/results/rtl_l2_rounds.csv"
python3 "$q/rtl_core_trace.py"
python3 "$q/rtl_flush.py" "$q/results"
```

After re-simulating, run the three analysis commands mentioned above again. This time, the measurement covers the four-wheel unloaded queues; the time lines for handover with actual payload and GEMM–ReLU are separate.
