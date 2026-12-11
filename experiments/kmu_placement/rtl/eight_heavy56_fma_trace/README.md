# Where do FMAs stall with two consumer warps?

[The previous round](../eight_heavy56_ilp/README.md) Measured, When processing a batch of outputs using one warp process, Adjacent FMAs on the same launch slot are typically spaced apart by about 19.5 Periodic retirement. The number of independent outputs per thread has been increased from four to eight. The retirement interval remains almost unchanged. This iteration retains the original procedures and input data. The internal signals of the dual-core RTL are used to track each dynamic FMA operation.

Core 0 performs GEMM, while Core 1 performs ReLU and 56 consecutive FP32 FMA operations per element. M=N=128, K=256, with a total of eight output tiles. Two warps × four elements, and two warps × eight elements are used as the main comparison. Four warps × four elements are used to observe how increasing the number of warps affects the overall throughput of the consumer cores. All three groups reuse the original device, host image, and Verilated model; only the simulators with observers are re-linked in separate directories. Scalar FPUs and tensor dot products use the DPI backend.

## Results

**The writing of floating-point exception flags within the same warp is controlled serially by the scoreboard.**: The four and eight accumulators are independent of each other, but each FMA declares to write to the same `fflags`. At the two dual-warp working points, all FMA instructions that have reached the head of the queue but cannot be executed only encounter this flag bit conflict. Normal register conflicts and insufficient execution unit credits are both zero. Each FMA reaches the FPU entry in 11 cycles, from receipt to retirement. [Per-frame Team State](results/head_states.csv) · [Stage Delay Distribution](results/stage_latency.csv)

The first three items in the table are the non-overlapping decompositions of the issue intervals for adjacent slots, with averages taken over dynamic FMA pairs within the same batch. Waiting for different warps can occur within the same device cycle. The last column uses all active slots, and the time is taken as the union of the retirement intervals at the beginning and end of each batch of FMA operations, divided by 28,672 warps of FMA operations.

| Consumer warps × independent elements | Next FMA has not reached queue head | Waiting only on `fflags` at queue head | Issue handshake | Mean same-slot issue interval | Compute-batch cycles per warp FMA |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 × 4 | 6.911 | 11.587 | 1 | 19.498 | 9.863 |
| 2 × 8 | 3.447 | 15.052 | 1 | 19.500 | 9.806 |
| 4 × 4 | 6.814 | 12.174 | 1 | 19.988 | 5.188 |

The Eight-Element version allows the next FMA to reach the queue head approximately 3.46 picoseconds earlier. The time taken to release the flag also increases by approximately 3.46 picoseconds. The average retirement interval for the same slot is 19.498 and 19.499 picoseconds. Comparing two warps with 28,544 and 28,608 pairs of adjacent FMA within a batch, the latter never managed to fire before the former retired. In these two groups, 21,504 and 25,088 pairs directly observed the write-back PC of the previous FMA being released at the retirement time. In the comparison of four warps, the same warp still faces this constraint, while work from different warps can proceed in an alternating manner. [Launch Interval Decomposition](results/issue_intervals.csv) · [Retirement and Release Alignment](results/fflags_timing.csv) · [Per-core batch throughput](results/core_rate.csv)

Taking the tile 4 with two warps × eight elements as an example, the second FMA was decoded at frame 407,559, and reached the head of the scoreboard team at frame 407,561. The previous FMA retired at frame 407,570; this FMA became ready and fired at frame 407,571, was received by the FPU at frame 407,578, and retired at frame 407,589. All static PC continuous pairs of FMA pairs, with no intermediate loop control instructions, have the latter becoming ready before or after the previous FMA has completed decoding. This allows us to distinguish between instruction supply and waiting time after reaching the head of the team. [Item-by-item timestamps](results/timeline_sample.csv) · [Cyclic-controlled instruction decoding](results/frontend_intervals.csv)

![Measured time lines for four consecutive FMA operations in the same warp](results/same_warp_timeline.png)

