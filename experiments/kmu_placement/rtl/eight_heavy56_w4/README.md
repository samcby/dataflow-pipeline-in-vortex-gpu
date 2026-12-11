# Consumer warp count for eight GEMM output tiles

In the previous round of dual-core cross-core pipeline, the consumer cores worked together in eight warps to process a piece of data. Each participating warp performed the necessary memory barriers for acquiring and releasing memory. This allowed four warps to share the same elements, with each warp having to perform twice the amount of post-processing. However, the number of warps that needed to execute the barriers was halved. This experiment measured the end-to-end cost of these two changes combined. [The previous round of conventional fusion and cross-core measurements](../eight_heavy56/README.md)

## Experimental controls

Kernel 0's four working warps perform the GEMM operation. Kernel 1 performs the ReLU operation and executes 56 FP32 FMA operations on each element, with each operation dependent on the previous result. M=N=128, K=256, seed is 1. There are eight blocks of 64×32 output. The original GEMM output is transmitted through two 8 KiB slots. The production side publishes every two blocks together, and the consumption side confirms every two blocks together. Each block still has its own independent ready and ack serial numbers.

Two independent runs loaded the same host, device machine code, and dual-core Verilated model. Each CTA requested 256 threads. The startup parameters selected four or eight consumption warps; in the four-warp mode, the remaining four warps returned early. The step size for traversing elements and the number of participants in the CTA barrier changed with this parameter. Both groups enabled DXA, TCU, and shared L2, and disabled the private D-cache; dot products and scalar floating-point operations used the DPI backend. [changes](workers.patch) · [RTL Model Compilation Parameters](../system-results/rtlsim_dpi_verilator.stamp)

## Results

**The four-consumer warp completed the experiment in 628,183 cycles, saving 32.25% compared to the eight-consumer version, which took 927,204 cycles.** The total of both groups 16,384 The output is verified using the CPU, All output hashes are valid `10717481984264398632`. Each block contains 3,584 instructions that meet the requirement of 32 lanes. In total, eight blocks account for 917,504 instructions involving element FMA operations. Both groups successfully verified the acknowledgments before the six rounds of coverage. In both cases, the corresponding GEMM data was retained. The sequence numbers of both “ready” and “ack” messages were 7 and 8, respectively. [Numerical References](results/gold.txt)  ·  [Slot Read/Write Operations and Retirement Events per Block](results/tile_service.csv)

| Metric | 8 warps | 4 warps | Change from 8 to 4 |
| --- | ---: | ---: | ---: |
| RTL Startup to Device Idle State | 927,204 | 628,183 | −299,021 |
| Periods with L2 scanning | 648,940 | 334,254 | −314,686 |
| Period without L2 scanning | 278,264 | 293,929 | +15,665 |
| Number of Scans Per L2 Bank | 310 | 160 | −150 |
| producer core and slot cycle | 320,326 | 186,968 | −133,358 |
| Consumer cores and other ready cycles | 231,482 | 235,412 | +3,930 |
| MCYCLE difference measured by the timing SimX host | 259,915 | 271,575 | +11,660 |

Each of the eight consumers will perform eight operations to acquire the “fence”, and four operations to release the “fence” in pairs. After the number of participants was halved, the number of times the consumption counter’s “fence” can be set to a certain value was reduced from 96 to 48 times. By aligning the LSU requests for each fence with the hardware wait signals encountered during scanning, it’s possible to identify areas where scanning can be avoided. When acquiring tiles, there are **236,093** scanning cycles lost. When releasing tiles in pairs, there are **82,567** cycles lost. When releasing tiles for use by the producer core, there are **3,974** cycles gained. The two-core Fence windows do not overlap with each other, and cover all the scans that occur during the device’s operation. In total, we have saved **314,686** scanning cycles. Additionally, we have eliminated **15,665** cycles that were not required for scanning. As a result, we have a net benefit of **299,021** cycles. Waiting time for slot timing can help determine when the next pair of products can be produced. This information is included in the end-to-end timing data. [Reference Data](results/effects.csv)  ·  [Attribution based on the fence instruction](results/fence_roles.csv)

Each block of data also shows the cost of reducing the degree of parallelism. Eight blocks, each from the first read slot to the last, sent output write requests. The total time without scanning is… **144,640** Increased to **161,363** Period. The scanning time within the same group of windows varies. **128,797** Down to earth. **0** A large number of scans involving four warps still occur outside these windows. The output progress of each of the four pairs of tiles has been accelerated, resulting in savings. **82,101,70,741,79,168,75,236** Cycle; After the last pair of writes are completed, the time until the device becomes idle and can be emptied is... **10,934** Increase to **19,159** Period. [Pairing Progress and Emptying](results/pair_progress.csv)

![Scanning overhead and output progress for both consumption widths](results/consumer_warps.png)

Under these parameters, the timing from SimX shows a reverse order. The four warps are 4.49% slower. What can change the order in RTL is the L2 scanning during the consumer core memory barrier. The previous round with eight warps measured 962,190 RTL cycles. The eight warps in this round of parameterized mirroring measured 34,986 cycles less. Therefore, only the eight warps in this round are used for comparison in the above table. As a reference for the project baseline, the previous round with the same workload used 165,561 cycles. The four warps across cores in this round are still approximately the same. **3.79 times** The timing boundaries of these two backends, as well as the observations made regarding the fence behavior earlier, are as follows: [Measurement Instructions](../queue_trace/README.md) ; The difference between the old and new images is listed separately. [Eight Warps](results/w8_control.csv)  .

## Measurement definitions

- Device cycles run from `RUN_BEGIN` to `RUN_END busy=0`, including startup and drain. A cycle counts as scan-active if any L2 bank scans. Scan and non-scan cycles partition device time. The kernel times producer slot waits separately; those waits can overlap scanning.
- The consumption window for each tile starts with the first queue data read request and ends with the last output write request. The reuse check tracks two slots separately: the previous generation's ack must be received before reuse is allowed. Each block checks the retired full mask FMA using device disassembly, and verifies the lane 0 read and write operations sampled by the LSU observer, comparing the address with the value. The host checks all output elements separately.
- The progress is divided into pairs, with the last output write request for the two middle ones ending as the boundary. After the last pair, the device becomes idle and empty. The time window may include execution by other warps and L2 scanning; overlapping by pair can recalculate from the original logs.

## Reproduction

Reanalyze this directory's archive using Python 3.10+ from the repository root directory. Use Matplotlib for plotting, and you can omit `--plot`. Only generate a table.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_w4
python3 "$p/analyze.py" "$p/results"
python3 "$p/tile_service.py" "$p/results" --plot
```

Running from scratch requires completing the [Preparation and setup for the previous round](../eight_heavy56/README.md#reproduction) first. Execute the following commands in the same Linux/WSL environment. The build script creates separate directories from the previous application, generates the CPU reference, and runs two sets of timing SimX. The RTL script opens separate processes for each width, and receives logs only after verifying that the device is idle, the output is complete, and the slot status is correct. It can be run in sequence using `--jobs 1`.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_w4
out="$PWD/reproduced-eight-heavy56-width"
bash "$p/build.sh" "$out"
python3 "$p/run_rtl.py" "$out" --jobs 2
python3 "$p/analyze.py" "$out"
python3 "$p/tile_service.py" "$out" --plot
```

On the same device image, the [Two Warps vs. Four Warps](../eight_heavy56_w2/README.md) continues to test the trade-off between reducing synchronization and lowering consumption parallelism.
