#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${PROJECT20_WORK_ROOT:-$HOME/cs254a/project20}
build=$work/kmu-placement-rtl/vortex/build32-rtl-placement-system
pilot=$work/projection-four-mapping
app=$pilot/unified_eval
backend=${1:?build, simx or rtlsim}
mkdir -p "$pilot" "$here/results"
if [[ $backend == build ]]; then
  python3 "$here/stage.py" "$pilot"
  export CONFIGS="$(cat "$here/../cross_core_queue/results/bypass/config.txt") -DVX_CFG_ISSUE_WIDTH=4 -DVX_CFG_EXT_TCU_ENABLE -DVX_CFG_TCU_WGMMA_ENABLE -DVX_CFG_EXT_DXA_ENABLE -DWGMMA_NRC=16 -DVX_CFG_NUM_ALU_BLOCKS=1 -DVX_CFG_NUM_LSU_BLOCKS=1 -DVX_CFG_NUM_FPU_BLOCKS=1 -DITYPE=fp16 -DOTYPE=fp32 -DPERF_ENABLE -DWGMMA_RS"
  make -s -j4 -C "$pilot" -o "$build/sw/runtime/libvortex.so" -o "$build/sw/kernel/libvortex2.a" ROOT_DIR="$build" SRC_DIR="$pilot"
  (cd "$pilot" && sha256sum unified_eval kernel.vxbin kernel.cpp) > "$here/results/build.sha256"
  exit
fi
m=${2:?M}; k=${3:?K}; seed=${4:-1}; shift 4
modes=("$@")
if [[ ${#modes[@]} == 0 ]]; then modes=(separate fused intra split); fi
unset SIMX_FUNCTIONAL VORTEX_PROFILING
if [[ $backend == rtlsim ]]; then
  export LD_LIBRARY_PATH="$work/kmu-placement-rtl/vortex/build32-rtl-placement-dpi/long-observer-O1-dpiO3"
elif [[ $backend == simx ]]; then
  export LD_LIBRARY_PATH="$build/sw/runtime"
else exit 2; fi
export VORTEX_DRIVER=$backend
scratch=$(mktemp -d)
trap 'rm -f "$scratch/kernel.vxbin" "$scratch/ramulator.stats.log"; rmdir "$scratch"' EXIT
ln -s "$pilot/kernel.vxbin" "$scratch/kernel.vxbin"
for mode in "${modes[@]}"; do
  name="${backend}_${mode}_m${m}_k${k}_s${seed}"
  out="$here/results/$name.log"
  (cd "$scratch" && timeout 1200 stdbuf -oL -eL "$app" "$mode" "$k" "$seed" stock "$m") > "$out.part" 2>&1 || { tail -12 "$out.part"; exit 1; }
  grep -q '^PASSED!' "$out.part"
  mv "$out.part" "$out"
  grep -E '^(RUN_BEGIN |RUN_END |STAGE |VERIFY |PASSED!)' "$out"
done
