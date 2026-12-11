"""Summarize matched measurements using the front-to-back RTL busy interval."""
import csv
import re
from pathlib import Path

root = Path(__file__).resolve().parent / 'results'
rows = []
for backend in ('simx', 'rtlsim'):
    for n in (8, 16):
        files = [root / f'{backend}_{mode}_t{n}_s1.log' for mode in ('local','split')]
        if any(not path.exists() for path in files):
            print(f'No completed pair for {backend}, {n} tiles')
            continue
        match = {}
        hashes = []
        for mode in ('local', 'split'):
            text = (root / f'{backend}_{mode}_t{n}_s1.log').read_text()
            assert text.rstrip().endswith('PASSED!')
            result = re.search(r'^RESULT (.+)$', text, re.M)[1]
            fields = dict(field.split('=', 1) for field in result.split())
            assert fields['mode'] == mode and all(fields[k] == '0' for k in ('errors', 'slot_errors', 'flag_errors'))
            hashes.append(fields['output_hash'])
            if backend == 'rtlsim':
                start, = re.findall(r'^RUN_BEGIN (\d+)\s*$', text, re.M)
                end, = re.findall(r'^RUN_END (\d+) busy=0\s*$', text, re.M)
                match[mode] = int(end) - int(start)
            else:
                assert fields['cycles'] == fields['cycles1']
                match[mode] = int(fields['cycles'])
        assert hashes[0] == hashes[1] and all(value > 0 for value in match.values())
        rows.append(dict(backend=backend, tiles=n, seed=1, local_cycles=match['local'],
                         paired_split_cycles=match['split'], split_over_local=match['split']/match['local'],
                         output_hash=hashes[0]))
with (root / 'cycles.csv').open('w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
for row in rows:
    print(row)
