#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
for m in 128 256 512; do
  for k in 64 256; do
    for seed in 1 2026; do
      if [[ $m == 256 && $k == 64 && $seed == 1 ]]; then continue; fi
      bash run.sh simx "$m" "$k" "$seed" separate fused intra split
    done
  done
done
