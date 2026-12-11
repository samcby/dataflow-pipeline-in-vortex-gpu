#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
bash run.sh rtlsim 256 256 1 split & p=$!
bash run.sh rtlsim 256 256 1 separate fused intra
wait "$p"
