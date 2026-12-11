#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
base=$(dirname "$here")
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
stock="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
pilot="$work/dual-gemm-chain-paired-pilot"
mkdir -p "$pilot/src" "$here/results"
cd "$pilot"
unset SIMX_FUNCTIONAL DEBUG PERF VORTEX_PROFILING
backend=${1:-simx}
if [[ $backend == build ]]; then
  cp "$here/src"/{common.h,main.cpp,kernel.cpp,Makefile} "$pilot/src/"
  export CONFIGS="$(cat "$base/../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE"
  make -s -j4 -o "$stock/sw/runtime/libvortex.so" -o "$stock/sw/kernel/libvortex2.a" -f "$pilot/src/Makefile" ROOT_DIR="$stock" SRC_DIR="$pilot/src"
  sha256sum kernel.vxbin dual_gemm_chain > "$here/results/build.sha256"
  exit 0
fi
export VORTEX_DRIVER="$backend"
if [[ $backend == simx ]]; then
  export LD_LIBRARY_PATH="$stock/sw/runtime"
elif [[ $backend == rtlsim ]]; then
  export LD_LIBRARY_PATH="$work/kmu-placement-rtl/vortex/build32-rtl-placement-dpi/long-observer-O1-dpiO3"
else
  exit 2
fi
tiles=${2:-8}
seed=${3:-1}
modes=(local split)
if [[ $# -ge 4 ]]; then
  [[ $4 == local || $4 == split ]] || exit 2
  modes=("$4")
fi
for mode in "${modes[@]}"; do
  log="$here/results/${backend}_${mode}_t${tiles}_s${seed}.log"
  raw=$(mktemp "$pilot/log.XXXXXX")
  if ! timeout "${P20_WALL_TIMEOUT:-1200}" ./dual_gemm_chain "$mode" "$tiles" "$seed" > "$raw" 2>&1; then tail -25 "$raw"; exit 1; fi
  grep -E '^(RUN_BEGIN |RUN_END |LONG_SCAN |RESULT |STAGES |PASSED!)' "$raw" > "$log"
  tail -3 "$log"
  rm "$raw"
done
