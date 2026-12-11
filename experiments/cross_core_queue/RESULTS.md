# A two-core ring queue in SimX

In Vortex v3.0, two cores completed all 48 sets of handshakes using atomic sequences. When using regular load/store operations to transfer data, 16 sets had data errors in the private D-cache configuration. By disabling the private D-cache and retaining the shared L2, all 24 sets passed successfully. The progress is recorded in [measurements.csv](results/measurements.csv).

## Configuration and Inspection

All 48 sets of tests were run independently in another output directory, using the finalized script. The fully generated CSV files are identical bit by bit. The SHA-256 hash value is `b98e9ad889762b594115ed4db25e6eaf07bcd822315178a68d3ba6d234b9e35c`.

- Upstream submission: `7fe19369587c087f902c3e2bc2add612aa910a95`, RV32, toolchain v3.0.1. Single cluster, 2 cores, 8 warps per core, 32 lanes, socket size 1, 1 MiB L2 shared memory, L3 disabled. Cache configuration: 16 KiB write-through D-cache per core, or D-cache disabled. The binary SHA-256 values of the two sets of devices are identical.
- A kernel starts two single-threaded CTAs, distributed by the existing KMU. In each test, the producer is on core 0, and the consumer is on core 1. Each CTA uses only one lane, allowing for element-by-element checking of visibility and establishing a scalar baseline.
- The “ready” status, “ack” values, and data for each slot are stored in different cache lines. Consumers first read the initial values of all the slots that need to be tested. Then, they use the atomic “start” flag to allow the producer to begin processing. The producer checks the results of the previous round of operations, writes values containing the number of iterations, seed value, and the position of the elements, then performs a “fence” operation. Finally, it performs an atomic release of the results. Consumers perform atomic polling on precise sequence numbers. They execute the “fence” mechanism, read back each character, and verify them before allowing the slot to be reused. The polling and publishing processes are implemented in the disassembly phase, with corresponding files being amoadd.w.aqrl and amoswap.w.aqrl.
- The payload can be 0, 4 B, 1 KiB, or 8 KiB. The depth can be 1, 2, or 4. There are 32 rounds per iteration, with two input seeds being 1, 2026. The host independently verifies the data for each round, as well as the final sequence number, role position, number of rounds completed, and timeout. Initialization checks are used to ensure that the consumer has actually read the old data before producing new data.

## Control Signals and Data Visibility

The error counts for both seeds are the same. The table below shows the number of errors per run after enabling the D-cache, with the denominator being the total number of checks over 32 rounds. The pure sequence experiment succeeded at all depths.

| Payload per round | Depth 1 | Depth 2 | Depth 4 |
|---|---:|---:|---:|
| 4 B | 32 / 32 | 32 / 32 | 32 / 32 |
| 1 KiB | 8,192 / 8,192 | 8,192 / 8,192 | 8,192 / 8,192 |
| 8 KiB | 65,536 / 65,536 | 63,488 / 65,536 | 0 / 65,536 |

In the minimum failure case, the consumer has received the first round of serial numbers, but the preheat value `0xAAAAAAAA` is read from the data address. Both cores have completed 32 rounds, and both the ready and ack values are correct. After disabling the D-cache, the correct data can be read using the same device code and input. This is consistent with the description of the SimX fence in the fixed version: on write-through L1, the fence is responsible for LSU sorting, and the consumer may continue to hit the old cache line. See [Explanation of Upstream Consistency §6](https://github.com/vortexgpgpu/vortex/blob/7fe19369587c087f902c3e2bc2add612aa910a95/docs/designs/multicache_amo_coherence.md#6-the-two-regimes).

The 8 KiB cache, with a depth of 4, is a boundary case for one-pass processing. Four slots total 32 KiB, exceeding the consumer's 16 KiB L1. The result is compatible with capacity or conflict replacement. Exact replacement behavior needs to be verified using cache trace. Two sets of 4 B and 1 KiB with a depth of 4 will still fail.

## Handoff cycles under the validated protocol

The following is the measurement for disabling the D-cache. The steady-state cycle is calculated as the difference in device cycles between the 8th and 32nd rounds, divided by 24; both seeds yield the same result in the table. The first-round delay starts from when the consumer finishes reading the data and is about to release the start, until the first confirmation is completed. Polling, data generation, scalar write/read, and verification all occur within the timing window.

| Payload per round | Depth 1 (cycles/item) | Depth 2 (cycles/item) | Depth 4 (cycles/item) |
|---|---:|---:|---:|
| Only the sequence numbers are required. | 929.88 | 902.54 | 902.54 |
| 4 B | 1,194.38 | 1,064.54 | 1,064.58 |
| 1 KiB | 51,174.50 | 30,899.67 | 30,899.79 |
| 8 KiB | 402,425.71 | 240,563.92 | 240,563.79 |

After changing from a single slot to a dual-slot configuration, the first-round latency decreased by 40.2%. The new values are 403,371 and 403,370 cycles respectively. The steady-state period of the four-slots configuration is less than 1 cycle/item, compared to the two-slots configuration. The benefits of double buffering are evident when multiple rounds of continuous operation are carried out. This experiment involves single-lane read/write operations, along with end-to-end measurements that include verification processes. The absolute cycle time also includes the software-related overheads. It provides a baseline that must be surpassed in order to achieve parallel implementation of the warp mechanism.

## Reproduction

Run from this experiment directory in a Linux/WSL environment where the fixed upstream and toolchain have been deployed according to the repository's README. The output path can be chosen freely.

```bash
bash run.sh l1 /tmp/project20-queue/l1
bash run.sh bypass /tmp/project20-queue/bypass
python3 summarize.py /tmp/project20-queue
```

It is also possible to directly use `python3 summarize.py results` to check the archived logs and reconstruct the CSV. Two build commands use separate build directories. The cache experiment retains the number of errors and the first error value for each failure case. The 8 KiB scalar simulation sometimes triggers a 10-second progress bar for the driver. The final results are based on the completion records, device-side timeout flags, and host verification.

## Next step:

The experiment has been completed. Please refer to [Dual-core warp transport results and reproduction steps](WARP_RESULTS.md) for details.

Reserve 8 KiB, depth 2 And sharing L 2, Let’s start with one “warp” 32 Divide the tiles among the lanes. Compare the processing times for each tile under the same conditions, and ensure that the leader releases the “ready” status only after all tasks have been completed. All lanes must finish reading data before the slot can be returned to the leader. When integrating GEMM-ReLU, the dual-core conventional fusion method is used as the performance baseline. The same cache configuration is applied to both methods, including those using spatial pipelining.
