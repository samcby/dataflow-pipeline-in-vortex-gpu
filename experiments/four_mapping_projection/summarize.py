"""Verify each completed device run and aggregate the four mapping results."""
import csv
from collections import defaultdict
import re
from pathlib import Path

here = Path(__file__).resolve().parent
results = here / "results"
projection_results = here.parent / "dual_projection/results/cycles.csv"
with projection_results.open() as source:
    prior = {(int(row["m"]), int(row["k"]), int(row["seed"])): row["output_hash"]
             for row in csv.DictReader(source)}

names = ["separate", "fused", "intra", "split"]
summaries = []
stages = []
hashes = defaultdict(set)
cases = defaultdict(dict)
for path in sorted(results.glob("*.log")):
    match = re.fullmatch(r"(simx|rtlsim)_(separate|fused|intra|split)_m(\d+)_k(\d+)_s(\d+)\.log", path.name)
    if not match:
        continue
    backend, mode = match.group(1, 2)
    m, k, seed = map(int, match.group(3, 4, 5))
    log = path.read_text()
    assert log.rstrip().endswith("PASSED!"), path
    verify, = re.findall(r"^VERIFY (.*)$", log, re.M)
    info = dict(item.split("=") for item in verify.split())
    assert info["mode"] == mode and int(info["K"]) == k and int(info["seed"]) == seed
    assert all(int(info[key]) == 0 for key in ["errors", "raw_errors", "pack_errors", "slot_errors", "flag_errors"])
    assert info["core0"] == "0" and info["core1"] == "1"
    ntile = (m // 64) * 2
    assert int(info["tiles0"]) == int(info["tiles1"]) == (ntile if mode == "split" else ntile//2)
    key = (m, k, seed)
    hashes[key].add(info["hash"])
    if key in prior:
        assert info["hash"] == prior[key], path

    entries = [dict(item.split("=") for item in stage.split()) for stage in re.findall(r"^STAGE (.*)$", log, re.M)]
    order = ["pack_inputs", "gemm_raw", "relu_only"] if mode == "separate" else [mode]
    assert [r["name"] for r in entries] == order, path
    rtl_span = None
    if backend == "simx":
        durations = [int(r["cycles"]) for r in entries]
    else:
        starts = list(map(int, re.findall(r"^RUN_BEGIN (\d+)$", log, re.M)))
        ends = list(map(int, re.findall(r"^RUN_END (\d+) busy=0$", log, re.M)))
        assert len(starts) == len(ends) == len(entries), path
        durations = [end-start for start, end in zip(starts, ends)]
        assert all(end <= next_start for end, next_start in zip(ends, starts[1:])), path
        rtl_span = ends[-1] - starts[0]
        assert rtl_span >= sum(durations), path
    assert all(t > 0 for t in durations), (path, durations)
    for entry, duration in zip(entries, durations):
        stages.append(dict(backend=backend, M=m, K=k, seed=seed, mapping=mode, stage=entry["name"], cycles=duration,
                           tcu0=entry["tcu0"], tcu1=entry["tcu1"]))
    cases[(backend, m, k, seed)][mode] = sum(durations)
    summaries.append(dict(backend=backend, M=m, K=k, seed=seed, mapping=mode,
                          device_cycles=sum(durations), rtl_first_launch_to_final_idle=rtl_span,
                          output_hash=info["hash"]))

for key, values in hashes.items():
    assert len(values) == 1, (key, values)
for filename, rows in [("cycles.csv", summaries), ("stages.csv", stages)]:
    if rows:
        with (results/filename).open("w", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
for key, group in sorted(cases.items()):
    print(*key, *(group.get(mode, "pending") for mode in names))
