# WSL setup and baseline experiments

The build and reproduction commands for the current repository can be found in [README](../README.md#reproduce). The following notes retain the original work records from the WSL environment.

Update date: 2026-10-23. This document serves as a guide for technical handover procedures, not a course proposal.

## 1. Scope and verified baseline

Objective: To prepare a reproducible running foundation, source code basis, and evaluation methods for the CS254A Project 20 “Dataflow Pipelines on Vortex” proposal. Currently, only the environment and testing of the upstream examples are established; no new pipelines are implemented, nor is the Vortex RTL/SimX modified.

2026 - 10 - 23 Results of the on-site inspection:

- Codex Desktop can invoke `wsl.exe` via PowerShell. The initial execution returns `Wsl/E_ACCESSDENIED`; after leveraging tool privileges escalation, it is possible to execute Linux commands, access GitHub, install dependencies, and build.
- Actual usage of the distribution: `Ubuntu-22.04`, Ubuntu 22.04.5 LTS, WSL2, user: `root`.
- There is also another distribution, `Ubuntu`, based on Ubuntu 24.04.1 LTS. The user is `samcby`. This is another set of file systems; do not mix their paths.
- Neither of the two released versions found the previously recorded `/tmp/cs254a_lab2`; the Windows course files remain intact. This does not mean that the previous Lab 2 source code or build directories have been restored.
- The necessary system development packages have been installed, and the v3.0 source code, sub-modules, RV32 toolchain, third-party libraries, and the kernel/runtime foundation have been completed.
- The status of the environment and baseline tests, commands, exit codes, and log locations can be found in [baseline_state.json](../results/baseline/baseline_state.json).

Current state of this round: `setup`, `smoke`, `measure`, `trace`. All four stages have been completed. There is no need to migrate to another window for access/construction capabilities; it is also possible to continue on the path below in WSL Codex.

| Run | Instructions | Device cycles | Result |
|---|---:|---:|---|
| Default Configuration Demo | 2,444 | 6,529 | PASSED |
| Default configuration for SGEMM 32×32 | 48,400 | 115,058 | PASSED |
| DXA+WGMMA Single Buffer, 128×128×64 | 9,160 | 39,932 | PASSED |
| Dual-buffer configuration with the same parameters | 11,640 | 41,970 | PASSED |

The WGMMA versions run at perf class 7/16/11. The number of instructions and cycles for each of the three acquisition categories are exactly the same. The number of off-buffer requests is 4,699 (read: 3,636 / write: 1,063); for double-buffering, it is 5,190 (read: 3,882 / write: 1,308). The cycle increase for double-buffering is approximately 5.1%. This is an observation based on the configuration/input, and a causal analysis has not been completed. Therefore, it cannot be generalized that double-buffering is always slower.

DXA trace test passed. The exported JSON has been checked for decompression, parsing, and inclusion of instruction slices. Visual inspection with the Perfetto UI is pending. [DXA trace](../archive/logs/baseline/trace_20261023T205131Z/dxa.perfetto.json.gz)

The upstream source code controlled by versions has not been modified. In `third_party/cocogfx`, there are build products such as `.o`, `.a`, and `.depend`. Therefore, `git status` will report that this submodule contains untraced files; do not mistake this false report for changes to the design source code.

Table of Contents:

| Purpose | Path |
|---|---|
| Windows Data, Scripts, and Execution Records | `D:\UCLA_Master\CS 254A\project` |
| The paths of the same directory in WSL | `/mnt/d/UCLA_Master/CS 254A/project` |
| Independent persistent working directory | `/root/cs254a/project20` |
| Vortex Source Code | `/root/cs254a/project20/vortex` |
| Ordinary RV32 Construction | `/root/cs254a/project20/vortex/build32` |
| WGMMA Measurement Construction | `/root/cs254a/project20/vortex/build32-wgmma` |
| Small-scale DXA trace construction | `/root/cs254a/project20/vortex/build32-dxa-trace` |
| Specialized toolchain | `/root/cs254a/project20/tools-v3.0.1` |

The last two build directories are created by the corresponding script phases; whether they have been run or not is determined by the status files. The source code and build files are placed in Linux paths without spaces. Windows paths are used for sharing materials and logs. Do not use `/tmp` to save the unique source code or toolchain.

## 2. Fixed Version

- Repository: <https://github.com/vortexgpgpu/vortex>
- Tags: `v3.0`
- Actual Source Code Submission: `7fe19369587c087f902c3e2bc2add612aa910a95`
- The submitted `VERSION`: `VORTEX_VERSION=3.0`, `TOOLCHAIN_REV=v3.0.1`.
- Installed components: LLVM, riscv32 GNU, libcrt32, libc32, Verilator. POCL, HIP, Triton, Yosys, or OpenSTA are not installed for this project.
- Actual tool versions used: Clang 20.1.8, RISC-V GCC 12.2.0, Verilator 5.050. The actual tool versions are determined based on the actual binary outputs, and cannot be inferred from descriptions of previous releases.

Local Lab 2 is a v2.3 project. Do not apply its patches, old macro names, or `source ci/toolchain_env.sh` processes to this project. v3.0 uses the tool paths and TOML-generated configurations saved in the respective build directories.

## 3. Continue from Windows or WSL

Enter the correct release version from PowerShell:

```powershell
wsl -d Ubuntu-22.04 -u root
```

Upon entry, first check:

```bash
cd /root/cs254a/project20/vortex
git rev-parse HEAD
git status --short
cat VERSION
cat AGENTS.md
```

All tests are executed from the configured build directory. The scripts in the course directory can be called from WSL:

```bash
python3 '/mnt/d/UCLA_Master/CS 254A/project/bootstrap_v3.py' --phase smoke
```

Script Phase:

| Stage | Action |
|---|---|
| `setup` | Install system dependencies, retrieve the fixed source code, install five precompiled components, build third-party libraries and the kernel/runtime. |
| `smoke` | Execute upstream SimX `demo` and `sgemm -n32` commands. |
| `measure` | Running existing single/buffered versions in independent WGMMA constructions, collecting metrics for memory, DXA, and TCU respectively |
| `trace` | Run a small-scale `dxa_copy -d1` debug trace in standalone construction, and convert it into Perfetto JSON format. |

Execute the unfinished stages in sequence. After each stage is completed, check the status and logs. Do not run these stages concurrently, as they will update the same status file.

```bash
python3 '/mnt/d/UCLA_Master/CS 254A/project/bootstrap_v3.py' --phase measure
python3 '/mnt/d/UCLA_Master/CS 254A/project/bootstrap_v3.py' --phase trace
```

`setup` requires a root account, as it involves apt package installation. Continue with the testing phase after completing the setup; do not download again. Do not perform any recovery operations that may overwrite the modified source code.

The script writes each command, working directory, exit status, and original output to `project/logs/`; `baseline_state.json` records the latest status and cumulative steps. If it fails, it first reads the last part of `.log`, repairs the actual cause, and then continues. The current script is only an environment/example running aid, not the final experimental framework.

`environment_verified.json` stores the tool version, source code/submodule status, and configuration verification information. The first trace check failed due to an error in the auxiliary script assumptions, marking it as `PASSED!`. The JSON top-level was an object, causing an error. The actual example output is `PASSED`, and the export format is an array. The auxiliary script has been corrected to the actual format, and the old logs are retained. The last trace phase was successful. These errors do not belong to the Vortex kernel calculation failures.

Discovered document parameter issue: The SGEMM smoke example for AGENTS is set to `-n10`, but the local requirement `sgemm` requires the matrix size to be divisible by the default 4×4 block size. Therefore, this input is rejected. The script uses `-n32` instead; the original failure log remains, and the upstream computation code has not been modified.

## 4. Repository conventions

Follow the rules of `AGENTS.md` and its subdirectories in the fixed submission.

1. Use the out-of-tree build; the generated script and Makefile are located in the build directory.
2. Different main configurations use separate build directories. After modifying the Makefile, TOML, and the build directory structure, re-run `configure`. Ensure that the generated files have been updated before testing.
3. The hardware configuration is based on `VX_config.toml`/`VX_types.toml`. Prefixes like `VX_CFG_` are used for macros. Both the application and the simulator must use matching configurations.
4. Performance comparison using normal timing SimX; the cycles of `SIMX_FUNCTIONAL` do not have performance significance.
5. SimX's modules can only communicate through bound channels; they cannot directly read or modify internal states across modules.
6. When altering the queue depth, arbitration, cache, or pipeline timing, arrange corresponding SimX/RTL models and parity verification accordingly.
7. `rtlsim` is used for processor RTL iteration; the full AFU integration verification follows the `xrt` path. The SimX PASS cannot prove that the RTL or FPGA integration is successful.
8. Do not manually modify the upstream perf/synthesis golden baselines, and do not conceal problems by relaxing the error threshold.

## 5. Project Requirements and Scope of Research

Original materials in the current directory: `project20.pdf`, WASP HPCA 2024 PDF, Kitsune TACO 2025 PDF.

The normal objectives of the course project include:

- Load → GEMM → Activation: The sequence of the three v3.0 kernels is the baseline.
- intra-core warp-specialized pipeline; shared memory tile queues and asynchronous barriers.
- Cross-core queues, use of hardware atomics, and support for KMU-based phase CTA placement.
- Memory traffic, Tensor/DXA activity, and end-to-end latency studies.
- Clearly distinguish between replicating the original paper's mechanism, adapting to Vortex, and adding new content.

Cross-core queue/KMU placement is already included in the delivery requirements and cannot be treated as a stretch goal directly. Complete automatic compilers, register file queues RFQ, stage-based dynamic register allocation, and CGRA are not currently promised; it is necessary to confirm with the professor the depth of WASP reproduction and the RTL delivery boundaries.

Research question: When does the locality and execution overlap benefits of tile-based pipelines offset the costs of synchronization, queues, and resource partitioning? Key variables include tile size, queue depth, warp/core allocation for each stage, as well as intra-core/inter-core communication.

## 6. Mechanisms verified in the source

Priority reading: `tests/regression/sgemm_tcu_wg_dxa/{main.cpp,kernel.cpp,common.h,Makefile}`, and tracking `sw/kernel/include/{vx_dxa.h,vx_barrier.h,vx_tensor.h}`.

In the fixed submission of the actual local source code:

- The default path is single buffering: initiating DXA, waiting for handling, WGMMA calculation, releasing buffer.
- Existing `DXA_DOUBLE_BUFFER` macropath: two sets of A/B buffers, two barrier slots, switching between barriers using pointers and barrier IDs, prefetching the next K tiles.
- The first warp emits DXA, but still participates in the computation. This is a WASP-style phase division, where there is an existing software prefetch pipeline, not an independent loader/consumer warp.
- Set the active warp count of CTA to the host. `ISSUE_WIDTH` Because WGMMA executes in a warpgroup-based manner. When adding a new independent loader warp, this constraint must be analyzed; only one warp can be inserted at a time. `if` Branch.
- The double-buffer design increases the usage of LMEM, which may reduce the residence time of CTA. The source code comments also describe historical performance issues related to register overflow and stack access; these comments should only be used as debugging clues and cannot be considered as actual conclusions from this project.

The online reading described above only mentions the default single-buffer branch; the locally detected source code confirms the existence of a dual-buffer branch. The subsequent implementation will be based on the locally submitted source code.

## 7. Definition of the current example measurement

`measure` phase uses the existing WGMMA+DXA configuration from the repository CI as a basis:

- RV32, 1 core, 32 threads/warp, 8 hardware warps, issue width 4.
- Enable TCU, WGMMA, DXA; `WGMMA_NRC=16`.
- Each of the ALU/LSU/FPU has 1 block; the remaining resources will be verified according to the generated configuration.
- Input: fp16, Output: fp32; Matrix: `M=N=128, K=64`.
- Both versions only change the software macro, `DXA_DOUBLE_BUFFER`. However, this macro will change the LMEM requirements per CTA, so it is necessary to record the impact on residency/resources as well.

Actual perf class from local `VX_types.toml`: memory=7, TCU=11, DXA=16. In some old documentation/CI parameters, `--perf=6` refers to L3 class, which cannot be used as a DXA metric.

This set of measurements is merely a single/bidirectional comparison with the upstream GEMM example. It does not represent the complete load/GEMM/activation operator chain. It is not the result of the WASP simulation, nor is it the final speedup of the project.

## 8. Evaluation methods and subsequent design

Final comparisons include at least the following: three sequential kernels, a conventional fusion kernel, an in-kernel warp-specialized pipeline, and a cross-kernel pipeline + placement.

First, clarify the semantics of `Y = ReLU(A B)`. Determine whether the independent load of the kernel involves staging, copying, or layout transformation. Avoid artificially increasing work to exaggerate the benefits of the pipeline. The output tile from GEMM must complete the K-reduction before being passed to the activation.

It records errors related to data accuracy, the cycle time of entire devices (including filling/emptying/synchronization operations), throughput of tiles, external read/write operations, activities of TCU/DXA units, queue occupancy, and wait times for empty/full queues. The host clock cannot replace the periodic operations of analog devices. Multi-core cycles cannot simply add up the counts of all cores together.

The cross-core queue must specify the payload, slot ownership, serial number, publication/acquisition order, consumer L1 visibility, termination conditions, and resource residency guarantees. Small buffers on global addresses are not guaranteed to reside at L2; cache and off-chip traffic should be measured. Avoid deadlocks caused by producers occupying resources while consumers do not reside there.

WASP: Focus on reading §III (Stage Naming, Mapping/Scheduling, RFQ, TMA) and §IV (Stage Extraction and Synchronization). Manual warp specialization is just a part of it.

Kitsune: Focus on reading §4.1 (Queue/Memory Consistency), §4.2 (Heterogeneous CTA Scheduling), §5.3 (Load Balancing), and §6.7 (Ablation). The original design also utilizes heterogeneous CTA to reside in the same SM, rather than splitting operators across different cores.

Priority subsequent implementation: First, understand and measure existing single/double buffering. Then, design a two-stage minimum prototype with independent producer/consumer warps. After correctness and overlap are verified, add activation mechanisms, and then expand across cores.

## 9. Tools and references

- [v3.0 release](https://github.com/vortexgpgpu/vortex/releases/tag/v3.0)
- [AGENTS.md](https://github.com/vortexgpgpu/vortex/blob/v3.0/AGENTS.md)
- [Installation](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/install_vortex.md) , [Simulation](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/simulation.md) , [Source Code Map](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/codebase.md)
- [Perfetto](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/perfetto_analysis.md): The actual script is `ci/perfetto.py`; the `vortex_perfetto.py` in the documentation is the old naming. The instructions/warp/cache events are not equal to the complete tile queue or request lifecycle. It is necessary to check whether there are any missing points.
- [Roofline](https://github.com/vortexgpgpu/vortex/blob/v3.0/ci/roofline.py): Use the memory profile; the peak values of the TCU must be explicitly specified. First, use fixed configurations and FLOP/cycle to avoid using the default platform bandwidth/any frequency as the native measurement.
- [Integrated/PPA](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/synthesis_analysis.md): Consider the area and pre-layout STA after clarifying the new RTL. Power consumption needs to be explained in terms of SAIF coverage and workload. The reduction in traffic is not a measured decrease in energy consumption.
- [RISC-V Specification](https://riscv.org/specifications/ratified/): A reference for the memory semantics of cross-core atomics/fence operations, which needs to be verified in conjunction with the Vortex implementation.
- [POCL](https://portablecl.org/), [HIP/chipStar](https://github.com/vortexgpgpu/vortex/blob/v3.0/docs/designs/hip_on_vortex_chipstar.md), [Triton](https://github.com/triton-lang/triton): Background/Subsequent interface choices. Currently, the native C++ kernel is the most convenient for controlling dedicated intrinsics. Do not assume that the upstream Triton directly supports Vortex, or that the current HIP/SPIR-V path can expose DXA/WGMMA/barrier.

## 10. Tasks assigned to WSL Codex

> Please read `/mnt/d/UCLA_Master/CS 254A/project/WSL_GUIDE.md`, `baseline_state.json`, and `/root/cs254a/project20/vortex/AGENTS.md` first. This project starts with the submission of `7fe19369587c087f902c3e2bc2add612aa910a95` and the toolchain `v3.0.1`. First, review the existing logs, continue with the unfinished smoke/measure/trace stages, and do not rebuild the already completed installations. Keep Lab 2 and the existing source code. The current goal is to obtain the feasibility, baseline, and synchronization design basis required for the proposal; no formal proposal will be generated for now, and large-scale implementations across cores or compilers will not begin. Clearly report the measured results, unverified content, and the next batch of minimum work.

## 11. Limited exploration before the proposal and the current stopping point

Users have clearly requested that only preliminary exploration be carried out at this stage, to determine research directions, expected outcomes, and subsequent plans. The entire project will not be completed. Environmental preparations have been completed; the exploration will end after six new use cases are added. Independent warp phases, activation, cross-core queues, or RTL will not be automatically implemented further.

New experiment script `proposal_probe.py`: Reuses the same fixed source code and original configuration. Maintains M=N=128. Only adds single/bidirectional buffering once for K=32/128/256. For K=64, reuses the logs from the previous batch. No modifications are made to the upstream kernel, numerical criteria, or hardware implementation.

| K | Single-buffer cycles | Double-buffer cycles | Change with double buffering |
|---|---:|---:|---:|
| 32 | 27,147 | 25,878 | -4.67% |
| 64 (previous batch) | 39,932 | 41,970 | +5.10% |
| 128 | 69,488 | 68,974 | -0.74% |
| 256 | 119,311 | 121,628 | +1.94% |

All six new use cases have passed the upstream numerical checks. The upstream default ULP tolerance when changing K also varies according to its established function; the script does not allow any tolerance. The maximum errors for single/double buffering at the same K are consistent, being 2/3/5 ULP (K=32/128/256).

The results do not show a monotonic trend where longer loops result in better double buffering. Dynamic instruction overhead always exists; cache traffic and shared memory competition vary with input and scheduling. K also changes the loop length, input footprint, and addressing span, so the exploration cannot isolate the causal contributions of each factor. There is no verification across random seeds, configurations, or RTL generalizations.

Further verification in conjunction with local configurations: The current LMEM is 64 KiB, with 3/6 KiB per CTA. The maximum capacity of the dispatcher's LMEM slot is 8; 4 warps are used per CTA, and there are 8 warps in hardware. Therefore, the reduction in the number of resident processes due to double buffering cannot be directly attributed to a decrease in capacity. Independent recompiles of single/double buffering have the same direct stack storage, and there is no evidence of additional direct stack spill from double buffering.

The research question that currently supports the proposal is: How can we organize the operator pipeline, buffering, and resource allocation on Vortex, so that the benefits of overlap and locality outweigh the costs of management and competition? The expected outcome is to reduce the off-chip transfers of complete intermediate results, and to decrease the overall chain cycle on appropriate loads; a unified acceleration rate is not yet promised.

The subsequent checkpoints can be arranged in a relative order:

1. Define and complete the baseline and conventional fusion comparisons for the load/GEMM/activation three-kernel. Freeze the data types, sizes, and flow/cycle dimensions.
2. Implementing the manually partitioned kernel-level producer/consumer phases on SimX, verifying the buffer protocol, termination, and actual overlap.
3. Expanding the cross-core atomic queue and KMU placement, verifying data visibility and conditions for progress.
4. Compare the four types of execution methods, analyze the sensitivity of resource allocation for tile/queue/stage, and explain degenerate cases.

The stage allocation strategy or stage-aware scheduling can be used as a stretch mechanism. Cross-core queues and KMU placement remain the original project objectives. The exact semantics of the complete WASP compiler/RFQ, RTL coverage boundaries, and load kernel operations still require further guidance.

This dataset records the preliminary characteristics observed during the proposal phase. [Result JSON](../results/baseline/proposal_probe_results.json) · [Original Running Log](../archive/logs/baseline/proposal_probe_20261023T220813Z/)

## 12. 2026-10-28: Intra-core producer–consumer experiments

The user has authorized the analysis of existing tests and the conduct of further experiments. The stop point at the proposal stage is a historical record. The latest complete results can be found in [`experiments/pc_pipeline/RESULTS.md`](../experiments/pc_pipeline/RESULTS.md), and the machine-readable summary can be found in the same directory as `analysis.json`.

- Using the original submission and toolchain, an independent build of `build32-pipeline` has been added. The source code that is under upstream version control has not been modified.
- The new applications are `dxa_pc`, `sgemm_tcu_wg_pc`, `sgemm_tcu_wg_control5`, and `sgemm_tcu_wg_pc_mask`; the Windows directory retains the source code images, installation/running scripts, and batch logs.
- Final protocol completed; ready/free barrier and tail empty. The final version has passed 59 SimX runs, including 2 GEMM debug traces. The initial version records remain but have not been mixed into the final comparison.
- The GEMM organization with 4 computing warps and 1 loading warp operates correctly in this batch of cases. The double-buffered trace confirms the occurrence of WGMMA computation events within the DXA active interval; the single-buffered count is 0.
- The additional costs of warp management, synchronization, and buffering offset some of the benefits. After changing the buffer index from modulo operations to equivalent bit operations, the 128×128×64 prototype took 47,699 cycles, still slower than the 41,970 cycles of the upstream 4-warp double buffering.
- Only the kernel software modifications have been tested; RTL parity, XRT, PPA have not been performed, nor have activation or cross-core queues been added.

The next batch can continue from the best verified index version. First, establish a comparison between GEMM→ReLU and the conventional fusion. Then, decide whether to break the activation into separate stages. The correctness test for ReLU should use mixed positive and negative inputs; the original upstream random inputs are non-negative, so it is not possible to effectively test the behavior with truncated negative values.

The instructions for reproduction, the paths to each original log file, and the recovery instructions for any failures in the first debug log file are all located at `RESULTS.md`. There is no need to re-execute the original `setup` or overwrite the old baseline records.

## 13. 2026-10-28: GEMM → ReLU comparison and cross-launch count

The latest batch of results are available under [`experiments/gemm_relu/RESULTS.md`](../experiments/gemm_relu/RESULTS.md). The individual cases are listed in the same directory as `measurements.csv`, and are summarized in `analysis.json`.

- New addition: `tests/regression/gemm_relu`. Comparison is made using a single multi-entry device module, comparing pure GEMM, GEMM followed by independent ReLU, standard fusion, independent loader/compute plus fusion ReLU. There is also a comparison with grid-stride independent ReLU.
- In total, 45 application runs and 63 kernel launches passed the precise numerical checks. The input consisted of mixed positive and negative FP16 values of `[-16,16]/16`, including zero rows and zero columns. The final output from the three ReLU paths and the independent ReLU optimization was consistent.
- **Counters cover different measurement windows**: Core. `cycles/instrs`: Cumulative retention across launches. `ProcessorImpl`: Global memory requests and cache tags are reset at each launch. The cost of the core phase is calculated using the difference between snapshots; memory traffic is added phase by phase. The overall chain cycle should equal the final cumulative snapshot of cores. The ns from the host event profiling is not the simulated device cycle.
- The first smoke/matrix experiment directly added cumulative snapshots of cores. Duplicate calculations were counted as GEMM operations, and corrections were made with rerunning the experiment. The official data includes `counter_semantics=core-delta_uncore-per-launch_v2`. The old logs are only used for debugging purposes.
- In all six main configurations, conventional fusion is faster than the grid-stride optimized separation execution. With a 64×32×256 single CTA configuration, PC fusion requires 18,999 cycles, while conventional fusion requires 20,825 cycles. This is a second seed replication. For 128×128×64/256 multi-CTA configurations, PC still performs about 19%/23% slower.
- The comparison metric is the execution cycle of the simulation device, excluding the host submission interval. The separation of the kernel does not retain warm cache; an independent activation warp or cross-core queue has not been implemented, nor has RTL parity been performed.

Next, prioritize maintaining the 8/16 hardware warp comparison that remains unchanged for computing units and LMEM. Also, examine the resource costs associated with the additional loader. This configuration experiment has not been executed yet; it needs to be built independently and all valid resources need to be verified.

## 14. 2026-10-28: 8/16-warp comparison completed

The resource comparison proposed in Section 13 has been completed. The complete results can be found in [`experiments/warp_capacity/RESULTS.md`](../experiments/warp_capacity/RESULTS.md). The data for each case can be found in the same directory as `measurements.csv`.

- The independent construction is divided into `build32-warp-capacity-8` and `build32-warp-capacity-16`; the old construction is retained. All 32 normal cases and 4 debug cases have been passed.
- Fixed configuration with 1 core, 32 lanes, issue width=4, 4 TCU blocks. Each of ALU/LSU/FPU has 1 block. Configured with 64 KiB of LMEM and cache. Additionally, fixed LSU pending size=16, AMO RS size=8, to prevent the default queue from expanding when NUM_WARPS=16.
- The complete configuration only differs in NUM_WARPS. The source code is reused as is, and the device kernel binaries built from both configurations have the same hash value. The 8-warp result reproduces the same outcomes as in the previous round of testing.
- In a 128×128×64 configuration, the 8w conventional fusion/PC requires 43,658/52,052 cycles; for 16w, it requires 44,181/43,031 cycles. In a 128×128×256 configuration, the difference between PC and conventional fusion has reduced from +23.34% to +0.99%. The performance of a single CTA remains essentially unchanged.
- Trace reconstruction confirmation: The peak values of CTA for all warps to remain alive simultaneously. In conventional fusion, the number increases from 2 to 4, and the PC increases from 1 to 3. The dispatcher allocates resources per warp, and there may be some CTA that remain active and some that exit. The capacity division does not represent the actual upper limit of the number of live CTA.
- This is not an equal-area comparison. Increasing the hardware warp naturally increases the capacity of registers/context and scheduling states. The PPA or RTL parity has not been measured yet.

The 8-warp baseline and 16-warp sensitivity comparisons will still be maintained. The phase queue design should explicitly consider the warp budgets for loader/compute/activation. The independent activation warp, cross-core queues, and KMU placement have not yet been implemented.

## 15. 2026-10-28: Three-stage experiment with continuous tile output

The independent activation warp proposed in Section 14 has now been implemented. The complete results can be found in [`experiments/persistent_pipeline/RESULTS.md`](../experiments/persistent_pipeline/RESULTS.md). Example data and active windows can be found in the CSV file in the same directory. The original logs can be found in `analysis.json`.

- New independent application `tests/regression/persistent_pipeline`, reusing fixed source code, toolchain, and 8/16-warp construction; upstream RTL/SimX not modified and kept under version control. Currently, there is only one persistent CTA, processing 1/2/5 64×32 output tiles, with K=16/64.
- Comparison of the same application: 4-warp conventional fusion, 4 compute + 1 loader two-stage, 4 compute + 1 loader + 1 activation three-stage. A/B uses double buffering; the three-stage approach also has an additional 1/2 grid of complete FP32 output queues. The CTA shared memory sizes are 6/14/22 KiB respectively.
- The input ready/free, output ready/free, and tail emptying protocols have all been implemented. The LSU drain semantics from the existing BAR are retained; ideal queues with zero overhead are not used. Only results from the K reduction process are passed to ReLU.
- Ultimately, 44 SimX runs were conducted using positive and negative mixed inputs, CPU reference checks, and output hash verification. This included 18 main cases, output depths, a second seed, 8-warp comparisons, 2 debug traces, and 12 key case repetitions.
- Fairness correction: conventional fusion also pre-fetches A/B across output tiles. The first batch of logs before the correction is retained but not included in the formal comparison; the final JSON result includes `ordinary_prefetch=cross-output-tile`.
- The 16-warp, 5-tile, K=64 configuration has a conventional fusion/two-stage/three-stage cycle of 28,396/26,660/58,421. Each key use case is repeated three times, with consistent cycles. The output queue increases from 1 tile to 2 tiles, resulting in 58,222 (approximately -0.34%). However, this increase requires an additional 8 KiB of shared memory.
- In the three-stage trace, there are 71 activation execution events located in the computational activity window of the next tile. At 11 different ticks, the activation from the previous tile and the TCU events from the next tile occur simultaneously. Real-phase overlap has been observed, but this is not an indicator of utilization. The activity span of a single activation warp is relatively long. The costs associated with shared memory, LSU deallocation, queues, and scheduling have not been isolated yet.
- The RTL model took more than 600 seconds to compile in C++. The process group has ended, and no kernel value checks were performed. The log indicates that the jobserver is unavailable, resulting in a return to `-j1`. The script has now separated model building from numerical smoke tasks, and provides `--rtl-build-timeout` (default 1800 seconds). The adjusted RTL process has not been rerun yet. Do not consider the build timeout as a kernel deadlock, nor should SimX PASS be considered as an RTL PASS.

The next batch prioritizes the comparison of resource allocation and shared memory costs for 1/2 activation warp. The strong fusion baseline for cross-output prefetching is retained. Multiple persistent CTA, cross-core L2 atomic queues, KMU placement, complete WASP compiler/RFQ, and PPA are still unfinished and should not be inferred from this batch of SimX results.

## 16. 2026-10-29: Completion of the comparison between activation allocation and loop unrolling

The 1/2 activation warp comparison proposed in Section 15 is now completed. The new independent application `tests/regression/activation_balance` has been added, along with the old source code and results of `persistent_pipeline`. The complete results can be found in [`experiments/activation_balance/RESULTS.md`](../experiments/activation_balance/RESULTS.md).

- The same application runs four types of three-stage organizations: conventional fusion, two-stage fusion, and an organization with 1/2 × number of cycle expansion groups in activation warps. The computation remains at 4 warps, the loading remains at 1 warp, and the three-stage CTA is 6/7 warps. The capacities of execution units and caches remain unchanged.
- Ultimately, 78 timing SimX runs passed all checks: precise CPU reference, positive/zero value coverage, and output hash verification. This includes 6 smoke tests, 36 main cases, 14 phase position/seed/depth controls, 12 critical repetitions, 4 traces, and 6 8-warp comparisons.
- The entire 8/16-warp architecture uses the same source code and the same device binary hash for both normal and debug modes. The conventional fusion and two-stage six-prime cycles, instruction counts, and global request counts are exactly the same as the previous round.
- 16 hardware warps, 5 output tiles, K=64, C depth=1: conventional fusion 28,396, two-stage 26,660; three-stage A1/U1=57,619, A1/U4=41,232, A2/U1=35,128, A2/U4=27,586 cycles. A2/U4 is approximately 52.1% lower than A1/U1 in this round, about 2.85% less than conventional fusion, and still about 3.47% more than two-stage. It uses 7 warps and 14 KiB of SMEM, while two-stage uses 5 warps and 6 KiB.
- The A1/U1 template loops differ from the old three-stage code generation/layout. The minor cycle variations of the old three-stage approach cannot be considered as benefits of this round of optimization. The main comparisons are conducted within the same application. The expansion of 4 groups is a loop expansion, without an increase in the SIMD width.
- All four traces have 40 DXA transfers, 2560 WGMMA compute events, and 320 FMIN_MAX events. All activations begin after the corresponding complete K reduction. The median span between the first and last FMIN_MAX for activations decreased from 9581 cycles for A1/U1 to 3489 cycles for A2/U4. This is not purely due to FPU latency or utilization.
- Moving ReLU back to the computation warp, making the output warp only copy results, did not lead to any significant improvement. This comparison retains the C queue and all final computations, indicating that the main overhead cannot be simply attributed to fmax. The costs of memory access, handshake, and scheduling have not been separated yet.
- Increasing the output queue to depth2 did not change the conclusion that the three-stage approach is still slower than the two-stage approach. The result for 8-warp single CTA is close to 16-warp (27,599 cycles for A2/U4), but multi-CTA resource competition has not been tested yet.

The next batch will prioritize checking the progress and residency costs of multiple persistent CTAs. Each CTA will process multiple tiles in sequence, with a two-stage/conventional fusion comparison retained. Cross-core queues and KMU placement are still within the subsequent scope. No rerunning of the previously timed-out RTL construction is planned this round, and no new RTL/XRT/PPA conclusions have been made.

## 17. 2026-10-29: Scans for multiple persistent CTA's have been completed

The multi-CTA check proposed in Section 16 has been completed. See [`experiments/multi_cta/RESULTS.md`](../experiments/multi_cta/RESULTS.md); the individual data, logical CTA activities, and residency events are also in the same directory. No modifications have been made to the `activation_balance` application; the source code and device binary are exactly the same as the previous round.

- The main matrix is M=256, N=128, with a total of 16 output tiles. K ranges from 64 to 256. The number of CTA's is 1/2/4/8, meaning that each CTA processes 16/8/4/2 tiles consecutively. We compare conventional fusion, two-stage fusion, three-stage A1/U4, and A2/U4 methods, and run them under 8/16 hardware warps.
- Ultimately, 148 timing SimX runs were passed: 64 main scans, 4 smoke tests, 24 uneven distribution/seed checks, 32 critical repetitions, 16 best CTA numbers, 1 second seed review, 8 traces.
- The uneven distribution includes 9 tiles/4 CTA and 15 tiles/8 CTA, covering the tails of odd queue algebras and single-output CTA's with empty spaces; still using complete tiles, no partial boundary tiles have been verified.
- Select the optimal CTA number for each method: 16-warp, K=64, conventional fusion 85,132 (g=4), two-stage 83,192 (g=2), optimal three-stage A1/U4 80,423 (g=2). The three-stage method requires approximately 5.53%/3.33% less cycles each, and the second seed is reproducible.
- The optimal three-stage A2/U4 for an 8-warp, K=64 configuration is 80,797 (g=1); however, when the same method is extended to g=8, the value becomes 110,447. The optimal conventional fusion for an 8-warp, K=256 configuration is 242,342, and the optimal three-stage fusion is 267,631. The three-stage approach is still approximately 10.44% slower. It is not appropriate to choose only the CTA number that favors the pipeline as a reference for conventional fusion.
- The optimal three-stage configuration for 16-warp and K=256 is 236,663, while the optimal two-stage configuration is 237,088. The difference is approximately 0.18%, and currently, it is only considered to be close.
- The trace for g=8 shows that after 8→16 hardware warps, the peak CTA value occurs when all warps are active simultaneously. For conventional fusion, this value increases from 2→4; for two-stage fusion, it increases from 1→3; and for A2/U4 three-stage fusion, it increases from 1→2. Some warps are also active during this period; the peak value is not the average occupancy over time.
- In the g=2, 16-warp A1/A2 architecture, both instances fully occupy two CTA instances simultaneously, using 12/14 warps each. Therefore, the faster A1 cannot be explained simply by having more complete CTA instances. The competitive costs such as scheduling, launching, and LSUs have not been isolated yet.
- All 8 K=64 trace instances involved 128 DXA transfers, 8192 WGMMA compute events, and 1024 FMIN_MAX events. The results were checked against the logical CTA/rank before activation, and all warp assignments/exits were paired accordingly. Slot IDs can be reused, and the analysis is based on the logical CTA identified by blockIdx.

This batch of results further refines the research question to: selecting an appropriate execution method by combining workload, number of warps per phase, and number of CTA's. The next step is to create a small selection table and verify the generalization on new shapes; cross-core queue/KMU placement still needs to be implemented and verified separately. All results are limited to intra-core SimX; no new RTL/XRT, FPGA, PPA, or complete WASP automatic compiler/RFQ conclusions have been added.

## 18. 2026-10-29: Unseen shape inspection of the frozen configuration table completed

Section 17 has now completed the selection table and new shape verification, as shown in [`experiments/policy_generalization/RESULTS.md`](../experiments/policy_generalization/RESULTS.md). No modifications have been made to `activation_balance` application or device binary.

- Using the 92 measurements from the previous four official results, 11 `(Hardware-related issues, number of output tiles: T, K)` anchors were established. The nearest anchor was found based on the distance of log2(T/K). Priority was given to using fewer warps/SMEMs within 1% of the fastest cycle. This 1% serves as a threshold for resource trade-offs, with no statistical significance or PPA significance.
- Before running the new shape for the first time, freeze the `policy.json`, `holdout_manifest.json`, and 12 predictions. The policy used is SHA256, and the version is `e8958a4000df35b8ce4493d878f4f77975ed4e0295a83e0a9061383f04714d9b`. This version does not use the results from the test grid for updates.
- Six shapes not involved in the table creation: 64×128×64, 256×32×64, 256×64×128, 192×128×64, 384×128×256, 320×128×192. Each is tested with 8/16 hardware warps. The two sets of hardware follow the same rules: first, rule-based predictions are performed, and then fixed candidate grids are generated.
- Final 214 timing SimX checks passed: 12 rule executions, 176 evaluation grids, 26 second seed deduplication configurations. Outputs with the same shape/seed have consistent hash values; the core rerun count in the grid and global memory count for the same rule configuration are also consistent.
- Out of 12 combinations, 6 combinations achieved the minimum grid cycle. 8 combinations were within 1%, and 10 combinations were within 5%. The relative optimal grid cycle ratio was 1.0160, with the worst being 1.0788. Compared to the conventional fusion with CTA numbers, the rules were strictly faster in 8/12 combinations, with a geometric cycle ratio of approximately 0.9908. This is a small-sample equal-weight statistics, not a general benchmark performance.
- The main mistake was in the calculation of 256×64×128. For the 8-warp configuration with two stages of fusion, when g=1, the number of cycles required was 77,599. In contrast, for the optimal fusion configuration with g=4, the number of cycles reduced to 72,613, which represents a decrease of approximately 6.87%. The score for the 16-warp rule is 77,566. The best result for the standard fusion method, with g=2, is 71,899 – a difference of approximately +7.88%. The diagnosis indicates that 8-warp requires significant changes in its execution method. The main issue with 16-warp is related to the selection of CTA numbers.
- The new shape of 192×128×64 continues to exhibit a three-phase advantage: for an 8-warp grid, the optimal three-phase/conventional fusion is 61,301/63,759; for a 16-warp grid, it is 61,179/65,236. The freezing rule results in a three-phase configuration of 16-warp being 62,330, which is still approximately 4.45% less in cycles than the optimal conventional fusion.
- The current features include only T, K, and hardware warps. The small shape training anchors have only been tested at g=1, and the candidate coverage is limited. Features like M/N and footprint, as well as a more complete training grid, are still directions to be verified. The results of this round alone cannot assert that a new feature has been able to fix the errors.

If version v2 is improved, this batch should be used as available training/diagnostic data. At the same time, a new independent validation shape should be selected. Do not modify version v1 and continue using the same six shapes for the new version's untested scenarios. This round only implements the host experiment script to select existing kernel/CTA numbers. There is no automatic phase splitting, RFQ, or cross-core queueing, and no new RTL/XRT/FPGA/PPA verifications are added.

## 19. 2026-11-02: v2 Supplementary training and comparison with geometric features completed

The v2 check proposed in Section 18 has been completed. See [`experiments/policy_v2/RESULTS.md`](../experiments/policy_v2/RESULTS.md). The v1 file remains the same as the previous results. The source code and device binary remain unchanged from before.

- The new training/validation plan is frozen before training begins. Additional tests will be conducted for 128×128×96, 128×128×128, and 256×128×128. For each shape, four organizations will be tested under 8/16 hardware warps, with g=1/2/4/8. A total of 96 training runs will be performed.
- The expanded training set consists of 92 items from the v1 history, 176 items from the v1 test grid, and 96 items from this batch, totaling 364 measurements and 29 accurate M/N/K anchors. The original v1 test set has been transferred as v2 training data and is no longer used for independent verification.
- Both versions, v2 and v2-TK, use the same extended training set and the same 1% resource trade-off threshold. The only change is in the distance used for calculations: v2-TK uses T/K, while v2-MNK uses M/N/K. Anchor point configurations are selected according to precise shapes to avoid directly minimizing the absolute period across different aspect ratios. v2 SHA256 is equivalent to `9ae4a5e4fdb3972572bf2d7896c8f5f54e53fb95810068b82b4493133e037314`.
- The new validation shapes are 128×96×128, 192×64×128, 256×96×144, 192×128×112, 384×96×160, and 256×192×224. For the two sets of hardware, three rules were used for prediction, followed by testing candidate grids. The rules did not backfill based on these tests.
- This batch of 323 timing SimX runs all passed: 96 training runs, 21 deduplication prediction configurations, 176 evaluation grids, 30 second seed deduplication cores. All output hashes and CPU reference checks passed. The number of cycles, instructions, and global requests are consistent for runs with the same configuration.
- On the same batch of 12 new combinations, the geometric mean additional cycles for v1/v2-TK/v2-MNK are 3.03%/0.94%/1.30%, and the worst additional cycles are 7.77%/2.73%/4.37%. The combinations that fall within the top 5% are 9/12, 12/12, and 12/12. It is not possible to directly compare the 1.60%/7.88% from the old test set with the new batch v2.
- v2-TK is 7 times faster in 7 combinations, 4 times the same, and 1 back to about 0.55% (16-warp, 256×96×144). It is almost on par with the overall fusion of CTA numbers (geometric cycle ratio 1.00006).
- In version 2, there is only one combination with a different prediction. For an 8-warp, 192×64×128 TK selection fusion with g=2, it takes 54,459 cycles. For the MNK selection with g=4, it takes 56,841 cycles, which is approximately 4.37% slower. Currently, this does not provide sufficient evidence to determine the general superiority of geometric features. It at least indicates that near-neighbor geometry does not guarantee that CTA numbers can be directly applied.

If the rules continue to be changed, an independent verification of the shape will need to be performed again. The current v2/planning/predicted files remain frozen. This batch does not involve modifications to upstream applications, RTL/SimX. There are no new RTL/XRT, FPGA, PPA, automatic phase splitting/RFQ, or cross-core queue/KMU placement results. The log directories are named according to UTC, and the report date is based on the user's local date.

## 20. 2026-11-03: Cost attribution for the intra-core pipeline completed

The complete result can be found at [`experiments/cost_attribution/RESULTS.md`](../experiments/cost_attribution/RESULTS.md). This batch does not involve further adjustments to the freeze policy. The focus is on explaining two scenarios: the benefits of the three-stage A1/U4 for M256/N128, 16w/K64/g2, and the degradation of the three-stage A2/U4 for 8w/K256/g4.

- New independent applications: `cost_pipeline`. Additionally, there is a comparison of capacity supplements: `cost_capacity`. The original `activation_balance` code remains unchanged, and the source code for Vortex, which is under version control, also remains unchanged. Both conventional fusion methods, two-stage approach, and the original three-stage approach successfully replicated the previous results. The two new binaries record their hashes separately; they are not considered to be the same binary.
- Final 90 SimX runs passed numerical checks: 87 formal measurements/reviews/traces, plus 3 development smoke tests. 20 traces came from independent log observation copies; cycles, instructions, global requests, and 18 core counts were consistent with the original model runs. Key comparisons included duplicates and the second seed; the checker did not relax the requirements.
- The two-stage SMEM reservation is increased from 6 KiB to 14 KiB. Both the number of cycles and the number of cores remain unchanged. The three-stage approach indeed increases the additional shared memory payload by 128 KiB for writing and 128 KiB for reading, totaling 256 KiB. However, this additional memory cannot be directly converted into a fixed cycle loss.
- In 16w A1, the number of cycles increased from 80,423 to 95,761 after the calculation/activation overlap was applied; in 8w A2, it increased from 285,096 to 313,471. The same CTA was zeroed out across tiles when overlapping. The compiler still changes a small amount of instructions/parameters during rereads, so this can be considered an executable scheduling optimization. In 16w A2, the same control mechanism was slightly faster, but it cannot be generalized to the idea that more overlap is better.
- The new conventional fusion capacity remains the same, with the same computational algorithm, 6KiB of SMEM, and matching end-to-end joins. Only one idle warp is added. Under 8w/g4, the number of warps increased from 248,911 to 357,772 cycles, a +43.73% increase; for g1, the increase is only about 0.07%. The average complete computational group CTA decreased from 1.994 to 1.000, demonstrating the causal effect of supporting the context capacity threshold. This degradation ratio is not equal to the actual loss proportion across the three stages.
- The average complete compute group CTA for the main scene with 8w conventional fusion/two-stage/three-stage is approximately 1.964/1.003/1.001; for the combination of 16w three methods, it is approximately 1.962/1.953/1.975. The average values are calculated based on precise dispatch/exit ticks, and only indicate that all 4 compute warps in each group are alive at the same time. These values do not represent readiness rates, execution occupancy, or TCU utilization rates.
- The text records the full-core LSU drain before BAR entry and the barrier waits after entry. The gate blockage ticks have decreased from 18,488 in 16w to 3,463, and from 19,122 in 8w to 8,623, despite having more three-stage BARs. The higher input-ready waits in 8w also include participants who have not yet arrived, and these cannot be uniformly classified as DXA memory waits or activation arithmetic bottlenecks. Gate ticks, cumulative warp waits, and scoreboard counts cannot be directly added together with kernel cycles.

Current evidence supports the overlapping benefits of dedicated roles, which need to be considered in conjunction with context capacity, synchronization rhythm, and additional dynamic work. If further design, priority should be given to exploring role reuse or fewer dedicated warps when 8w capacity is tight. If further explaining the benefits of 16w, a small comparison should be made regarding the supply timeline of DXA/LSU/TCU. This batch does not include any new RTL/PPA/FPGA designs, complete WASP automatic compilers, RFQs, or cross-core queue implementations.

The first C-read smoke during development failed due to differences in the WMMA/WGMMA accumulator layout. The issue was corrected by using the WGMMA n-major inverse mapping, and the test was rerun successfully. The failed logs were retained but not included in the official data.
