# Scaling the two-slot GEMM–ReLU pipeline from four to eight tiles

The changes this time involve the number of rows in the matrix and the number of times two slots are reused. Core 0 has four warps that perform the GEMM operation, writing 64×32 FP32 intermediate values into one slot and releasing the status. Core 1 has one warp that reads from the slot, computes ReLU, and writes the result back into the slot via an ack. The first letter of the strategy name indicates the release action, and the second letter indicates the confirmation action. The letter S indicates that each working warp on this side executes the release barrier block by block, while the letter P indicates that the confirmation barrier is executed every two blocks. Even when processed in pairs, each tile still has its own ready and ack sequence numbers. The consumer core still execute the acquisition barrier block by block.

## Experimental controls

| Metric | Four tiles | Eight tiles |
| --- | --- | --- |
| GEMM Size M×N×K | 64×128×16 | 128×128×16 |
| Tile used in slot 0 | 0,2 | 0,2,4,6 |
| Tile used in Slot 1 | 1,3 | 1,3,5,7 |
| Each group actually covers the old slots. | 2 times | 6 times |

Eight devices are used to directly load four copies of the experimental device images from the four devices. The hardware configurations and RTL observers are also matched using SHA-256. Both lengths use 2 cores, 8 warps per core, 32 lanes per warp, a transmission width of 4, DXA, TCU, and shared L2. Private data caches are disabled. Tensor dot products use Vortex's DPI arithmetic model. Instruction issue, memory access, barriers, and double-tape protocols are implemented in the Verilated RTL. Each combination of devices is started independently. The host first generates the upper half of A and the entire B using the original seed 1, then generates 64 new lines of A. Therefore, the inputs of the first four tiles and the CPU reference are completely consistent with those of the four devices used in the experiment. [Four Comparisons](../factorial_queue/README.md) · [Hardware and DPI Model](../SYSTEM.md) · [Host Changes](eight_tiles.patch) · [Eight Mirror Verification Values](results/images.sha256)

## Correctness and slot reuse

Both the four-group eight-blocks SimX and the four-groups dual-core RTL passed the test. The 16,384 ReLU outputs per run were element-wise consistent with the CPU reference. The first four blocks had a hash of `8943531074603557669`, and the eighth block had a hash of `15631502380917375781`. The last two slots of the host readback contained 4,096 original GEMM values, all of which matched. The ready and ack values for both slots were ultimately 7 and 8. Each group of two cores completed eight blocks; the TCU issue count was 1,024 for core 0 and 0 for core 1. [Standalone CPU Reference](results/cpu_reference.txt) · [RTL Host Readback Example](results/rtl_pp.log)

A total of **24 actual coverage instances** incidents occurred in four groups. We follow a step-by-step approach to ensure accuracy. Each time, we first generate a core read back to the previous generation’s Ack, and then perform a overwrite write operation. Each of the 64 SIMD write instructions is executed before the “ready” signal is received. All 64 read instructions are executed after the consumer core has received the “ready” signal. Additionally, all write operations to registers occur before the “ack” signal is received. For all 32 blocks, including those that have already been overwritten, 2,048 write values from lane 0 on the producer side were examined, along with 1,998 valid read values from lane 0 in the packets submitted by the consumer side. The sum of the six measurements for each group equals the number of waits encountered during the host’s read operations. [Generation Slot Record](results/slot_lifetimes.csv)  ·  [Waiting before the six-layer overlay](results/core_ack_waits.csv)  ·  [Sampling Value Inspection](tile_costs.py)

## Scaling from four to eight tiles

The dual-core conventional fusion on the same eight-input and PP device image has also been completed, with an end-to-end time of 16,588 cycles. [conventional fusion vs. Cross-Nucleus PP: A direct comparison](../factorial_eight_fused/README.md)

The arrows indicate that from four blocks, we get eight blocks. The metric for each tile is calculated by dividing the total number of complete runs by the number of outputs, rounded to one decimal place.

