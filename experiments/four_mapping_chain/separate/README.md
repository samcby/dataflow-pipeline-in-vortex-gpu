# Arch 1 on the two-layer MLP

The input generator and CPU reference match [dual_gemm_chain](../../dual_gemm_chain). The device executes six kernel launches in order.

| Layer | First launch | Second launch | Third launch |
|---|---|---|---|
| 1 | Pack X and W₁ into GEMM panels | Compute raw FP32 C₁ and store it to global memory | Read C₁, apply ReLU and write row-major FP16 H |
| 2 | Pack H and W₂ into GEMM panels | Compute raw FP32 C₂ and store it to global memory | Read C₂, apply ReLU and write FP32 Y |

Each launch uses two four-warp CTAs. The build stages the project's original `pack_inputs`, `gemm_raw` and `relu_only` kernels from [unified_eval](../../unified_evaluation/unified_eval/kernel.cpp). The first independent ReLU kernel also converts the activation to FP16 for the second GEMM. All pack and compute passes run on the GPU. Both GEMMs use original Arch 1's DXA double buffer. Each execution checks placement, raw C₁, rounded H, raw C₂ and final Y against the paired reference. A cross-run output hash identifies the input and numerical workload.

SimX checks that the two cores report the same MCYCLE delta for each launch and counts that delta once. The RTL observer measures each launch from RUN_BEGIN to RUN_END with busy=0, including its final drain. The `device_cycles` column sums all six launch intervals. For RTL, `between_launch_cycles` reports the five gaps on the monotonic observer clock, including dispatch and configuration. The `first_launch_to_final_idle` column includes those gaps. Host input preparation, input uploads, checks after the final launch and compilation are outside these intervals.

From the existing Project 20 WSL environment, run:

```sh
bash run.sh build
bash run.sh simx 8 192 1
bash run.sh rtlsim 8 192 1
python3 summarize.py
```

Arguments after the backend are output tile count, input width and random seed. Each tile covers 64 rows; both the hidden width and output width are fixed at 32. The run records a compact device phase summary and validation result in [results](results). The RTL log also contains raw device observer output. Device arithmetic uses the existing RTL model's DPI backend.
