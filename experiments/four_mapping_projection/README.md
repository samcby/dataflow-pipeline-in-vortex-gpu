# 同一双投影负载的四种架构

输入 X 为 M×K，W₀ 与 W₁ 各为 K×32。按列并排存放两个权重，计算一次 64 列的 GEMM 和逐元素 ReLU，分别取得两个投影结果。所有映射读取完全相同的 FP16 行主序输入，使用 FP32 累加并写出 FP32。给定形状与种子时，输入、CPU 参考、输出哈希算法与前一轮 dual_projection 相同。

项目已有的 unified_eval 设备 kernel.cpp 原样编译。host 改为接收 M，固定 N=64，并给 RTL 观察器设置输出范围。一个设备镜像包含四种映射；各次运行独立启动。

| 架构 | 该负载上的调度与交接 |
|---|---|
| Arch 1 Separate | 两核依次执行输入打包、GEMM、ReLU 三个 kernel。打包后的 A/B 和完整的中间 C 均由 CPU 额外核查。 |
| Arch 2 Fusion | 每核四个计算 warp，预取 A/B，计算 GEMM 后在寄存器中做 ReLU，写最终输出。 |
| Arch 3 Intra-core | 两核各一个六 warp CTA：一个 loader、四个 GEMM warp、一个 ReLU warp。每个 CTA 内用单个 8 KiB 输出槽传 C。 |
| Arch 4 Cross-core | Core 0 的四个 warp 计算全部 GEMM。Core 1 的一个有效 warp 经两槽软件队列逐 tile 读取 C 并做 ReLU。队列使用原版逐 tile READY/ACK。 |

每行块的两个 32 列 tile 分别对应两个投影。Arch 2 与 Arch 3 采用奇偶输出 tile 分派，因此每颗核恰好负责一个投影。前一轮“每核一个独立投影”在本形状下已由 Arch 2 表示。其微基准使用单独的程序镜像，正式四方比较统一取本实验的同镜像结果。

## 8 个 tile 的四方结果

固定 M = 256、每个投影输出 32 列、种子为 1。两种后端都实测了 K = 64 和 256。下表列出各次 kernel 从启动到排空的周期之和，越少越好。四种映射和两种后端均逐元素匹配 CPU。K = 64 的输出哈希均为 15982145734980563749，与此前双投影实验同输入的结果相符。K = 256 的输出哈希均为 7505571522461297445。

| K | 后端 | Arch 1 Separate | Arch 2 Fusion | Arch 3 Intra-core | Arch 4 Cross-core |
|---:|---|---:|---:|---:|---:|
| 64 | Timing SimX | 66,143 | **27,834** | 36,918 | 67,982 |
| 64 | Verilated RTL | 68,967 | **27,843** | 37,041 | 397,612 |
| 256 | Timing SimX | 191,130 | 85,772 | **77,076** | 164,578 |
| 256 | Verilated RTL | 195,642 | 87,415 | **72,102** | 510,889 |

Arch 1 有三个 kernel。RTL 从第一次启动到最后一次排空的完整跨度，在 K = 64 和 K = 256 时分别为 **92,512** 和 **227,482** 周期。另三种映射各运行一个 kernel，跨度等于上表数值。按完整跨度比较，K = 64 时 Arch 2 最快，K = 256 时 Arch 3 最快。

两组 RTL 实验中，Arch 1 至 3 在两颗核上的 TCU 发射数相等。K = 64 时每核 2,048 次，K = 256 时每核 8,192 次。Arch 4 的所有发射都来自 Core 0，各为 4,096 次和 16,384 次。L2 扫描在其执行区间内分别活跃了 317,368 周期（79.8%）和 333,457 周期（65.3%）。按投影划分最终输出时，两颗核均可承担 GEMM。原版 Arch 4 按运算阶段划分工作，每个中间 tile 都需要跨核交接。

额外 SimX 扫描覆盖 M = 128、256、512，K = 64 或 256，种子为 1 和 2026。六组形状中，三个 K=64 配置均由 Arch 2 领先，三个 K=256 配置均由 Arch 3 领先。每组的两个种子周期相同，全映射哈希一致。[全部实测数据](results/cycles.csv)

## 时间与检查

`device_cycles` 是每个 kernel 执行窗口的周期之和。SimX 取主核 MCYCLE 增量，RTL 取观察器检测到的每对 RUN_BEGIN 和 RUN_END busy=0 之差。RTL 另提供 `rtl_first_launch_to_final_idle`，从首次 RUN_BEGIN 到末次 RUN_END，计入三个 kernel 之间由测试驱动程序产生的模拟时间，包括阶段间设备计数器读取与再次提交。输出回读和 CPU 校验都在最后一次排空之后。该跨度衡量此程序的设备时间线，CPU 墙钟时间另计。SimX 日志只记录单次 kernel 的周期，故此列留空。各后端内使用相同 M、K 和种子比较。

| RTL Arch 1 | 打包 | GEMM | ReLU | 执行窗口之和 | 窗口间隔之和 | 首次启动至最终空闲 |
|---|---:|---:|---:|---:|---:|---:|
| K = 64 | 21,883 | 32,294 | 14,790 | 68,967 | 23,545 | 92,512 |
| K = 256 | 81,340 | 99,486 | 14,816 | 195,642 | 31,840 | 227,482 |

每次运行需通过逐元素 CPU 参考、stage 核放置、tile 数、打包数据、原始 GEMM、队列槽和序号的相应检查。汇总工具还验证全映射输出哈希相同，并与已有双投影对照相同形状和种子的哈希比对。额外流量字段保留在原始日志中，正式比较使用设备周期。

## 复现

使用本项目既有的 Ubuntu-22.04 WSL 环境，从本目录运行：

~~~bash
bash run.sh build
bash run.sh simx 256 64 1 separate fused intra split
bash run.sh rtlsim 256 64 1 separate fused intra split
bash run.sh rtlsim 256 256 1 separate fused intra split
python3 summarize.py
~~~

M、K、种子和映射列表是命令行参数。原始 RTL 长流观察器要求输出 tile 数至少为 8 且为 4 的倍数；这里只使用其启动和空闲时间戳，不使用基于旧 128 列输出布局的逐 tile 定位信息。[设备周期汇总](results/cycles.csv) · [分阶段周期](results/stages.csv) · [程序哈希](results/build.sha256)