| Publish / ACK | End-to-end cycles for 8 tiles | End-to-end cycles/tile | L2 scan cycles/tile | Producer slot-wait cycles/tile |
| --- | ---: | ---: | ---: | ---: |
| Block-by-block / Block-by-block (SS) | 408,196 | 51,944.0 → 51,024.5 | 41,193.3 → 41,216.0 | 4,912.3 → 7,010.9 |
| Block-by-block / Pair-by-pair (SP) | 372,607 | 48,066.0 → 46,575.9 | 37,035.0 → 36,264.5 | 5,577.3 → 8,004.9 |
| Pair / Block-by-Block (PS) | 272,953 | 35,517.0 → 34,119.1 | 24,004.8 → 23,492.4 | 5,807.5 → 8,602.5 |
| Pairs / Pairwise (PP) | 265,106 | 33,188.0 → 33,138.3 | 21,412.8 → 21,924.5 | 6,188.0 → 9,281.4 |

PP uses fewer **143,090 cycles (35.05%)** units than SS, by a total of 75,024 cycles (36.11%) for four units. For each unit, there is also a reduction of approximately 50 picoseconds (0.15%). When switching from SS to PP for eight units, the number of scans per bank drops from 158 to 84. This results in a total reduction of 154,332 picoseconds in global scans, with an additional 11,242 picoseconds in non-scan operations. The difference is exactly equal to the overall savings achieved by switching from SS to PP. [Complete data for two lengths](results/length_comparison.csv)

PP waits for the first ack in tiles 2, 4, 6, which takes 24,445, 24,393, and 24,421 ticks respectively. Then, when reusing another slot, the old acks in tiles 3, 5, 7 are successfully processed during the first polling, with only 337, 337, and 318 ticks of waiting. The average waiting time for PP during actual coverage has decreased from 12,376 ticks for four tiles to 12,375 ticks for eight tiles. This means that for eight tiles, the waiting time is 6/8 of the total tiles, while for four tiles, it's only 2/4 of the total tiles. This explains the significant increase in waiting time when dealing with slots. [Actual Waiting Time](results/core_ack_waits.csv)

![Each end-to-end cycle, the rhythm of two blocks, and six cycles per producer core for each slot](results/stream_length.png)

## Interaction between paired publish and paired ACK

| Change from per-tile to paired | Cycles saved per tile (4 tiles) | Cycles saved per tile (8 tiles) | Total cycles saved (8 tiles) |
| --- | ---: | ---: | ---: |
| Change publish policy, retain per-tile ACK | 16,427 | 16,905.4 | 135,243 |
| Re-release, maintaining the paired confirmation | 14,878 | 13,437.6 | 107,501 |
| Confirmed, maintaining block-by-block release. | 3,878 | 4,448.6 | 35,589 |
| Confirmed, maintain the paired release. | 2,329 | 980.9 | 7,847 |
| Both ends are being modified simultaneously. | 18,756 | 17,886.3 | 143,090 |

After eight blocks, the combined savings from the two separate gains is predicted to be 170,832 peta, and the actual savings are 143,090 peta. The saved **27,742 Pixels** consists of 27,069 scanning cycles and 673 non-scanning cycles. Calculated based on the output number, this difference increases from 1,549 peta/tile for four blocks to 3,467.75 peta/tile for eight blocks. Combining these results shows that in both release modes, the number of scans per bank during the consumer core barrier period is reduced from 32 to 24. The difference occurs during the producer core barrier period. During block-by-block release, this number is reduced from 126 to 115, while during pair-by-pair release, it increases from 58 to 60. The 26,996 peta of the interaction difference is explained by the scans during the producer core barrier period. [Measured Differences between Various Factors and Scanning States](results/factorial_effects.csv)

Each pair of signals is divided into eight segments of time line. The interactions between the first pair, second pair, third pair, and last pair are respectively −33,196, −12,930, −6,559, +24,943 cycles. A negative value indicates that the total savings resulting from combining the two measures are less than the sum of the individual savings. The four corresponding pairs are −33,199 and +27,003. For both lengths, the total number of empty spaces for all strategies is 1,818. After the extension, the first pair remained almost unchanged. The two additional pairs contributed a total of −19,489 beats. Meanwhile, the interactions between the last pair were reduced by 2,060 beats. These numbers represent the actual progress levels during the two separate runs. [Each pair of scans and their durations](results/pair_intervals.csv)  ·  [Interactions of Different Lengths](results/length_effects.csv)

## Interpreting the per-tile measurements

