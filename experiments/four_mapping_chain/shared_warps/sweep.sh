#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for k in 192 32 64 128 256; do
    bash run.sh build "$k"
    for mode in local split; do
        for tiles in 8 16; do
            bash run.sh simx "$k" "$tiles" 1 "$mode"
        done
    done
    if [[ "$k" == 192 ]]; then
        bash run.sh rtlsim 192 8 1 local & local_pid=$!
        bash run.sh rtlsim 192 8 1 split & cross_pid=$!
    fi
done
for mode in local split; do bash run.sh simx 192 64 1 "$mode"; done
wait "$local_pid"
wait "$cross_pid"
