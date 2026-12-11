# Mapping multiple GEMMs to two cores

This note covers the initial two-way experiments. The [matched four-way study](four_mapping_multi_gemm.md) reports all four mappings, the updated double-buffered baseline, both RTL timing windows and the underlying data.

Independent projections can run on separate cores. Assigning consecutive layers to separate cores also divides the GEMM work, but requires transferring the intermediate activation. This second case exercises the Arch 4 pipeline. Every baseline uses two cores. RTL measurements use Verilated Vortex device cycles from launch to idle, including final drain.

## Two independent projections of the same input

Compute `ReLU(XW₀)` and `ReLU(XW₁)`, each with 32 output columns. The weight matrices are concatenated by column, and both mappings launch the same kernel once. Under row partitioning each core computes both projections for half the input rows. Under projection partitioning each core computes one projection for all rows. Both mappings issue the same number of TCU operations per core.

| RTL input size M × K | Row partition (cycles) | One projection per core (cycles) | Cycle reduction |
|---|---:|---:|---:|
| 256 × 64 | 30,966 | 27,628 | 10.78% |
| 512 × 64 | 55,668 | 50,683 | 8.95% |
| 512 × 256 | 175,523 | 172,351 | 1.81% |

Assigning one projection to each core wins at all three tested points. The branches are independent and require no READY/ACK. With this layout, projection ownership coincides with fusion's existing even/odd tile assignment. The comparison measures the effect of ownership and access order. No separate cache ablation was performed. [Source, SimX and RTL results](../experiments/dual_projection/README.md)

## A dependent two-layer MLP

Let X be M × K₁, W₁ be K₁ × 32 and W₂ be 32 × 32. The output is `ReLU(ReLU(XW₁) W₂)`. Both layers use WGMMA with FP16 inputs and FP32 accumulation. The intermediate activation is converted to FP16 before the second GEMM. Each 64-row tile contains all 32 hidden columns and can be handed off independently. This fixed two-core fragment follows the consecutive linear layers in [Kitsune, Fig. 8(b)](https://doi.org/10.1145/3777466).

- **Tile placement.** Each core runs both layers on its half of the tiles and keeps the intermediate result in shared memory.
- **Arch 4 layer placement.** Core 0 performs each tile's first GEMM. Core 1 performs the intermediate ReLU, precision conversion, second GEMM and final ReLU. A two-slot software queue passes tiles through shared L2. Both cores perform matrix multiplication.

### Adjusting stage balance through matrix dimensions

Fix 16 tiles (M = 1,024) and hidden and output widths of 32. Vary the actual first-layer input dimension K₁. Both mappings compute the same MLP within each row. The ratio is cross-core cycles divided by the matched two-core baseline; 1.00 means equal time.

| K₁ | SimX cycles, tile placement | SimX cycles, layer placement | Cross-core / baseline |
|---:|---:|---:|---:|
| 32 | 209,667 | 348,555 | 1.66× |
| 64 | 241,743 | 355,271 | 1.47× |
| 128 | 292,239 | 362,966 | 1.24× |
| **192** | **338,477** | **372,165** | **1.10×** |
| 256 | 390,419 | 446,087 | 1.14× |

At K₁=32 the stages perform equal GEMM arithmetic, yet the producer and consumer poll for 225,248 and 9,406 cycles. At K₁=192 they poll for 24,647 and 24,559 cycles. At 256 the consumer wait rises to 98,504. Similar polling counts suggest better balance in these runs, without independently measuring stage service times. Each K₁ changes the problem size and therefore uses its own matched baseline. Of the five values tested, 192 is closest to parity. [Run logs](../experiments/dual_gemm_chain/results)
At fixed K₁=192, the SimX ratios at 8, 16 and 64 tiles are approximately 1.13×, 1.10× and 1.06×. At the longest measured length, layer placement takes 1,431,734 cycles versus 1,345,628 for tile placement.

### Handoff optimizations

- **Move the intermediate ReLU and FP16 conversion to the producer.** At K₁=32 and 16 tiles, the producer delivers a 4 KiB panel ready for the next GEMM, replacing the original 8 KiB FP32 tile. Cross-core SimX cycles fall from 348,555 to 310,817. The matched local baseline also falls to 194,724 cycles. Producer polling drops, while the consumer spends more time waiting for input.
- **Publish and acknowledge tiles in pairs.** The MLP and two queue slots stay fixed. With 16 tiles in SimX, the batched cross-core mapping takes 406,982 cycles and its matched local baseline takes 209,784. The producer waits for both slots to become reusable, and the consumer waits for both tiles to be published. This reduces opportunities for per-tile overlap. [Paired protocol and logs](../experiments/dual_gemm_chain/paired)

### Why a balanced pipeline still faces a strong baseline

Suppose each layer takes g cycles per tile on one core, N is even, and communication, conversion and contention are free. With tile placement each core processes N/2 tiles through both layers, taking N·g cycles. With layer placement the first tile passes through both stages, then one tile completes every g cycles, for (N+1)·g in total. Both have the same steady-state throughput. A cross-core pipeline needs another advantage, such as avoiding a wide intermediate write and read or exploiting a previously idle execution unit. Here the 32-column intermediate fits in local shared memory.

## RTL checks of the intermediate handoff

Each row is an independent eight-tile comparison. Both mappings passed elementwise CPU checks, their output hashes matched, and the cross-core slot data and READY/ACK state passed validation. Each protocol uses its own local baseline. A scan-active cycle has at least one L2 bank scanning and can overlap computation.

| First-layer input width and protocol | Tile placement (cycles) | Arch 4 layer placement (cycles) | Cross-core / baseline | Cross-core cycles with an active L2 scan |
|---|---:|---:|---:|---:|
| 32, per tile | 151,723 | 766,571 | 5.05× | 70.46% |
| 32, batch synchronization every two tiles | 150,986 | 616,725 | 4.08× | 59.73% |
| **192, per tile** | **222,664** | **857,433** | **3.85×** | **68.05%** |

At K₁=192 and eight tiles, the same input gives a SimX ratio of 199,836 / 177,107 = 1.13× and an RTL ratio of 3.85×. Layer placement improves relative performance but still pays per-tile publish, acknowledge and fence costs, while tile placement keeps the intermediate local. The 583,489 scan-active RTL cycles cannot simply be subtracted from elapsed time. At K₁=32 batching helps in RTL but increases waiting in SimX. The paired RTL runs cover only the widths and stream lengths listed here. [Per-tile results and validation](../experiments/dual_gemm_chain/results/comparison.csv) · [Batched protocol data](../experiments/dual_gemm_chain/paired/results/cycles.csv)