- **End-to-End**: The time from when the device starts to when it returns to an idle state. This time is divided by the number of outputs, resulting in the cycle of depreciation for each tile. The time taken to process each tile is measured from the last “ack” signal to the current “ack” signal. The first tile is processed from the start, and the last column after the final “ack” signal is left empty. The sum of all the time periods equals the entire end-to-end cycle.
- **L2 Scanning**: Count the number of periods during which at least one bank is in the scanning state within the same time window. Multiple banks being scanned during the same period will only be counted once. The table also lists the number of times scanning has been initiated from bank 0 within that segment. This helps to distinguish between the duration of the scanning process and the number of times scanning was attempted.
- **producer core and other slots** is read by the producer core during the MCYCLE cycle, and it is recorded as the time spent waiting for the previous generation's ACK before writing to the current tile. The first two values are empty slots, and the waiting time is zero when the slots are empty. This waiting period can overlap with the work of other tiles and L2 scanning.
- During paired confirmation, two acks from a pair of tiles are adjacent to each other. When comparing the output rates, divide the amount of the second ack from a pair by the second ack of the next pair, then divide that result by 2. The first pair includes the initialization, and the last pair includes device emptying. [Block-by-block scanning, spacing, and waiting](results/per_tile.csv) · [Pair Completion Intervals](results/pair_intervals.csv)

The eight measured values for each cell are sequentially **Period since the previous ack / L2 scan period within that period / Slot period when the tile was produced**. The last row shows the amount from the last ack to the device being idle.

| tile | SS | SP | PS | PP |
| --- | ---: | ---: | ---: | ---: |
| 0 | 88,174 / 72,978 / 0 | 100,319 / 77,167 / 0 | 58,264 / 41,793 / 0 | 70,442 / 45,982 / 0 |
| 1 | 50,473 / 41,686 / 0 | 113 / 0 / 0 | 17,310 / 8,369 / 0 | 113 / 0 / 0 |
| 2 | 50,599 / 41,781 / 9,128 | 90,038 / 70,935 / 21,319 | 48,132 / 37,515 / 12,235 | 67,129 / 45,927 / 24,445 |
| 3 | 50,681 / 41,777 / 9,052 | 113 / 0 / 392 | 17,309 / 8,440 / 10,586 | 113 / 0 / 337 |
| 4 | 48,501 / 39,664 / 9,054 | 89,989 / 70,993 / 20,471 | 48,146 / 37,529 / 12,269 | 62,909 / 41,717 / 24,393 |
| 5 | 50,533 / 41,719 / 9,149 | 113 / 0 / 392 | 17,249 / 8,422 / 10,531 | 113 / 0 / 337 |
| 6 | 50,681 / 41,795 / 9,726 | 90,019 / 71,021 / 21,033 | 47,989 / 37,543 / 12,282 | 62,384 / 41,770 / 24,421 |
| 7 | 16,736 / 8,328 / 9,978 | 85 / 0 / 432 | 16,736 / 8,328 / 10,917 | 85 / 0 / 318 |
| Emptying | 1,818 / 0 / — | 1,818 / 0 / — | 1,818 / 0 / — | 1,818 / 0 / — |

## Reproduction

Execute from the root directory of the repository. If there are archived logs, the following command only requires Python 3.10+. The last plotting command requires Matplotlib additionally.

```bash
p=experiments/kmu_placement/rtl/factorial_queue_eight
python3 "$p/analyze.py" "$p/results"
python3 "$p/../factorial_queue/verify_slots.py" "$p/results" --tiles 8
python3 "$p/tile_costs.py" "$p/results"
python3 "$p/plot_results.py" "$p/results"
```

To re-run the simulation, first prepare the Vortex v3.0 and dual-core DPI RTL environment using [System Construction Instructions](../SYSTEM.md). Execute the following command from the root directory of the repository. When there are four device images and observers available, you can start from the eight-block `build.sh` setup. It rebuilds the host, checks the four device images, and runs four sets of SimX. The reduced logs and compressed instruction-level logs for each RTL come from the same run.

```bash
p=experiments/kmu_placement/rtl/factorial_queue_eight
out="$PWD/reproduced-factorial-eight"
bash "$p/../factorial_queue/build.sh" "$PWD/reproduced-factorial-four"
python3 "$p/../factorial_queue/prepare_observer.py"
bash "$p/build.sh" "$out"
python3 "$p/run_rtl.py" "$out" --jobs 4
python3 "$p/analyze.py" "$out"
python3 "$p/../factorial_queue/verify_slots.py" "$out" --tiles 8
python3 "$p/tile_costs.py" "$out"
python3 "$p/plot_results.py" "$out"
```
