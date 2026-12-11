# Paired releases in a dependent two-GEMM chain

This control runs the same two matrix multiplies, ReLU operations, and FP16 input conversion in the local and split mappings. The local mapping assigns whole output tiles to the two cores and keeps the FP32 intermediate in local shared memory. The split mapping assigns one GEMM to each core and transfers each complete FP32 tile through a two-slot global-memory queue.

For tiles T0/T1, the producer writes both payloads before one release-fence round per participating warp, then publishes separate READY sequence numbers. The consumer still acquires each tile individually. After it finishes both, it orders the pair and publishes separate ACK sequence numbers. Each slot is protected against premature reuse. With only two slots, publishing and acknowledging in pairs can also delay the first tile of a pair and the next pair's start.

The pinned sources in `src/` are the compiled experiment. On the existing Project 20 WSL setup use:

```bash
bash run.sh build
for n in 8 16; do
  bash run.sh simx "$n" 1
  bash run.sh rtlsim "$n" 1
done
python3 summarize.py
```

The host verifies every final output against a CPU reference, both slots' final payloads, final READY/ACK generations, the two core IDs, and stage tile counts. SimX checks positive TCU issue counters and equal device-clock measurements on both cores. RTL uses the observer's launch-to-idle interval. Its host-side zero cycle/TCU fields identify disabled counters. Compare split against local within the same build. Modifying the split kernel changes the code image and can shift the absolute local baseline slightly.

## Measured results

| Backend | Tiles | Local cycles | Paired split cycles | Split / local |
|---|---:|---:|---:|---:|
| Timing SimX | 8 | 109,418 | 206,564 | 1.89× |
| Timing SimX | 16 | 209,784 | 406,982 | 1.94× |
| Verilated RTL | 8 | 150,986 | 616,725 | 4.08× |

All three pairs produced identical output hashes between mappings and passed the CPU, placement, payload and flag checks. At eight tiles the split RTL run recorded 368,387 L2 scan-active cycles, 59.73% of its elapsed cycles. These windows can overlap useful work. The initial 16-tile RTL split attempt reached the 300-second wall-time cap. There is no matched 16-tile RTL result.

The eight-tile RTL split executable completed the CPU/queue checks and emitted `RUN_END busy=0` and `PASSED!`. Its shell wrapper encountered an EOF while exiting after writing the result log because the log filter was being revised. The final script passed `bash -n` and a subsequent eight-tile SimX run. The scan counter was captured from the same RTL run into `results/rtlsim_split_t8_s1_scan.txt`.
