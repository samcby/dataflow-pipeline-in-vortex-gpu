"""Validate output parity and summarize finished dual-GEMM runs."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent / "results"


def fields(line):
    return dict(word.split("=", 1) for word in line.split()[1:])


def read(path):
    text = path.read_text()
    assert text.rstrip().endswith("PASSED!"), path
    r = fields(next(line for line in text.splitlines() if line.startswith("RESULT ")))
    s = fields(next(line for line in text.splitlines() if line.startswith("STAGES ")))
    assert all(int(r[key]) == 0 for key in ("errors", "slot_errors", "flag_errors")), path
    assert (s["core0"], s["core1"]) == ("0", "1"), path
    assert int(r["M"]) % 64 == 0 and int(r["N"]) == 32
    assert int(s["tiles0"]) == int(s["tiles1"]) == int(r["M"]) // (64 if r["mode"] == "split" else 128)
    if path.name.startswith("rtlsim_"):
        begin, = re.findall(r"^RUN_BEGIN (\d+)$", text, re.M)
        end, = re.findall(r"^RUN_END (\d+) busy=0$", text, re.M)
        scan, = re.findall(r"^LONG_SCAN cycles=(\d+)$", text, re.M)
        cycles = int(end) - int(begin)
    else:
        cycles = int(r["cycles"])
        assert cycles == int(r["cycles1"]) and int(s["tcu0"]) > 0 and int(s["tcu1"]) > 0
        scan = ""
    assert cycles > 0
    return r, s, cycles, scan


def main():
    rows = []
    hashes = {}
    for local in ROOT.rglob("*_local_*.log"):
        split = local.with_name(local.name.replace("_local_", "_split_"))
        if not split.is_file():
            continue
        a, _, local_cycles, local_scan = read(local)
        b, st, split_cycles, split_scan = read(split)
        key = (a["M"], a["K"], a["seed"])
        assert key == (b["M"], b["K"], b["seed"])
        assert a["output_hash"] == b["output_hash"] == hashes.setdefault(key, a["output_hash"])
        rows.append(dict(backend=local.name.split("_")[0], interface="FP16 K-panels" if "packed" in local.parts else "FP32 row-major",
            tiles=int(a["M"]) // 64, input_width=int(a["K"]), hidden_width=32, output_width=32, seed=int(a["seed"]),
            local_cycles=local_cycles, split_cycles=split_cycles, split_over_local=round(split_cycles/local_cycles,5),
            local_scan_cycles=local_scan, split_scan_cycles=split_scan,
            producer_poll=int(st["wait0"]), consumer_poll=int(st["wait1"]), hash=a["output_hash"]))
    assert rows
    rows.sort(key=lambda r: (r["backend"], r["interface"], r["input_width"], r["tiles"], r["seed"]))
    with (ROOT/"comparison.csv").open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


if __name__ == "__main__":
    main()
