# 两个多 GEMM 任务在四种 Vortex 映射上的实测对照

在同一双核上，**独立投影的赢家随 K 改变**。K=64 时由 Arch 2 Fusion 领先；K=256 时，Arch 3 的核内流水在 SimX 和 RTL 上都领先。**两层 MLP 更适合给 Arch 4 的两颗核都分配 GEMM**。第一层输入宽度 D=192 时，Arch 4 在 SimX 排第二，在 RTL 排第四。同一输入下，RTL 用时为 Arch 2 的 3.75 倍。

## 两个任务如何映射

| | 两个独立投影 | 有依赖的两层 MLP |
|---|---|---|
| 数值任务 | 共用 X，计算 ReLU(XW₀)、ReLU(XW₁)，每个投影 32 列。权重沿列并排。 | H = FP16(ReLU(XW₁))，Y = ReLU(HW₂)。隐藏与输出均为 32 列，第一层输入宽度为 D。 |
| Arch 1 · Separate kernels | 两核运行 3 个 kernel，依次打包、计算 GEMM、执行 ReLU。 | 每层重复打包、GEMM、激活，共 6 次启动；第一层激活还写出 FP16 的 H。 |
| Arch 2 · Conventional fusion | 以 32 列为一个 tile 的宽度，两核按奇偶 tile 分配。每核恰好完成一个投影及其 ReLU。 | 两核各取一半 64 行块，每核的 4 个 compute warp 连续算完两层，中间结果留在核内。 |
| Arch 3 · Intra-core pipeline | 与 Arch 2 的 tile 归属一致，每核用 1 个 loader warp、4 个 GEMM warp 和 1 个 ReLU warp。 | 每核同样算完整的两层。W4 预取输入，W0–W3 算两次 GEMM，W5 执行激活、层间精度转换和最终输出。 |
| Arch 4 · Cross-core pipeline | 保留项目原始切分。Core 0 计算两个投影的全部 GEMM，Core 1 从双槽队列读取中间 tile 后执行 ReLU。 | Core 0 计算第一层 GEMM，Core 1 做层间激活与转换、第二层 GEMM 及最终 ReLU。两核间经双槽队列逐 tile 传递 8 KiB FP32 中间块。 |

两任务均使用 FP16 乘法输入和 FP32 累加，无附加 FMA。四种映射在同任务、形状和种子下读取相同的输入与权重，逐元素通过 CPU 参考校验，最终输出哈希一致。核放置和 tile 计数在各次运行中核查。两层 MLP 的 Arch 2 与 Arch 4 使用同一镜像、同一套 W0 发起的双缓冲预取；上轮探索使用单缓冲。这一页的四方排名全部使用本轮实测值。

## 八个输出 tile 的周期

独立投影取 M=256，MLP 取 M=512。表内均为种子 1。每行内周期越少越好。对于独立投影，K 是两个投影共同的归约维度；对于 MLP，D 只改变第一层，第二层的归约维度固定为 32。不同任务的绝对周期不用于评价架构优劣。

| 任务 | 后端 | Arch 1 Separate | Arch 2 Fusion | Arch 3 Intra-core | Arch 4 Cross-core |
|---|---|---:|---:|---:|---:|
| 独立投影，K=64 | SimX | 66,143 | **27,834** | 36,918 | 67,982 |
| 独立投影，K=64 | RTL | 68,967 | **27,843** | 37,041 | 397,612 |
| 独立投影，K=256 | SimX | 191,130 | 85,772 | **77,076** | 164,578 |
| 独立投影，K=256 | RTL | 195,642 | 87,415 | **72,102** | 510,889 |
| 两层 MLP，D=32 | SimX | 152,100 | **109,706** | 289,823 | 181,400 |
| 两层 MLP，D=32 | RTL | **150,823** | 157,541 | 290,276 | 770,137 |
| 两层 MLP，D=192 | SimX | 291,742 | **158,914** | 311,965 | 198,937 |
| 两层 MLP，D=192 | RTL | 282,090 | **215,234** | 315,498 | 806,301 |

![Two matched four-way comparisons normalized to conventional fusion](../experiments/four_mapping_chain/four_mapping_cycles.png)

**计时口径影响短 MLP 的排名。** 上表沿用项目的设备周期口径。SimX 取每次启动的 MCYCLE 增量，RTL 取每次 RUN_BEGIN 到 RUN_END（busy=0）的周期差。Arch 1 加总各 kernel 的设备窗口，包含每次排空。Arch 2–4 均只启动一次。RTL 还提供同一观察器时钟上的首次启动至最终空闲跨度，其中包含该驱动的提交、阶段切换与测量间隔。

