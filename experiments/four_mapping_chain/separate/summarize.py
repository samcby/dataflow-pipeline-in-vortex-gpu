"""Read completed runs and summarize six device launches with matched CPU checks."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
STAGES = ["pack_inputs", "gemm_raw", "relu_half", "pack_inputs", "gemm_raw", "relu_only"]
fields = ["backend","tiles","k","seed","device_cycles","output_hash","stages","stage_cycles","between_launch_cycles","first_launch_to_final_idle"]
rows = []
for path in sorted((ROOT / "results").glob("*.log")):
    match = re.fullmatch(r"(simx|rtlsim)_t(\d+)_k(\d+)_s(\d+)\.log", path.name)
    if not match: continue
    backend, tiles, width, seed = match.groups()
    lines = path.read_text().splitlines()
    assert lines[-1] == "PASSED!"
    parse = lambda line: dict(re.findall(r"(\w+)=(\w+)", line))
    result, = (parse(l) for l in lines if l.startswith("RESULT "))
    assert result["errors"] == result["intermediate_errors"] == "0"
    assert result["placed"] == result["counters_ok"] == "1"
    assert (result["tiles"], result["K"], result["seed"]) == (tiles, width, seed)
    stages = [parse(l) for l in lines if l.startswith("STAGE ")]
    assert [s["name"] for s in stages] == STAGES
    if backend == "simx":
        counts = [int(s["cycles"]) for s in stages]
        assert sum(counts) == int(result["cycles"])
        between = ""
    else:
        begin = [int(l.split()[1]) for l in lines if l.startswith("RUN_BEGIN ")]
        end = [int(l.split()[1]) for l in lines if l.startswith("RUN_END ") and l.endswith("busy=0")]
        assert len(begin) == len(end) == len(STAGES)
        counts = [b-a for a,b in zip(begin,end)]
        gaps = [a-b for a,b in zip(begin[1:],end)]
        assert min(gaps) >= 0
        between = sum(gaps)
    assert min(counts) > 0
    elapsed = sum(counts) + between if backend == "rtlsim" else ""
    rows.append([backend,tiles,width,seed,sum(counts),result["output_hash"],len(stages),"/".join(map(str,counts)),between,elapsed])
for rtl in (r for r in rows if r[0] == "rtlsim"):
    simx = [r for r in rows if r[0]=="simx" and r[1:4]==rtl[1:4]]
    assert len(simx)==1 and simx[0][5]==rtl[5]
with (ROOT/"results/measurements.csv").open("w", newline="") as output:
    writer=csv.writer(output)
    writer.writerow(fields)
    writer.writerows(rows)
print(f"Verified {len(rows)} completed six-launch runs.")
