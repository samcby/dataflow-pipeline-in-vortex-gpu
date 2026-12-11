# Two independent GEMM projections with a shared input

Calculate two outputs, namely `ReLU(X·W₀)` and `ReLU(X·W₁)`. The shape of X is M×K, and both weight matrices are K×32. The weights are stored adjacent to each other in columns, forming a matrix of K×64. Both projections can be calculated within a single kernel. Each output tile is 64×32. The same GEMM, double-buffered inputs, DXA, TCU, and register ReLU code are reused for both schedules. The same binary instructions are used for both operations.

- **Line by line**. Each core takes consecutive M/2 rows of input, and each completes two projections.
- **Projection-based approach**. Both cores process the same M rows of input data. Core 0 completes the first 32 columns of projection, while Core 1 completes the second.

Both mappings use two cores, with four computing warps per core. The CPU reference, output hash, and two-core TCU counts are all verified. Neither of the two mappings requires intermediate tiles across cores. At this output width, splitting the cores by projection is exactly equivalent to the original Fusion's output tile odd-even distribution. Therefore, this comparison measures the differences in the two balanced Fusion schedules.

| Backend | M | K | Row partition (cycles) | Projection partition (cycles) | Cycle reduction |
|---|---:|---:|---:|---:|---:|
| SimX | 128 | 64 | 18,476 | 16,385 | 11.32% |
| SimX | 512 | 64 | 56,243 | 50,465 | 10.27% |
| SimX | 128 | 256 | 49,474 | 46,862 | 5.28% |
| SimX | 512 | 256 | 172,927 | 169,255 | 2.12% |
| RTL | 256 | 64 | 30,966 | 27,628 | 10.78% |
| RTL | 512 | 64 | 55,668 | 50,683 | 8.95% |
| RTL | 512 | 256 | 175,523 | 172,351 | 1.81% |

The cycle is reduced using the line cycle as the denominator. In RTL, the observation's RUN_BEGIN to RUN_END busy=0, including the last empty period. In SimX, the increment is based on the MCYCLE of two identical cores. All four sets of SimX configurations are tested with two input seeds, and the output varies with the seed, while the cycle remains the same. For the 3 sets of RTL, each mapping is run once, with the seed being 1. It is compared that the number of TCU issues for both cores at the same time is equal. For example, when M=512 and K=64, both mappings result in 4,096 issues per core. The two distributions change the order of access to A, B, and the output. The contribution of each level of cache is not attributed separately in this experiment.

In the existing Project 20 dual-core environment on Ubuntu-22.04, run `python3 run.py` from this directory. The script uses a temporary build directory, reusing the spatial_gemm source code from the project and existing runtime libraries. For complete step-by-step counts, output hashes, and device binary hashes, refer to [cycles.csv](results/cycles.csv) and [hashes.txt](results/hashes.txt).
