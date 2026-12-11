#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
for k in 192 128 64 256 32; do
  if [[ $k != 32 && $k != 192 ]]; then bash run.sh simx 8 "$k" 1; fi
  bash run.sh simx 16 "$k" 1
done
bash run.sh simx 64 192 1