**Check.**   The three groups were all emptied normally. They each reproduced 660,314, 663,522, and 620,184 end-to-end cycles. All output, two-slot, and flag checks passed. Each group was paired with 28,672 full 32-lane warps for FMA. After re-linking, the 121,606 / 114,750 / 115,150 device events from the original observer were consistent with their respective previous archives. In the initial test, it was found that the head PC was taken from the register input, so the locked output PC was used instead. All tables above use the results of the corrected re-execution. [2 × 4 Verification](results/verify_w2e4.json) · [2 × 8 Verification](results/verify_w2e8.json) · [4 × 4 Verification](results/verify_w4e4.json)

These measurements have identified any issues or delays in the current design. To estimate the benefits of relaxing these constraints, it’s necessary to conduct separate implementations and tests. Another approach is to allow multiple arithmetic instructions with the same warp to be executed simultaneously. This ensures that the correct order is maintained when explicitly reading or clearing floating-point flags, as well as when changing the rounding mode.

## Signals and Counting

| Observation point | Hardware event at timestamp |
| --- | --- |
| Scheduling, Instruction Fetching, and Decoding | The warp scheduler writes the PC to the output buffer. The instruction queue receives requests, the instruction port receives requests, and the instruction response is handed over to the decoder. The decoding feedback unlocks the corresponding warp. |
| Scoreboard leader, ready, launch | Observe the current leader of the team, the registered emitters, and the actual arbitration handshake. Also, record the status of the general registers, special registers, and the execution unit queue. |
| Operator collection, distribution | The collector receives the instructions, completes the last register read, and passes the operand packet to the dispatcher. These moments are used to distinguish between the actions described on the scoreboard, namely those that are considered “launchable” and those that have actually been completed. |
| FPU receives, retires | The FPU unit accepts the requested handshake, and this 32-lane instruction is completed on the original submission probe. |

Match each observation point of each instruction with the original submission records, based on physical warps, slot numbers, PC, and execution order. **Single Instruction Delay** represents the time between two stages; **same-slot spacing** represents the time difference between two adjacent FMA operations that pass through the same stage. The intervals are only sampled within the same batch of 56 calculations in the same warp; gaps caused by processing another tile or another batch of data are excluded separately. Execution across multiple warps is allowed to overlap.

The “`fflags`” here refers to the RISC-V floating-point exception flags. Vortex's `VX_decode.sv` function is marked as a write operation to the special register `XREG_0`. When the dynamic rounding mode is used, it is also marked as “Read `XREG_1`”. In `VX_scoreboard.sv`, any read or write operations to a particular register involving the same warp will be checked to see if the register is already in use. When this command is executed, the bits that need to be written will be retained. These bits will be released once the write operation is completed. The probes also recorded signals such as conflicts between special registers and ordinary registers, an approaching queue full condition in the execution unit, as well as writebacks to the PC after memory releases occurred. The probe is taken from the output terminal of the first storage device in the scoreboard team. [Backend Probes](prepare_observer.py)  ·  [Front-end Probes](front_end.py)

## Reproduction

Execute from the root directory of the repository using Python 3.10+. The analysis requires the probe logs, verification records from this directory, as well as the complete submission trace, disassembly, and device results of [The previous round](../eight_heavy56_ilp/results).

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_fma_trace
python3 "$p/analyze.py" "$p/results"
python3 "$p/frontend_timing.py" "$p/results" --plot
```

When running from scratch, prepare the Vortex v3.0 WSL/Linux environment, device images, and a dual-core RTL build using [Last round of reproducibility explanation](../eight_heavy56_ilp/README.md#timing-and-reproduction). The following script retains the model objects of this build and only relinks the simulator drivers. The three-way RTL can be run in `--jobs 1` serial mode.

```bash
p=experiments/kmu_placement/rtl/eight_heavy56_fma_trace
out="$PWD/reproduced-eight-heavy56-fma-trace"
python3 "$p/prepare_observer.py"
python3 "$p/run_rtl.py" "$out" --jobs 3
python3 "$p/analyze.py" "$out"
python3 "$p/frontend_timing.py" "$out" --plot
```
