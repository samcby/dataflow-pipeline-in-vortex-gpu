# Four Vortex mappings for independent projections and a two-layer MLP

On the same two-core GPU, conventional fusion (Arch 2) wins for independent projections at K=64. At K=256, the intra-core pipeline (Arch 3) wins in both SimX and RTL. The dependent MLP gives both cores GEMM work under Arch 4. At input width D=192, Arch 4 ranks second in SimX and fourth in RTL, taking 3.75× the RTL cycles of Arch 2.

## Workloads and mappings

| Mapping | Two independent projections | Two-layer MLP |
|---|---|---|
| Computation | Compute ReLU(XW₀) and ReLU(XW₁) from a shared X. Each projection produces 32 columns. The weight matrices are concatenated along the column dimension. | H = FP16(ReLU(XW₁)), Y = ReLU(HW₂). The hidden and output widths are both 32. D is the first-layer input width. |
| Arch 1 · Separate kernels | Both cores run three kernels: packing, GEMM and ReLU. | Repeat packing, GEMM and activation for each layer, for six launches in total. The first activation also writes H in FP16. |
| Arch 2 · Conventional fusion | With 32-column tiles and alternating tile ownership, each core computes one full projection and its ReLU. | Each core takes half the 64-row tiles. Its four compute warps run both layers consecutively and keep the intermediate result on the core. |
| Arch 3 · Intra-core pipeline | Tile ownership matches Arch 2. Each core uses one loader warp, four GEMM warps and one ReLU warp. | Each core runs both layers. W4 prefetches inputs, W0–W3 perform both GEMMs, and W5 handles activation, precision conversion and final output. |
| Arch 4 · Cross-core pipeline | Core 0 performs both GEMMs. Core 1 reads intermediate tiles from a two-slot queue and applies ReLU. | Core 0 performs the first GEMM. Core 1 applies the intermediate ReLU and precision conversion, performs the second GEMM and applies the final ReLU. Each intermediate FP32 tile occupies 8 KiB in the two-slot queue. |

Both workloads use FP16 inputs and FP32 accumulation, with no added FMAs. Each matched run uses the same inputs, weights and seed. All four mappings passed elementwise CPU-reference checks and produced matching output hashes. Core placement and tile counts were checked for every run. The MLP comparison uses the same device image and W0-issued double-buffered prefetch for Arch 2 and Arch 4. The earlier exploratory study used single buffering. All four-way rankings below use measurements from the matched study.

## Device cycles for eight output tiles

The projections use M=256 and the MLP uses M=512. All rows use seed 1. Compare cycles within a row. K is the shared reduction dimension for both projections. For the MLP, D changes only the first layer; the second-layer reduction dimension stays at 32.

| Workload | Backend | Arch 1 Separate | Arch 2 Fusion | Arch 3 Intra-core | Arch 4 Cross-core |
|---|---|---:|---:|---:|---:|
| Independent projections, K=64 | SimX | 66,143 | **27,834** | 36,918 | 67,982 |
| Independent projections, K=64 | RTL | 68,967 | **27,843** | 37,041 | 397,612 |
| Independent projections, K=256 | SimX | 191,130 | 85,772 | **77,076** | 164,578 |
| Independent projections, K=256 | RTL | 195,642 | 87,415 | **72,102** | 510,889 |
| Two-layer MLP, D=32 | SimX | 152,100 | **109,706** | 289,823 | 181,400 |
| Two-layer MLP, D=32 | RTL | **150,823** | 157,541 | 290,276 | 770,137 |
| Two-layer MLP, D=192 | SimX | 291,742 | **158,914** | 311,965 | 198,937 |
| Two-layer MLP, D=192 | RTL | 282,090 | **215,234** | 315,498 | 806,301 |

![Two matched four-way comparisons normalized to conventional fusion](../experiments/four_mapping_chain/four_mapping_cycles.png)

**The timing window changes the ranking for the short MLP.** SimX reports the MCYCLE increment per launch. RTL counts from RUN_BEGIN to RUN_END (busy=0). The first table sums these device windows for Arch 1, including each drain. Arch 2–4 each launch once. The RTL observer also measures elapsed time from first launch to final idle, including submission, stage changes and the driver's measurement gaps.

