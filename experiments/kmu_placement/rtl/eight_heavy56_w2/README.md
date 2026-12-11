# Can two consumer warps outperform four?

[The previous round](../eight_heavy56_w4/README.md) reduced the number of warps involved in post-processing from eight to four. This resulted in a reduction of 32.25% in the total RTL end-to-end cycles. We continued testing two warps on the same device image for this round. Each warp has to process more elements, but fewer warps execute cross-core memory barriers. We compared the cycles spent on these two changes throughout the entire operation.

## Experimental Setup

Kernel 0's four working warps perform the GEMM operation. Kernel 1's two or four working warps are used for the ReLU operation, as well as for 56 consecutive iterations of FP32 FMA, where each element depends on the previous result. The matrix M=N=128, K=256, with a seed of 1. The output is divided into eight 64×32 tiles. The results of the GEMM operation are passed through two 8 KiB buffers via shared L2, and each pair of tiles is released and confirmed together. Both starts allocate 256 threads per CTA, with the production and consumption of CTAs assigned to Kernel 0 and Kernel 1, respectively. The model enables DXA and TCU, uses DPI floating-point and dot product backends, and the issue, memory access, and synchronization are implemented in RTL.

This round of hosts has increased acceptance of the parameter `2`; the device kernel itself has already participated in warps, element step sizes, and CTA barrier personnel based on the parameter settings. Both groups share the same new host, and the device image, ELF, and disassembly are the same as the previous round. [Host Changes](host.patch) · [Binary Summary](results/images.sha256)

## Results

**The two consumer warp runs took 659,316 cycles, which is 31,133 cycles more than the four runs, which took 628,183 cycles. This represents a difference of 4.96%.** summarizes the three widths that have been measured so far. Reducing from eight to four yields benefits, while reducing from four to two results in a regression. The eight-warp data is taken from the previous round, while the four-warp data is based on this round's rerun. The 115,089 device observation records from the two four-warp runs are consistent with each other.

| Consumer warps | End-to-end RTL cycles | L2 scan cycles | Non-scan cycles inside consumer window | Other non-scan cycles | Producer slot-wait cycles | Timing SimX |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 927,204 | 648,940 | 144,640 | 133,624 | 320,326 | 259,915 |
| 4 | **628,183** | 334,254 | 161,363 | 132,566 | **186,968** | 271,575 |
| 2 | 659,316 | 217,504 | 312,472 | 129,340 | 236,788 | 423,026 |

Both groups reached the device idle state. The 16,384 outputs checked by the host were all correct, with the output hash being `10717481984264398632`. Each of the eight tiles executed a total of 16,384 tensor microoperations and 917,504 valid element FMA operations. Before covering the old slots six times, acknowledgments from the previous generation of slots were received. The final ready and acknowledgment numbers were both 7 and 8. [Three-Stage Width Comparison](results/width_sweep.csv) · [Four Warps Re-run Check](results/w4_control.csv) · [Queue Handover](results/handoffs.csv)

**The time saved is spent on the barrier, while the increased time is focused on the consumer cores processing tiles.** Reducing from four warps to two, the number of times the consumer cores wait for memory barriers has decreased from 48 to 24. The number of scans per L2 bank has decreased from 160 to 104. Breaking down the barrier instructions by execution, there is a reduction of 66,400 cycles when acquiring tiles, 45,972 cycles when releasing in pairs, and 4,378 cycles when releasing by the producer cores. Overall, there is a reduction of 66,400 cycles. **116,750** Period. The time taken for eight blocks from the read slot to the final output of write requests has increased. **151,109** In both cycles, there is no L2 scanning within these windows. The remaining non-scanning time is saved. **3,226** Cycle, therefore the entire run takes longer **151,109 − 116,750 − 3,226 = 31,133** Period. [Attribution by Barrier Instruction](results/fence_roles.csv)   ·   [Block-by-block events](results/tile_service.csv)

There are also two steps of cross-validation involved in the process of tracking each piece individually. Each block contains 3,584 instructions that meet the requirement of 32 lanes. Adding up the durations of all those retirements from the first to the last FMA entry, we get that four warps correspond to 158,185 cycles, while two warps correspond to 309,354 cycles. This duration includes the time required for waiting between adjacent instructions. The boundary between each pair of tiles is determined based on the last output request received. The two warp segments require additional processing times of 15,148, 3,668, 12,451, and 8,244 cycles respectively. After the last pair, the empty cycles became even shorter, by a total of 8,378 cycles. However, this still did not offset the cumulative difference from earlier stages. [Pairwise Progress and Emptying](results/pair_progress.csv)

![Two and four warp-consuming RTL cycles and output progress](results/consumer_warps.png)

SimX also measured two warps being slower, by a margin of 55.77%. In the RTL, reducing the number of warps resulted in savings in scanning, which offset most of the consumption-side overhead. The final difference was 4.96%. For this set of short-flow loads, four warps seem to be a suitable baseline for cross-core testing. It is possible to keep two working warps, and increase the number of independent output elements processed by each thread from four to eight. Maintain the dependency order of 56 FMA operations per element. Using the same correctness checks and timing, see if it is possible to shorten the FMA retirement interval while maintaining lower barrier overhead. [Current Post-processing Loop](../../../unified_evaluation/stage_balance/post.h)

## Counter definitions

The RTL end-to-end cycle includes the time from device startup to return to idle state, including startup and emptying. As long as one L2 bank is scanning, each scan cycle is counted. For the remaining cycles, we distinguish whether they fall within a consumption window: starting from the first slot data read request sent by the consumer core, until the end of the cycle containing the last output write request. In this way, the non-scanning within the consumption window, the non-scanning outside the consumption window, and the scanning within the consumption window exactly sum up to the end-to-end time. The slots reserved for the producer core are separate counters and may overlap with the above categories. The SimX cycle is the difference between the time before the host starts and the time when the waiting event is returned, comparing the two levels of width of the same backend.

## Reproduction

Run from the root directory of the repository. The first two Python commands reconstruct the end-to-end and block-by-block results from the original logs. The third command aligns this round with the eight warps of the previous round, and compares all the recorded device events for both the four-warps and the start-to-idle process. Analysis is performed using Python 3.10+, and plotting is done with Matplotlib. The `--plot` can be omitted.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_w2
python3 "$p/analyze.py" "$p/results"
python3 "$p/tile_service.py" "$p/results" --plot
python3 "$p/width_sweep.py" "$p/results"
```

When running the device from scratch, first build a four-warp application, a dual-core DPI model, and an observer using [Explanation of the previous iteration's results](../eight_heavy56_w4/README.md#reproduction). Then, execute the following commands in the same Linux/WSL environment. `build.sh` will independently create the current iteration of the application, verify the old image summary, compile the new host, and perform two timing SimX runs. `run_rtl.py` will start an independent RTL process for each iteration, verify the device's idle state, and archive the results only after the host has read back the data.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_w2
out="$PWD/reproduced-eight-heavy56-two-warps"
bash "$p/build.sh" "$out"
python3 "$p/run_rtl.py" "$out" --jobs 2
python3 "$p/analyze.py" "$out"
python3 "$p/tile_service.py" "$out" --plot
python3 "$p/width_sweep.py" "$out"
```

The subsequent [Four or eight independent outputs per thread in RTL comparison](../eight_heavy56_ilp/README.md) fixed two consumption warps. We directly checked whether increasing the parallel computing within threads could make up for the lost time.
