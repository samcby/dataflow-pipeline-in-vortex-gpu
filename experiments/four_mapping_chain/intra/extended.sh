#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
for k in 192 128 64 256 32; do
  export CHAIN_INPUT=$k
  if [[ $k != 192 && $k != 32 ]]; then bash run.sh build; fi
  if [[ $k != 192 && $k != 32 ]]; then bash run.sh simx 8 1; fi
  bash run.sh simx 16 1
done
CHAIN_INPUT=192 bash run.sh simx 64 1
