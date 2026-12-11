# Placing producer and consumer CTAs with the SimX KMU

In the independent SimX build of Vortex v3.0, the host can specify the target cores for GEMM CTA and ReLU CTA per kernel launch. The order of the two types of core numbers is determined by the device-side core number, the number of TCU instructions per core, and the CPU value. The used `kernel.vxbin` is the same byte-for-byte as in the previous dual-core experiment (SHA-256 is `e2e0c3669a4fb422917f6dca3cbae9738348fcaabd6f222c767256ee1a9db72f`).

## Control Interface

Block 0 of the device kernel always performs GEMM, while Block 1 always performs ReLU. The host experiment program accepts either `default`, `0,1`, or `1,0`, where the two numbers represent the GEMM kernel and the ReLU kernel, respectively. Multiple parameters indicate that they should run sequentially on the same device, with the same loaded module. Each round resets the output and queue contents, and the performance count is calculated as the difference between before and after the next start.

The host sends DCR writes and kernel launches in sequence through the existing CP batch command interface. The new SimX register `VX_DCR_KMU_CTA_PAIR` is located at `0x024`. The lower and upper 16 bits store the target core ID plus one for block 0 and 1, respectively. The KMU takes away the values that are not in use at the start and clears them. During allocation, the original channel readiness conditions and credit checks of the target core are used. When the target core is temporarily unavailable, the CTA waits for that core. If not set, the original rotation rules are used.

This interface supports launches with one CTA per dimension, without multi-CTA clusters. The two target cores must be different. Other grids, with no valid mapping or illegal original register values, will use the default scheduling. The experiment host entry will reject parameters that are not supported. The implementation layer for this verification is SimX. The upstream submission is set to `7fe19369587c087f902c3e2bc2add612aa910a95`.

## Placement and Computational Results

The matrix is M=256, N=128, with K∈{64,256}. Each split launch consists of 16 64×32 tiles. The configuration includes the front-end FP16 inputs, FP32 accumulation and output, DXA, TCU, shared L2, dual slots, and a closed private D-cache. The TCU counts in the table are arranged according to **Physical Core 0 / Core 1**, and the core numbers come from the actual executions of `vx_core_id()` within each CTA.

| Placement request | Actual GEMM core | Actual ReLU core | TCU issues at K=64 | TCU issues at K=256 |
|---|---:|---:|---:|---:|
| Explicit 0,1 | 0 | 1 | 8,192 / 0 | 32,768 / 0 |
| Explicit 1,0 | 1 | 0 | 0 / 8,192 | 0 / 32,768 |
| The next round after the swap is the default round. | 0 | 1 | 8,192 / 0 | 32,768 / 0 |

For each K and seed (1, 2026), the process is executed sequentially in the same process: default → 0,1 → 1,0 → default → 1,0. There are 20 splits performed. Each time, it is checked that both stages have completed 16 tiles, all 32,768 ReLU outputs, the 4,096 original GEMM values in the last two slots, and the ready/ack sequence numbers. All errors are counted as 0, and the output hash for each K/seed is the same as the original baseline. Two more runs of the default dual-core fusion are performed; the splits and fusion cycles obtained from the first default start of the new process reproduce the previous records. The consecutive start cycles are listed in the CSV file. This experiment is used to verify the kernel placement and correctness.

## Reproduction

Run from this directory in the WSL/Linux environment where the fixed-version Vortex project has been built. The script creates separate source code and build directories for the `$PROJECT20_WORK_ROOT/kmu-placement-v3/vortex`. The default working directory is `$HOME/cs254a/project20`.

```bash
bash run.sh /tmp/project20-kmu
python3 verify.py results
```

The first command is used to build, run, and verify the new results. The second command is used to verify the data in this directory separately. After the build is completed, you can directly select the core number and start them in sequence according to the given order.

```bash
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
build="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
cd "$build/tests/regression/spatial_gemm"
LD_LIBRARY_PATH="$build/sw/runtime" VORTEX_DRIVER=simx ./spatial_gemm split 64 1 1,0 default
```

[KMU Modification](kmu.patch)  ·  [Host Placement and Verification Modifications](spatial_host.patch)  ·  [22 rounds of results](results/measurements.csv)
