# Two-layer GEMM on the two-core Vortex model

This pilot runs a small bias-free MLP. Each 64-row input tile passes through two real WGMMA tensor-core matrix multiplies. Let D be the input width. X has dimensions (64 × tiles) × D, W1 is D × 32, and W2 is 32 × 32. Both mappings compute H = FP16(ReLU(X W1)), then Y = ReLU(H W2). The weights and X are FP16, both GEMMs accumulate in FP32, and Y is FP32. There are no additional postprocessing FMAs.

## Mappings

- **Local** places one four-warp CTA on each core. The cores own alternating row tiles and finish both layers locally, using shared memory between them.
- **Split** places the first GEMM on core 0 and the second on core 1. One four-warp CTA on each core processes the whole input stream. A two-slot software queue, one READY and one ACK round per tile, sequence-tagged flags and fences protect the handoff. Both cores use the TCU. The input K-step loop uses a single staged operand buffer and DXA transfers. This is a new paired workload, so comparisons use its own local baseline.
- **FP32 row-major interface** sends the first accumulator tile (8 KiB). The second core performs ReLU, rounds the hidden activation to FP16 and stages it for its own GEMM.
- **FP16 panel interface** sends a 4 KiB hidden activation. The producer applies ReLU, rounds to FP16 and stores two consecutive K panels directly from the accumulator fragment. The second core copies each incoming panel into its WGMMA A operand buffer. Its local baseline uses the identical panel format and producer epilogue.

## Validation and timing

Both mappings use the same binary per shape/interface. They use the same grid, explicit KMU placement, CTA size and per-CTA local memory allocation. The host independently generates the input and calculates every output, checks actual core IDs, tile counts, both final READY/ACK generations and final contents of both ring slots. It reports a hash of the complete Y matrix. This dataset uses signed small integers divided by 16. The CPU can exactly accumulate the first product in integer arithmetic and round the hidden value through software FP16. Each mapping starts in a fresh process.

Stock timing SimX uses the MCYCLE difference around the completed kernel launch. Both cores must have matching clocks and nonzero TCU counts. On Verilated RTL with DPI arithmetic, elapsed device cycles are RUN_END (busy=0) minus RUN_BEGIN in the long-stream observer. LONG_SCAN counts cycles with at least one bank scanning. The RTL host prints a zero placeholder for the unsupported SimX counters. Use the observer for RTL time. Its per-output-tile breakdown assumes 128 output columns in the older workload, so this pilot uses only its launch/idle and scan fields. CPU reference, host transfers and compilation are outside both timing windows.

## Reproduce

From this directory under Linux/WSL, use the prebuilt Vortex project toolchain and two-core SimX/RTL models from the existing Project 20 experiments.

```sh
bash run.sh build
bash run.sh simx 16 1
bash run.sh rtlsim 8 1

CHAIN_PACKED=1 bash run.sh build
CHAIN_PACKED=1 bash run.sh simx 16 1
CHAIN_PACKED=1 bash run.sh rtlsim 8 1

CHAIN_INPUT=192 bash run.sh build
CHAIN_INPUT=192 bash run.sh simx 16 1
CHAIN_INPUT=192 bash run.sh rtlsim 8 1
python3 summarize.py
```

The default input width is 32. The bounded shape sweep supports 32, 64, 128, 192 and 256. Each shape has its own build directory. The generated CSV contains complete, verified local/split pairs with a common output hash. A larger polling count indicates that the selected core spent longer waiting to enter the next tile. It does not isolate a pure stage service time.

## Measured results

At 16 tiles on timing SimX, the per-tile split/local cycle ratios for input widths 32, 64, 128, 192 and 256 are 1.662, 1.470, 1.242, 1.100 and 1.143. The FP32 interface is used throughout this sweep. At width 192 the split producer and consumer recorded 24,647 and 24,559 polling cycles. Extending this shape to 64 tiles produced a 1.064 ratio.

Eight-tile RTL replays gave 151,723 local versus 766,571 split cycles at width 32, and 222,664 local versus 857,433 split cycles at width 192. L2 scans were active for 540,157 and 583,489 cycles in those split runs respectively, versus zero in both local runs. These are observed activity windows. Each final device output and both generations of the ring state passed CPU-side checks.

The optional FP16-panel interface was evaluated on SimX. At width 32 and 16 tiles, it gave 194,724 local versus 310,817 split cycles. The producer waited 2,421 cycles while the consumer waited 219,430 cycles, indicating that moving the full activation, cast and packing moved the dominant wait to the other side. Some additional 16-tile RTL or FP16 RTL split runs hit the five-minute exploratory cutoff. Those partial traces are retained as timeout logs and excluded from comparisons.
