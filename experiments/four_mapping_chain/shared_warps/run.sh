#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
stock="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
op=${1:?build|simx|rtlsim}
shape=${2:?input width}
tiles=${3:-8}
seed=${4:-1}
mode=${5:-local}
case "$op" in build|simx|rtlsim) ;; *) exit 2 ;; esac
case "$mode" in local|split) ;; *) exit 2 ;; esac
dir="$work/four-mapping-chain-prefetch-k$shape"
out="$here/results/k$shape"
mkdir -p "$dir/src" "$out"
cd "$dir"
if [[ $op == build ]]; then
    python3 "$here/stage.py" "$dir/src"
    export PACK_FLAGS="-DCHAIN_INPUT=$shape"
    export CONFIGS="$(cat "$here/../../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE"
    make -sj4 -o "$stock/sw/runtime/libvortex.so" -o "$stock/sw/kernel/libvortex2.a" -f "$dir/src/Makefile" ROOT_DIR="$stock" SRC_DIR="$dir/src"
    sha256sum kernel.vxbin dual_gemm_chain > "$out/build.sha256"
    exit
fi
unset SIMX_FUNCTIONAL VORTEX_PROFILING
export VORTEX_DRIVER=$op
if [[ $op == rtlsim ]]; then
    export LD_LIBRARY_PATH="$work/kmu-placement-rtl/vortex/build32-rtl-placement-dpi/long-observer-O1-dpiO3"
else
    export LD_LIBRARY_PATH="$stock/sw/runtime"
fi
log="$out/${op}_${mode}_t${tiles}_s${seed}.log"
scratch=$(mktemp -d)
trap 'rm -f "$scratch/kernel.vxbin" "$scratch/ramulator.stats.log"; rmdir "$scratch" 2>/dev/null || true' EXIT
ln -s "$dir/kernel.vxbin" "$scratch/kernel.vxbin"
cd "$scratch"
timeout 1500 "$dir/dual_gemm_chain" "$mode" "$tiles" "$seed" > "$log.part" 2>&1
grep -q '^PASSED!' "$log.part"
mv "$log.part" "$log"
grep -E '^(RESULT |RUN_BEGIN |RUN_END |PASSED!)' "$log"