| Arch 1, 8 tiles | Sum of kernel windows | Gaps between launches | First launch to final idle |
|---|---:|---:|---:|
| Independent projections, K=64 | 68,967 | 23,545 | 92,512 |
| Independent projections, K=256 | 195,642 | 31,840 | 227,482 |
| Two-layer MLP, D=32 | 150,823 | 55,807 | 206,630 |
| Two-layer MLP, D=192 | 282,090 | 68,361 | 350,451 |

At D=32, Arch 1 uses 6,718 fewer RTL cycles than Arch 2 inside the kernel windows, but takes 49,089 more cycles from first launch to final idle. By the latter measure, Arch 2 wins both RTL MLP comparisons. Both measures exclude host input preparation before the first launch and readback and CPU validation after completion.

## Why the two workloads differ

- **Independent projections can be assigned by output ownership.** At K=64 and eight tiles, Arch 2 issues 2,048 TCU operations per core. Arch 4 issues 4,096 on Core 0 and none on Core 1. With the extra queue handoff, Arch 4 takes 14.28× the RTL cycles of fusion. At K=256, dedicated loader and compute warps give Arch 3 17.52% fewer RTL cycles than Arch 2. This matched four-way comparison is separate from the earlier row-versus-projection placement control.
- **The second core performs useful GEMM work on the dependent MLP.** At D=192 and eight tiles in SimX, layer placement gives the two cores 12,288 and 2,048 TCU issues. Tile placement under Arch 2 gives each core 7,168. Both total 14,336. Arch 4 takes 1.25× Arch 2's SimX cycles and beats Arch 1 and Arch 3. In RTL the same workload takes 806,301 cycles on Arch 4 and 215,234 on Arch 2. At least one L2 bank scans during 560,197 cycles (69.48%) of the Arch 4 run. The RTL ratio falls from 4.89× at D=32 to 3.75× at D=192. Scan activity can overlap execution, so this fraction does not measure recoverable cycles.
- **Longer streams narrow the gap in SimX.** At D=192, Arch 4 takes 1.25×, 1.21× and 1.16× the Arch 2 cycles at 8, 16 and 64 tiles. At eight tiles, increasing D from 32 to 256 reduces the ratio from 1.65× to 1.17×. Arch 2 leads all 11 four-way SimX MLP shape comparisons. RTL covers the two eight-tile widths in the table.
- **Specialization depends on what the activation warp does.** W5 applies a simple ReLU in the projections. In the MLP it also converts a full intermediate tile from FP32 to FP16 and participates in two intra-core handoffs. The experiments measure the complete implementations. They do not isolate these costs individually.

These results apply to two fixed cores, per-tile READY/ACK and a 32-column hidden layer that fits in local shared memory. Fusion already uses both TCUs for independent work. Layer placement gives both cores useful work on the dependent MLP, while retaining a cross-core handoff on every tile.

## Coverage and reproduction

| Workload | Timing SimX | Verilated RTL |
|---|---|---|
| Independent projections | M∈{128,256,512} × K∈{64,256} × two seeds × four mappings = 48 runs | M=256, K∈{64,256}, seed 1, four mappings = 8 runs |
| Two-layer MLP | D∈{32,64,128,192,256} at 8 and 16 tiles, plus D=192 at 64 tiles; seed 1, four mappings = 44 runs | 8 tiles, D∈{32,192}, seed 1, four mappings = 8 runs |

Each run measures one mapping. The launches within Arch 1 are recorded separately. See the [projection run instructions and logs](../experiments/four_mapping_projection/README.md), [projection results by shape](../experiments/four_mapping_projection/results/cycles.csv), and [MLP results by shape](../experiments/four_mapping_chain/comparison.csv). The MLP implementations and logs are available for [Arch 1](../experiments/four_mapping_chain/separate), [Arch 2 and 4](../experiments/four_mapping_chain/shared_warps), and [Arch 3](../experiments/four_mapping_chain/intra). From the repository root, rebuild the comparison and plot from the saved logs:

```bash
python experiments/four_mapping_projection/summarize.py
python experiments/four_mapping_chain/summarize.py
python experiments/four_mapping_chain/plot.py
```
