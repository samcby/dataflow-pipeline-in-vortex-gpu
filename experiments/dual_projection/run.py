"""Replay two equally sized branches of one fused projection on the same Vortex binary."""

import csv
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "spatial_gemm/spatial_gemm"
WORK = Path(os.environ.get("PROJECT20_WORK_ROOT", Path.home() / "cs254a/project20"))
BUILD = WORK / "kmu-placement-rtl/vortex/build32-rtl-placement-system"
SIMX = BUILD / "sw/runtime"
RTL = BUILD.parent / "build32-rtl-placement-dpi/long-observer-O1-dpiO3"
FLAGS = "-DVX_CFG_NUM_CORES=2 -DVX_CFG_SOCKET_SIZE=1 -DVX_CFG_NUM_CLUSTERS=1 -DVX_CFG_NUM_WARPS=8 -DVX_CFG_NUM_THREADS=32 -DVX_CFG_L2_ENABLE -DVX_CFG_EXT_A_ENABLE -DVX_CFG_DCACHE_DISABLE -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE -DWGMMA_RS"


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(old)
    return text.replace(old, new)


def stage(directory):
    files = {p.name: p.read_text() for p in BASE.iterdir() if p.is_file()}
    files["common.h"] = change(
        files["common.h"], "uint32_t M, N, K;", "uint32_t M, N, K, row_shard;"
    )
    s = files["kernel.cpp"]
    s = change(
        s,
        "const uint32_t first = Split ? 0 : blockIdx.x;",
        "const uint32_t first = arg->row_shard ? blockIdx.x * (outputs / 2) : blockIdx.x;",
    )
    s = change(
        s,
        "const uint32_t stride = Split ? 1 : gridDim.x;",
        "const uint32_t stride = arg->row_shard ? 1 : gridDim.x;\n  const uint32_t end = first + (outputs / 2) * stride;",
    )
    s = change(
        s, "(1 + (outputs - 1 - first) / stride) * k_tiles", "(outputs / 2) * k_tiles"
    )
    s = change(s, "q < outputs; q += stride", "q < end; q += stride")
    files["kernel.cpp"] = s
    s = files["main.cpp"]
    s = change(s, "argc != 4", "argc != 5")
    s = change(
        s,
        "arg.M = 256; arg.N = 128;",
        'arg.M = std::strtoul(argv[4], nullptr, 10); arg.N = 64;\n  arg.row_shard = mode == "rows";',
    )
    s = change(
        s,
        '(!split && !single && mode != "fused")',
        '((mode != "branches" && mode != "rows") || !arg.M || arg.M % 128 != 0)',
    )
    s = change(s, "cycles[0] == cycles[1] && cycles[0]", "cycles[0] && cycles[1]")
    s = change(
        s,
        "vx_event_h launch, read;",
        'setenv("P20_OBS_Y", std::to_string(arg.Y_addr).c_str(), 1);\n  setenv("P20_OBS_TILES", std::to_string(tiles).c_str(), 1);\n  vx_event_h launch, read;',
    )
    files["main.cpp"] = s
    files["Makefile"] = change(
        files["Makefile"],
        "include ../common.mk",
        "include $(ROOT_DIR)/tests/regression/common.mk",
    )
    for name, text in files.items():
        (directory / name).write_text(text)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    results = HERE / "results"
    results.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dual-projection-") as temp:
        directory = Path(temp)
        stage(directory)
        env = dict(os.environ, CONFIGS=FLAGS, VORTEX_DRIVER="simx")
        for key in ("SIMX_FUNCTIONAL", "VORTEX_PROFILING"):
            env.pop(key, None)
        subprocess.run(
            [
                "make",
                "-sj4",
                "-o",
                str(SIMX / "libvortex.so"),
                "ROOT_DIR=" + str(BUILD),
                "SRC_DIR=" + str(directory),
            ],
            cwd=directory,
            env=env,
            check=True,
        )
        (results / "hashes.txt").write_text(
            "\n".join(
                f"{digest(p)}  {p.name}"
                for p in [
                    directory / "spatial_gemm",
                    directory / "kernel.vxbin",
                    SIMX / "libsimx.so",
                    RTL / "librtlsim.so",
                ]
            )
            + "\n"
        )
        rows = []
        for backend, runtime, cases in [
            (
                "simx",
                SIMX,
                [
                    (k, m, seed)
                    for k in (64, 256)
                    for m in (128, 512)
                    for seed in (1, 2026)
                ],
            ),
            ("rtlsim", RTL, [(64, 256, 1), (64, 512, 1), (256, 512, 1)]),
        ]:
            env.update(VORTEX_DRIVER=backend, LD_LIBRARY_PATH=str(runtime))
            for k, m, seed in cases:
                pair = []
                for mode in ("rows", "branches"):
                    test = f"{backend}_{mode}_m{m}_k{k}_s{seed}"
                    proc = subprocess.run(
                        [
                            str(directory / "spatial_gemm"),
                            mode,
                            str(k),
                            str(seed),
                            str(m),
                        ],
                        cwd=directory,
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        timeout=300,
                    )
                    relevant = [
                        line
                        for line in proc.stdout.splitlines()
                        if line.startswith(
                            (
                                "RUN_BEGIN ",
                                "RUN_END ",
                                "RESULT ",
                                "STAGES ",
                                "PASSED",
                                "FAILED",
                                "Output ",
                            )
                        )
                    ]
                    (results / (test + ".log")).write_text(
                        "\n".join(relevant or proc.stdout.splitlines()[-50:]) + "\n"
                    )
                    assert proc.returncode == 0 and "PASSED!" in relevant, (
                        test,
                        relevant,
                    )
                    (r,) = [
                        dict(re.findall(r"(\w+)=(\w+)", l))
                        for l in relevant
                        if l.startswith("RESULT ")
                    ]
                    (st,) = [
                        dict(re.findall(r"(\w+)=(\w+)", l))
                        for l in relevant
                        if l.startswith("STAGES ")
                    ]
                    assert (
                        r["errors"] == "0"
                        and st["core0"] == "0"
                        and st["core1"] == "1"
                        and st["tcu0"] == st["tcu1"]
                    )
                    cycles = int(r["cycles"])
                    if backend == "simx":
                        assert cycles == int(r["cycles1"])
                    if backend == "rtlsim":
                        (a,) = [
                            int(l.split()[1])
                            for l in relevant
                            if l.startswith("RUN_BEGIN ")
                        ]
                        (b,) = [
                            int(l.split()[1])
                            for l in relevant
                            if l.startswith("RUN_END ") and l.endswith("busy=0")
                        ]
                        cycles = b - a
                    row = dict(
                        backend=backend,
                        m=m,
                        k=k,
                        seed=seed,
                        mapping=mode,
                        cycles=cycles,
                        tcu_per_core=st["tcu0"],
                        output_hash=r["output_hash"],
                    )
                    print(row, flush=True)
                    pair.append(row)
                assert (
                    pair[0]["output_hash"] == pair[1]["output_hash"]
                    and pair[0]["tcu_per_core"] == pair[1]["tcu_per_core"]
                )
                rows += pair
                with (results / "cycles.csv").open("w", newline="") as fp:
                    w = csv.DictWriter(fp, fieldnames=rows[0])
                    w.writeheader()
                    w.writerows(rows)


if __name__ == "__main__":
    main()