| Arch 1，8 tiles | kernel 窗口之和 | 启动之间的间隔 | 首次启动至最终空闲 |
|---|---:|---:|---:|
| 独立投影，K=64 | 68,967 | 23,545 | 92,512 |
| 独立投影，K=256 | 195,642 | 31,840 | 227,482 |
| 两层 MLP，D=32 | 150,823 | 55,807 | 206,630 |
| 两层 MLP，D=192 | 282,090 | 68,361 | 350,451 |

D=32 的 RTL 中，Arch 1 在设备窗口之和上比 Arch 2 少 6,718 周期，而整个驱动序列比 Arch 2 多 49,089 周期。若关注从首次启动到拿到最终设备结果的延迟，两组 MLP 的 RTL 赢家都是 Arch 2。两种口径都排除了首次提交前的主机输入准备以及末次完成后的结果回读和 CPU 校验。

## 为什么双投影和两层 MLP 得出不同结论

- **独立投影可以直接按输出归属分核。** K=64 的 8-tile 测量中，Arch 2 的每核 TCU 发射数都是 2,048，Arch 4 的两核分别为 4,096 和 0。原 Arch 4 额外经过队列，RTL 用时为 Fusion 的 14.28 倍。K=256 时，核内专职 loader 和计算 warp 的映射领先，Arch 3 的 RTL 周期比 Arch 2 少 17.52%。同一程序镜像内的四方结果独立于之前“按行分核 / 按投影分核”的两方实验。
- **有层间依赖时，Arch 4 的第二颗核确实参与矩阵乘法。** D=192 的 8-tile SimX 中，按层时两核 TCU 发射分别为 12,288 和 2,048；按 tile 的 Arch 2 两核各为 7,168，总数都是 14,336。Arch 4 在 SimX 用了 Arch 2 的 1.25 倍周期，优于 Arch 1 和 Arch 3。换到 RTL，使用同一任务时两者分别为 806,301 和 215,234 周期；Arch 4 运行期间有 560,197 周期至少一个 L2 bank 在扫描，占 69.48%。在 D=32 的 RTL 上，按层分工用时为 Fusion 的 4.89 倍；D=192 把相对差距缩小到 3.75 倍。这个占比描述与执行重叠的扫描活动，不能直接换算为可省去的周期。
- **较长数据流在 SimX 中缩小了差距。** D=192 时，8、16、64 个 tile 的 Arch 4 / Arch 2 周期比分别为 1.25、1.21、1.16。固定 8 个 tile、把 D 从 32 增至 256 时，这一比值由 1.65 降至 1.17。11 组 MLP 形状的 SimX 四方对照均由 Arch 2 领先。RTL 只复核了表中 8-tile 的两种宽度。
- **核内专职 warp 的收益取决于每个阶段实际做的事。** 在独立投影中，W5 处理简单 ReLU；在两层 MLP 中，W5 还要做整块中间激活的 FP32→FP16 转换，并参与两次核内交接。表中指标给出整个实现的实测排序，未单独测量每一项的贡献。

本实验检验的是固定双核、逐 tile READY/ACK 和能够在核内暂存的 32 列隐藏层。负载充分独立时，项目现有 Fusion 已经能用上两颗 TCU。存在真实生产者与消费者时，按层分工可以改善资源利用，但每个 tile 仍要支付跨核交接成本。这里的结果限定于上述 Vortex 配置。

## 测量覆盖与复核

| 任务 | Timing SimX | Verilated RTL |
|---|---|---|
| 独立投影 | M∈{128,256,512} × K∈{64,256} × 两个种子 × 四种映射，共 48 次 | M=256、K∈{64,256}、种子 1、四种映射，共 8 次 |
| 两层 MLP | 8、16 tiles 各测 D∈{32,64,128,192,256}，另测 64 tiles、D=192，种子 1、四种映射，共 44 次 | 8 tiles、D∈{32,192}、种子 1、四种映射，共 8 次 |

每次在表中计为一个完整映射运行。Arch 1 的内部 kernel 启动分别记录。双投影的逐次结果及阶段明细见[运行说明与原始日志](../experiments/four_mapping_projection/README.md)和[全形状 CSV](../experiments/four_mapping_projection/results/cycles.csv)。MLP 的四方结果见[全形状 CSV](../experiments/four_mapping_chain/comparison.csv)，各实现的脚本和日志见 [Arch 1](../experiments/four_mapping_chain/separate)、[Arch 2 与 Arch 4](../experiments/four_mapping_chain/shared_warps) 和 [Arch 3](../experiments/four_mapping_chain/intra)。在项目目录下依次运行以下命令可从已保存日志重建比较数据与图。

```bash
python experiments/four_mapping_projection/summarize.py
python experiments/four_mapping_chain/summarize.py
python experiments/four_mapping_chain/plot.py
```
