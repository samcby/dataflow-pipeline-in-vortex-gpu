"""Collect only complete four-way comparisons with matching outputs and timing boundaries."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
INPUT = {
    'Arch1': ('separate', 'separate'),
    'Arch2': ('shared_warps', 'local'),
    'Arch3': ('intra', 'intra'),
    'Arch4': ('shared_warps', 'split'),
}


def parse_log(path, mode):
    text = path.read_text()
    assert text.rstrip().endswith('PASSED!'), path
    line, = re.findall(r'^RESULT (.*)$', text, re.M)
    fields = dict(pair.split('=') for pair in line.split())
    assert fields['mode'] == mode and fields['errors'] == '0', path
    separate = mode == 'separate'
    if separate:
        assert fields['intermediate_errors'] == '0' and fields['placed'] == '1', path
        stages = [dict(p.split('=') for p in line.split())
                  for line in re.findall(r'^STAGE (.*)$',text,re.M)]
        assert [s['name'] for s in stages] == ['pack_inputs','gemm_raw','relu_half','pack_inputs','gemm_raw','relu_only']
        tiles,width = int(fields['tiles']),int(fields['K'])
    else:
        assert fields['slot_errors'] == fields['flag_errors'] == '0', path
        tiles,width=int(fields['M'])//64,int(fields['K'])
    span = ''
    if path.name.startswith('rtlsim'):
        backend = 'rtlsim'
        begin = [int(x) for x in re.findall(r'^RUN_BEGIN (\d+)$',text,re.M)]
        end = [int(x) for x in re.findall(r'^RUN_END (\d+) busy=0$',text,re.M)]
        assert len(begin) == len(end) == (6 if separate else 1), path
        assert all(b>a for a,b in zip(begin,end)), path
        assert all(start >= stop for start, stop in zip(begin[1:], end)), path
        cycles = sum(b-a for a,b in zip(begin,end))
        span = end[-1] - begin[0]
    else:
        backend = 'simx'
        cycles = int(fields['cycles'])
        if separate:
            assert sum(int(s['cycles']) for s in stages) == cycles, path
        else:
            assert int(fields['cycles1']) == cycles, path
    assert cycles > 0, path
    return (backend,tiles,width,int(fields['seed'])),(cycles,fields['output_hash'],span)


def main():
    observations = {}
    for arch,(folder,mode) in INPUT.items():
        for path in (ROOT/folder/'results').rglob('*.log'):
            if mode != 'separate' and '_' + mode + '_' not in path.name:
                continue
            key,value = parse_log(path,mode)
            groups = observations.setdefault(key,{})
            assert arch not in groups, (key,arch)
            groups[arch] = value
    pilot = ROOT.parent/'dual_gemm_chain/results/comparison.csv'
    with pilot.open() as fp:
        known = {(int(r['tiles']),int(r['input_width']),int(r['seed'])): r['hash'] for r in csv.DictReader(fp)}
    rows = []
    for key, group in sorted(observations.items()):
        hashes = {v[1] for v in group.values()}
        assert len(hashes) == 1, key
        output_hash = hashes.pop()
        assert known.setdefault(key[1:],output_hash) == output_hash,key
        if len(group) != len(INPUT):
            print('Partial:',key, list(group))
            continue
        rows.append([*key,*(group[a][0] for a in INPUT),output_hash,group['Arch1'][2]])
    with (ROOT/'comparison.csv').open('w',newline='') as f:
        out = csv.writer(f)
        out.writerow(['backend','tiles','input_width','seed',*INPUT,'output_hash','Arch1_rtl_first_launch_to_final_idle'])
        out.writerows(rows)
    for row in rows:
        print(*row)

if __name__ == '__main__':
    main()
