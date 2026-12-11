# Cooperative warp transfers of 8 KiB tiles between two cores

In Vortex v3.0 SimX, when both the producer and consumer use a complete warp each, the steady-state cycle of the two-slot queue is reduced from 240,563.92 cycles/tile in the original scalar program to 10,527.42 cycles/tile. The following comparison uses the same configuration with dual cores, the same cluster, shared L2 cache, and disabled private D-cache. All 14 runs were successful, with the producer located in core 0 and the consumer in core 1.

## How the number of active lanes affects throughput

Each round processes 2,048 32-bit words, with 32 rounds running at a time. Each lane starts from its own number, and the elements are processed in steps equal to the number of active lanes. With 32 lanes, each lane processes exactly 64 words. The steady-state cycle is calculated as the difference in device cycles from the 8th round to the 32nd round completed by the same consumer, divided by 24.

| Kernel | Active lanes per core | Two-slot steady-state cycles/tile |
|---|---:|---:|
| The previous round of scalar programs | 1 | 240,563.92 |
| This round of collaborative programs | 1 | 280,196.92 |
| This round of collaborative programs | 8 | 36,613.88 |
| This round of collaborative programs | 16 | 19,206.25 |
| This round of collaborative programs | 32 | 10,527.42 |

The binary hash of the original program's device and the count of two startup attempts replicated the previous record. This round of the program included explicit warp synchronization, leader broadcast, and lane-level verification records. Using the new program's single lane comparison, it took 16.48% more time. Therefore, the actual throughput ratio before and after the replacement is **22.85×**. The throughput ratio for the same new binary across 1 to 32 active lanes is **26.62×**. Both seeds and one run with the same seed yielded the same 32-lane main test cycle.

## Slot count, first-round latency and correctness

| Slots | First-round cycles (32 lanes) | Steady-state cycles/tile (32 lanes) |
|---:|---:|---:|
| 1 | 19,166 | 17,642.13 |
| 2 | 18,997 | 10,527.42 |
| 4 | 19,159 | 10,528.46 |

The timing starts when the first round of consumer pre-reading is completed and the release is imminent. After changing from a single slot to a dual slot, the steady-state cycle decreases by 40.33%. There is approximately a 1 cycle/tile difference between two slots and four slots. When the dual slot is idle, the number of cycles per item for 1 lane is 1,556.88, and for 32 lanes, it is 1,701.67. The main benefits occur when generating, transmitting, and verifying the payload. All cycles include polling, verification, and measurement code.

- Only lane 0 polls the atomic flag and broadcasts the result to the participating lanes. After the producer finishes writing, a fence and CTA barrier are executed for the entire group, followed by the release of the ready status by lane 0. Consumers read the data, record the verification, and then release the ack in the same order. Each CTA contains only one warp. In the device disassembly, the order of the fence, vx_bar, and amoswap.w.aqrl can be verified from both releases.
- Consumers carefully verify the seeds, rounds, and element positions. The host independently calculates the expected values for each lane in each round. It also checks the total number of operations per lane on both ends, the final ready/ack status, the sentinels of uninitialized lanes, and the number of rounds completed. All errors are counted to zero. The additional 37-word test allows 5 lanes to process one more word, covering the case where some lanes are still active in the last round.
- The next step is to verify the original queue of tasks after enabling the DXA/TCU module. Then, we will compare the performance of two different algorithms: “using two cores to handle different tiles simultaneously, with each core responsible for performing GEMM-ReLU calculations”; and “using one core for GEMM calculations, while the other core handles ReLU calculations per tile”. We will compare the results across the same hardware configuration. Both DXA and TCU are disabled in the current configuration. The current throughput value is only applicable to this specific transfer micro-reference.

## Reproduction and data

Following the previous round of WSL/Linux toolchain, run from this directory. Both applications share the same SimX configuration. The script first checks the binary hash of the scalar devices. It is also possible to execute the summary command on the existing `warp_results` individually.

```bash
bash run_warp.sh /tmp/project20-warp-handoff
python3 summarize_warp.py /tmp/project20-warp-handoff
```

[All Measurements and Original Log Indexes](warp_results/measurements.csv)  ·  [Effective Configuration](warp_results/effective_flags.txt)  ·  [Two sets of device binary hashes](warp_results/kernels.sha256)  ·  [Implementation on the device side](warp_tile_queue/kernel.cpp)
