#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
stock="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
pilot="$work/four-mapping-chain-separate"
out="$here/results"
mkdir -p "$pilot/src" "$out"
export CONFIGS="$(cat "$here/../../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE"
cd "$pilot"
unset SIMX_FUNCTIONAL DEBUG PERF VORTEX_PROFILING
backend=${1:-simx}
if [[ $backend == build ]]; then
  cp "$here"/{main.cpp,kernel.cpp,Makefile} "$pilot/src/"
  cp "$here/../../unified_evaluation/unified_eval/common.h" "$pilot/src/"
  cp "$here/../../unified_evaluation/unified_eval/kernel.cpp" "$pilot/src/unified_kernel.cpp"
  make -s -j4 -o "$stock/sw/runtime/libvortex.so" -o "$stock/sw/kernel/libvortex2.a" -f "$pilot/src/Makefile" ROOT_DIR="$stock" SRC_DIR="$pilot/src"
  sha256sum kernel.vxbin separate_chain > "$out/build.sha256"
  exit 0
fi
tiles=${2:-8}
k=${3:-192}
seed=${4:-1}
export VORTEX_DRIVER="$backend"
case "$backend" in
  simx) export LD_LIBRARY_PATH="$stock/sw/runtime";;
  rtlsim)
    (( tiles >= 8 && tiles <= 128 && tiles % 4 == 0 ))
    export LD_LIBRARY_PATH="$work/kmu-placement-rtl/vortex/build32-rtl-placement-dpi/long-observer-O1-dpiO3"
    ;;
  *) exit 2;;
esac
log="$out/${backend}_t${tiles}_k${k}_s${seed}.log"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/kernel.vxbin" "$tmp/ramulator.stats.log"; rmdir "$tmp" 2>/dev/null || true' EXIT
ln -s "$pilot/kernel.vxbin" "$tmp/kernel.vxbin"
cd "$tmp"
timeout 1800 "$pilot/separate_chain" "$tiles" "$k" "$seed" > "$log.part" 2>&1 || { tail -20 "$log.part"; exit 1; }
mv "$log.part" "$log"
tail -2 "$log"
