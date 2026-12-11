#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
stock="$work/kmu-placement-v3/vortex/build32-spatial-gemm"
shape=${CHAIN_INPUT:-32}
case "$shape" in 32|64|128|192|256) ;; *) exit 2 ;; esac
suffix=""
if [[ $shape != 32 ]]; then suffix="-input$shape"; fi
pilot="$work/dual-gemm-chain-pilot${CHAIN_PACKED:+-packed}$suffix"
out="$here/results${CHAIN_PACKED:+/packed}${suffix:+/k$shape}"
export PACK_FLAGS="${CHAIN_PACKED:+-DCHAIN_PACKED} -DCHAIN_INPUT=$shape"
mkdir -p "$pilot/src" "$out"
export CONFIGS="$(cat "$here/../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE"
cd "$pilot"
unset SIMX_FUNCTIONAL DEBUG PERF VORTEX_PROFILING
backend=${1:-simx}
if [[ $backend == build ]]; then
  cp "$here"/{common.h,main.cpp,kernel.cpp,Makefile} "$pilot/src/"
  make -s -j4 -o "$stock/sw/runtime/libvortex.so" -o "$stock/sw/kernel/libvortex2.a" -f "$pilot/src/Makefile" ROOT_DIR="$stock" SRC_DIR="$pilot/src"
  sha256sum kernel.vxbin dual_gemm_chain > "$out/build.sha256"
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
if [[ $backend == rtlsim ]] && (( tiles < 8 || tiles > 128 || tiles % 4 )); then
  echo "RTL observer supports 8 through 128 tiles in steps of four" >&2
  exit 2
fi
seed=${3:-1}
modes=(local split)
if [[ ${PILOT_SPLIT_ONLY:-0} == 1 ]]; then modes=(split); fi
for mode in "${modes[@]}"; do
  log="$out/${backend}_${mode}_t${tiles}_s${seed}.log"
  timeout 1500 ./dual_gemm_chain "$mode" "$tiles" "$seed" > "$log.part" 2>&1 || { tail -25 "$log.part"; exit 1; }
  mv "$log.part" "$log"
  tail -3 "$log"
done
