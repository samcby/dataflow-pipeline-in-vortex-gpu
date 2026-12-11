#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
stock="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
shape=${CHAIN_INPUT:-192}
pilot="$work/four-mapping-mlp-intra-$shape"
out="$here/results/k$shape"
mkdir -p "$pilot/src" "$out"
unset SIMX_FUNCTIONAL DEBUG PERF VORTEX_PROFILING
export CONFIGS="$(cat "$here/../../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE"
export PACK_FLAGS="-DCHAIN_INPUT=$shape"
cd "$pilot"
case $1 in
  build)
    python3 "$here/prepare.py" "$pilot/src"
    cp "$here/kernel.cpp" "$pilot/src/"
    make -s -j4 -o "$stock/sw/runtime/libvortex.so" -o "$stock/sw/kernel/libvortex2.a" -f "$pilot/src/Makefile" ROOT_DIR="$stock" SRC_DIR="$pilot/src"
    sha256sum kernel.vxbin dual_gemm_chain > "$out/build.sha256"
    exit 0;;
  simx) export LD_LIBRARY_PATH="$stock/sw/runtime";;
  rtlsim) export LD_LIBRARY_PATH="$work/kmu-placement-rtl/vortex/build32-rtl-placement-dpi/long-observer-O1-dpiO3";;
  *) exit 1;;
esac
export VORTEX_DRIVER=$1
tiles=${2:-8}
seed=${3:-1}
log="$out/${1}_intra_t${tiles}_s${seed}.log"
timeout 1200 ./dual_gemm_chain intra "$tiles" "$seed" > "$log.part" 2>&1
mv "$log.part" "$log"
tail -3 "$log"
