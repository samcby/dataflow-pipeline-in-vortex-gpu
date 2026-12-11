# Arch 3: two-layer MLP on dedicated warps

Each core owns alternating 64-row output tiles. One persistent six-warp CTA per core runs both layers, completing the same per-element operations as the two-layer chain reference.

| Warps | Work |
|---|---|
| W0–W3 | Both GEMMs on the TCU, accumulating in FP32. An 8 KiB local output slot holds each completed tile. |
| W4 | DXA prefetch of the first layer inputs/weights and second layer weights. A pair of shared operand slices allows loading to overlap the running GEMM. |
| W5 | First-layer ReLU and FP32-to-FP16 conversion into the two K-step panels needed by the second GEMM. After the second GEMM, ReLU and FP32 output stores. |

The two input slots use a ready/reuse barrier pair each. Four GEMM warps and W5 use a separate pair to publish and release the output slot at each layer. GEMM 2 awaits the complete FP16 hidden panel before its first read. The final ReLU and stores for one tile may overlap GEMM 1 on the next local tile. SMEM per CTA is 18 KiB: 6 KiB of input slots, 8 KiB for FP32 layer output, and 4 KiB for FP16 hidden panels. This adaptation gives W5 the full intermediate epilogue including software conversion, a workload absent from the original plain-ReLU experiment. No inter-core payload traffic or fence is required by this mapping.

The host uses the previous two-GEMM pilot's input generator, CPU oracle, M×32 row-major output and KMU placement. The same shape and seed generate the same inputs in all mappings. Checks cover each output, core IDs, tile totals and untouched cross-core queue. Timing SimX also checks both cores' MCYCLE readings and TCU activity. On RTL read total cycles as RUN_END (busy=0) minus RUN_BEGIN. The host prints placeholder zeroes for SimX-only counters in RTL logs. The observer's geometry-dependent tile trace is unused.

From this directory in the Project 20 WSL environment, run:

    CHAIN_INPUT=192 bash run.sh build
    CHAIN_INPUT=192 bash run.sh simx 8 1
    CHAIN_INPUT=192 bash run.sh rtlsim 8 1

Raw output is written to results/k192/ for these examples. The selected first layer width must match the build used for the run. Timings exclude host preparation and CPU validation.
